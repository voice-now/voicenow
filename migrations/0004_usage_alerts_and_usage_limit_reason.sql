-- ---------------------------------------------------------------------------
-- 0004 — Neutral usage names on the wire and in the database
--
-- The product is self-hosted and sells nothing, so the last commercial words
-- that were still stored or sent are renamed here:
--
--   * table          public.credit_alerts      -> public.usage_alerts
--   * inbox_threads  handoff_reason 'ai_paused_quota' -> 'ai_paused_usage_limit'
--
-- Idempotent and additive: it renames, it never drops rows, and re-running it
-- on an already migrated database is a no-op (the tests apply 0001 -> 0004 and
-- then 0004 again).
--
-- Upgrade compatibility in both directions:
--
--   * Old code, new database: after the rename a `credit_alerts` view maps the
--     old name onto the renamed table. A single-table view without aggregates
--     is automatically updatable in PostgreSQL, so the previous release keeps
--     inserting alert claims without knowing about the rename. Reads of
--     `handoff_reason` are covered by src.contracts.d24.normalize_handoff_reason,
--     which accepts both spellings for one release.
--   * New code, old database (migration not applied yet): the alert claim in
--     src/control_plane/usage_limits.py falls back to the previous table name.
--
-- `0001_init.sql` is not edited: it stays the historical baseline, and this
-- file is the one place that knows about the rename.
-- ---------------------------------------------------------------------------

set search_path = public, extensions;

-- ---------------------------------------------------------------------------
-- 1. Rename the alert table (do not drop data)
-- ---------------------------------------------------------------------------

do $$
begin
  if to_regclass('public.credit_alerts') is not null
     and exists (
       select 1 from pg_class c
       join pg_namespace n on n.oid = c.relnamespace
       where n.nspname = 'public' and c.relname = 'credit_alerts' and c.relkind = 'r'
     )
     and to_regclass('public.usage_alerts') is null then
    alter table public.credit_alerts rename to usage_alerts;
  end if;
end $$;

-- Fresh or partially migrated database: make sure the target exists. The shape
-- is identical to the baseline so the compatibility view below is a plain
-- `select *`.
create table if not exists public.usage_alerts (
  tenant_id   uuid not null references public.tenants(id) on delete cascade,
  threshold   smallint not null check (threshold between 1 and 100),
  cycle_key   text not null,
  notified_at timestamptz not null default now(),
  primary key (tenant_id, threshold, cycle_key)
);

-- Both tables can exist when an operator created the new name by hand before
-- applying this migration. Copy the old claims across (ids are identical, so
-- the second run inserts nothing) and then retire the duplicate.
do $$
begin
  if to_regclass('public.credit_alerts') is not null
     and exists (
       select 1 from pg_class c
       join pg_namespace n on n.oid = c.relnamespace
       where n.nspname = 'public' and c.relname = 'credit_alerts' and c.relkind = 'r'
     ) then
    insert into public.usage_alerts (tenant_id, threshold, cycle_key, notified_at)
    select tenant_id, threshold, cycle_key, notified_at from public.credit_alerts
    on conflict do nothing;
    -- Every row now lives in public.usage_alerts, so nothing is lost here; the
    -- old table exists only as a duplicate of the same claims.
    drop table public.credit_alerts;
  end if;
end $$;

alter table public.usage_alerts enable row level security;
revoke all on public.usage_alerts from public, anon, authenticated;
grant select, insert, update, delete on public.usage_alerts to service_role;

-- Old name, new database: an automatically updatable view so the previous
-- release can still insert claims while it is being rolled out.
create or replace view public.credit_alerts
  with (security_invoker = true) as
  select tenant_id, threshold, cycle_key, notified_at
  from public.usage_alerts;

revoke all on public.credit_alerts from public, anon, authenticated;
grant select, insert, update, delete on public.credit_alerts to service_role;

-- ---------------------------------------------------------------------------
-- 2. Rewrite the persisted handoff reason
-- ---------------------------------------------------------------------------

-- Rows written before the rename keep the old value readable through
-- src.contracts.d24.normalize_handoff_reason, but the stored value is the
-- canonical one from now on.
update public.inbox_threads
   set handoff_reason = 'ai_paused_usage_limit'
 where handoff_reason = 'ai_paused_quota';

comment on column public.inbox_threads.handoff_reason is
  $$handoff_reason 'ai_paused_usage_limit' = AI stopped because tenant usage hit the operator limit$$;

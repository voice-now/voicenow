-- ---------------------------------------------------------------------------
-- 0016 — Remove the legacy consent gate and evidence store
--
-- The self-hosted open-source core has no WhatsApp or AI Inbox consent prompt,
-- consent record or publish consent gate. A fresh database no longer creates
-- any consent object (migrations/0001_init.sql was cleaned in the same
-- release). This migration upgrades an existing self-hosted database in
-- place: it redefines the three publish RPCs without the consent check, then
-- drops only the consent tables, sequence, functions and trigger. It never
-- touches unrelated tables or rows.
--
-- !! IRREVERSIBLE DATA REMOVAL — BACK UP BEFORE UPGRADING !!
-- On an existing v1.0.x install this migration permanently deletes the legacy
-- consent/evidence tables and every row in them:
--   public.consents
--   public.ai_inbox_consent_evidence
--   public.ai_inbox_consent_revocations
-- No archive or copy is retained by default. If you need those rows for your
-- own records, back up or export them BEFORE applying 0016, for example:
--
--   # full database backup (Compose `db` service)
--   docker compose exec -T db pg_dump -U postgres -d postgres -Fc \
--     > voicenow-pre-0016.dump
--   # or export only the legacy consent tables as SQL
--   docker compose exec -T db pg_dump -U postgres -d postgres \
--     -t public.consents -t public.ai_inbox_consent_evidence \
--     -t public.ai_inbox_consent_revocations > voicenow-consent-rows.sql
--
-- For a manual `psql` install, run the equivalent `pg_dump "$DATABASE_URL"`
-- command first. `docker/db-init.sh` prints a preflight warning before
-- applying 0016 when any of those tables still exist. See README.md and
-- docs/deploy/README.md.
--
-- Idempotent: every statement is CREATE OR REPLACE / DROP ... IF EXISTS, so
-- applying the file twice leaves the same schema.
-- ---------------------------------------------------------------------------

-- ---------------------------------------------------------------------------
-- 1. Publish RPCs no longer check or mention consent
-- ---------------------------------------------------------------------------

create or replace function public.publish_agent_config()
returns timestamptz
language plpgsql
security definer
set search_path = public
as $$
declare
  v_owner uuid := auth.uid();
  v_tenant uuid;
  v_now timestamptz := now();
begin
  if v_owner is null then
    raise exception 'unauthenticated' using errcode = '42501';
  end if;
  select id into v_tenant
    from public.tenants
   where owner_id = v_owner
   order by created_at asc
   limit 1
   for update;
  if v_tenant is null then
    raise exception 'tenant_not_found';
  end if;
  perform set_config('app.publishing', 'on', true);
  update public.tenants
     set agent_config = agent_config_draft,
         config_published_at = v_now
   where id = v_tenant;
  return v_now;
end;
$$;

revoke execute on function public.publish_agent_config() from public, anon;
grant execute on function public.publish_agent_config() to authenticated, service_role;

create or replace function public.begin_console_agent_publish(p_tenant uuid, p_attempt uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  t public.tenants%rowtype;
  captured jsonb;
begin
  select * into t
    from public.tenants
   where id = p_tenant
     and owner_id = auth.uid()
     and status not in ('deleted','suspended')
   for update;
  if not found then
    raise exception 'publish_not_permitted';
  end if;
  if p_attempt is null then
    raise exception 'invalid_attempt';
  end if;
  insert into public.console_agent_publications as p
      (tenant_id, attempt_id, owner_id, draft, expires_at)
  values (t.id, p_attempt, t.owner_id, coalesce(t.agent_config_draft, '{}'::jsonb),
          now() + interval '3 minutes')
  on conflict (tenant_id) do update
     set attempt_id = excluded.attempt_id,
         owner_id   = excluded.owner_id,
         draft      = excluded.draft,
         expires_at = excluded.expires_at
   where p.attempt_id is null or p.expires_at <= now()
  returning draft into captured;
  if not found then
    raise exception 'publish_in_progress';
  end if;
  return jsonb_build_object(
    'tenant_id', t.id,
    'name', t.name,
    'vertical', t.vertical,
    'workflow_config', t.workflow_config,
    'plan_code', coalesce(t.plan_intent, 'trial'),
    'agent_config', captured);
end;
$$;

revoke all on function public.begin_console_agent_publish(uuid, uuid) from public, anon;
grant execute on function public.begin_console_agent_publish(uuid, uuid) to authenticated;

create or replace function public.finish_console_agent_publish(p_tenant uuid, p_attempt uuid, p_agent text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  t public.tenants%rowtype;
  p public.console_agent_publications%rowtype;
  stamp timestamptz := clock_timestamp();
begin
  select * into strict t from public.tenants where id = p_tenant for update;
  select * into p from public.console_agent_publications
   where tenant_id = p_tenant and attempt_id = p_attempt
   for update;
  if not found then
    raise exception 'publish_superseded';
  end if;
  if p_agent is not null then
    if btrim(p_agent) = ''
       or p.owner_id is distinct from t.owner_id
       or t.status in ('deleted','suspended') then
      raise exception 'publish_not_permitted';
    end if;
    perform set_config('app.publishing', 'on', true);
    update public.tenants
       set agent_config = p.draft,
           config_published_at = stamp
     where id = t.id;
  end if;
  update public.console_agent_publications
     set attempt_id = null,
         owner_id = null,
         draft = null,
         expires_at = null,
         confirmed_at = case when p_agent is null then confirmed_at else stamp end,
         agent_id = coalesce(p_agent, agent_id)
   where tenant_id = p_tenant;
  return case when p_agent is null then null else jsonb_build_object(
    'published_at', stamp,
    'dirty', coalesce(t.agent_config_draft, '{}'::jsonb) is distinct from p.draft) end;
end;
$$;

revoke all on function public.finish_console_agent_publish(uuid, uuid, text) from public, anon, authenticated;
grant execute on function public.finish_console_agent_publish(uuid, uuid, text) to service_role;

-- ---------------------------------------------------------------------------
-- 2. Drop consent triggers, functions, tables and sequence
-- ---------------------------------------------------------------------------

-- The owner-change trigger lived on public.tenants (an unrelated table), so it
-- must be removed before its function. Guarded so the file also runs when the
-- baseline is applied to a partial schema.
do $$
begin
  if to_regclass('public.tenants') is not null then
    execute 'drop trigger if exists ai_inbox_invalidate_on_owner_change on public.tenants';
  end if;
end $$;

-- Drop the tables first: their row triggers depend on the guard functions, and
-- dropping a table removes its policies, indexes, triggers and grants with it.
drop table if exists public.ai_inbox_consent_evidence;
drop table if exists public.ai_inbox_consent_revocations;
drop table if exists public.consents;

drop function if exists public.ai_inbox_consent_compare_write(uuid, uuid, bigint, text, text, text, text);
drop function if exists public.ai_inbox_consent_owner_guard();
drop function if exists public.ai_inbox_invalidate_on_owner_change();
drop function if exists public.has_current_consent(uuid, uuid);
drop function if exists public.current_consent_versions();
drop function if exists public.whatsapp_channel_bound(uuid);

drop sequence if exists public.ai_inbox_consent_event_sequence;

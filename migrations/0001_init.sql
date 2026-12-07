-- Voice Now - core platform baseline (Apache-2.0)
--
-- Single, self-contained baseline for a self-hosted Supabase Postgres 15/17
-- database with the pgvector extension. Apply with:
--
--   psql -v ON_ERROR_STOP=1 -U postgres -d postgres < migrations/0001_init.sql
--
-- Design rules
--   * Idempotent: every object is created with IF NOT EXISTS / OR REPLACE, or
--     behind a DO block that tolerates an existing object. Applying the file
--     twice must succeed and must not create duplicates.
--   * Dependency ordered: profiles -> tenants -> members -> consents ->
--     channels -> inbox -> knowledge base -> automations -> operations.
--   * Multi-tenant safety: RLS is enabled on every tenant-scoped table and
--     policies are dropped and recreated so re-runs converge on one predicate.
--   * Neutral content: no deployment-specific identifiers, no commercial
--     catalogue, no jurisdiction-specific legal copy.
--
-- Two Supabase-provided pieces are used but intentionally not created here:
--   * `auth.uid()` / `auth.role()` and the `auth` schema (Supabase Auth).
--   * the `anon`, `authenticated` and `service_role` roles.
-- Both are present in every Supabase deployment (cloud and self-hosted).

-- ---------------------------------------------------------------------------
-- 0. Extensions and schemas
-- ---------------------------------------------------------------------------

create schema if not exists extensions;
create schema if not exists private;

-- pgvector backs the RAG embedding column; pg_trgm backs trigram fallback
-- search on chunk bodies. Both are installed in the `extensions` schema, the
-- conventional location on Supabase.
create extension if not exists vector with schema extensions;
create extension if not exists pg_trgm with schema extensions;

-- The `vector` type and the trgm/HNSW operator classes are referenced without a
-- schema qualifier throughout this file, so the session search path must
-- include the extensions schema.
set search_path = public, extensions;

-- ---------------------------------------------------------------------------
-- 1. Identity mirror: public.profiles
-- ---------------------------------------------------------------------------

create table if not exists public.profiles (
  id         uuid primary key,                 -- equals auth.users.id
  email      text not null,
  full_name  text,
  role       text not null default 'owner',    -- owner | admin | staff
  created_at timestamptz not null default now()
);

alter table public.profiles add column if not exists phone text;

comment on column public.profiles.phone is
  'Optional admin WhatsApp number, normalised to international digits without a leading plus.';

-- One profile row per auth user. The trigger is only installed when the
-- Supabase Auth schema is present so the baseline can also be applied to a
-- plain Postgres instance for validation.
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  insert into public.profiles (id, email, full_name)
  values (new.id, new.email, coalesce(new.raw_user_meta_data->>'full_name', ''))
  on conflict (id) do nothing;
  return new;
end;
$$;

revoke execute on function public.handle_new_user() from public, anon, authenticated;

do $$
begin
  if to_regclass('auth.users') is not null then
    execute 'drop trigger if exists on_auth_user_created on auth.users';
    execute 'create trigger on_auth_user_created after insert on auth.users '
            'for each row execute function public.handle_new_user()';
  end if;
end $$;

alter table public.profiles enable row level security;

drop policy if exists profiles_select_own on public.profiles;
create policy profiles_select_own on public.profiles
  for select to authenticated
  using ((select auth.uid()) = id);

drop policy if exists profiles_update_own on public.profiles;
create policy profiles_update_own on public.profiles
  for update to authenticated
  using ((select auth.uid()) = id)
  with check ((select auth.uid()) = id);

grant select on public.profiles to authenticated;
grant select, insert, update, delete on public.profiles to service_role;

-- Profile role is privileged metadata: users may only edit their own display
-- fields. Column-level grants are engine enforced, so no trigger heuristics.
revoke update on table public.profiles from anon;
revoke update on table public.profiles from authenticated;
grant update (full_name, phone) on public.profiles to authenticated;

-- ---------------------------------------------------------------------------
-- 2. Tenants
-- ---------------------------------------------------------------------------

create table if not exists public.tenants (
  id            uuid primary key default gen_random_uuid(),
  owner_id      uuid not null references public.profiles(id),
  name          text not null,
  vertical      text not null,
  status        text not null default 'draft',
  agent_config  jsonb not null default '{}'::jsonb,
  trial_ends_at timestamptz,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);

-- Draft/publish agent configuration (published snapshot + editable draft) and
-- the routing configuration that belongs to the same business.
alter table public.tenants add column if not exists agent_config_draft jsonb not null default '{}'::jsonb;
alter table public.tenants add column if not exists workflow_config    jsonb not null default '{}'::jsonb;
alter table public.tenants add column if not exists config_published_at timestamptz;

-- Funnel intent, notification preferences and owner-visible agent switches.
alter table public.tenants add column if not exists plan_intent text;
alter table public.tenants add column if not exists notify_prefs jsonb not null default '{}'::jsonb;
alter table public.tenants add column if not exists agent_paused boolean not null default false;
alter table public.tenants add column if not exists inbox_reply_scope text not null default 'all';
alter table public.tenants add column if not exists automation_enabled boolean not null default true;

-- Constraints are named and recreated so a database that predates this
-- baseline converges on the same definition.
alter table public.tenants drop constraint if exists tenants_status_check;
alter table public.tenants add constraint tenants_status_check
  check (status in ('draft','provisioning','awaiting_qr','active',
                    'suspended','expired','deleted'));

alter table public.tenants drop constraint if exists tenants_vertical_check;
alter table public.tenants add constraint tenants_vertical_check
  check (vertical in ('villa','restaurant','clinic','sales_meeting',
                      'retail','properti','logistik'));

alter table public.tenants drop constraint if exists tenants_plan_intent_check;
alter table public.tenants add constraint tenants_plan_intent_check
  check (plan_intent in ('trial','lite','starter','pro','enterprise','business'));

alter table public.tenants drop constraint if exists tenants_inbox_reply_scope_check;
alter table public.tenants add constraint tenants_inbox_reply_scope_check
  check (inbox_reply_scope in ('all','unsaved'));

create index if not exists idx_tenants_owner_id on public.tenants (owner_id);
create index if not exists idx_tenants_status on public.tenants (status);

-- Owner predicate used by the tenant-scoped policies below. SECURITY DEFINER
-- so a policy can ask the question without recursively evaluating the tenants
-- policies for the caller.
create or replace function public.owns_tenant(p_tenant uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select exists (
    select 1 from public.tenants t
     where t.id = p_tenant and t.owner_id = auth.uid())
$$;

revoke all on function public.owns_tenant(uuid) from public, anon;
grant execute on function public.owns_tenant(uuid) to authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 3. Consent evidence
-- ---------------------------------------------------------------------------

create table if not exists public.consents (
  id              uuid primary key default gen_random_uuid(),
  tenant_id       uuid not null references public.tenants(id),
  user_id         uuid not null references public.profiles(id),
  kind            text not null check (kind in ('whatsapp_link')),
  doc_version     text not null,
  terms_version   text not null,
  privacy_version text not null,
  scrolled_to_end boolean not null default false,
  user_agent      text,
  accepted_at     timestamptz not null default now()
);

create index if not exists consents_tenant_idx on public.consents (tenant_id, accepted_at desc);

comment on table public.consents is
  'Append-only consent evidence per tenant. There are deliberately no UPDATE or DELETE policies.';

-- The accepted policy tuple lives in one place so a deployment can bump it in
-- a later migration without touching the helper or its callers.
create or replace function public.current_consent_versions()
returns table (doc_version text, terms_version text, privacy_version text)
language sql
immutable
as $$
  select 'c1'::text as doc_version,
         'v1'::text as terms_version,
         'v1'::text as privacy_version
$$;

revoke all on function public.current_consent_versions() from public, anon, authenticated;
grant execute on function public.current_consent_versions() to service_role;

create or replace function public.has_current_consent(p_tenant uuid, p_user uuid)
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1
      from public.consents c
      join public.tenants t on t.id = c.tenant_id and t.owner_id = c.user_id
      cross join public.current_consent_versions() v
     where c.tenant_id = p_tenant
       and c.user_id = p_user
       and c.kind = 'whatsapp_link'
       and c.doc_version = v.doc_version
       and c.terms_version = v.terms_version
       and c.privacy_version = v.privacy_version)
$$;

revoke execute on function public.has_current_consent(uuid, uuid) from public, anon, authenticated;
grant execute on function public.has_current_consent(uuid, uuid) to service_role;

alter table public.consents enable row level security;

drop policy if exists consents_insert_own on public.consents;
drop policy if exists consents_select_own on public.consents;

create policy consents_insert_own on public.consents
  for insert to authenticated
  with check ((select auth.uid()) = user_id and public.owns_tenant(tenant_id));

create policy consents_select_own on public.consents
  for select to authenticated
  using (public.owns_tenant(tenant_id));

grant select, insert on public.consents to authenticated;
grant select, insert, update, delete on public.consents to service_role;

-- ---------------------------------------------------------------------------
-- 3b. AI Inbox consent evidence (owner opt-in / revocation audit trail)
-- ---------------------------------------------------------------------------

-- Append-only evidence independent of the channel link; no sender or activation
-- flag is changed here. Order is assigned under the tenant row lock so timestamps
-- alone never have to order concurrent requests.
create sequence if not exists public.ai_inbox_consent_event_sequence;
revoke all on sequence public.ai_inbox_consent_event_sequence from public, anon, authenticated, service_role;
grant usage, select on sequence public.ai_inbox_consent_event_sequence to service_role;

create table if not exists public.ai_inbox_consent_evidence (
  id              uuid primary key default gen_random_uuid(),
  tenant_id       uuid not null references public.tenants(id),
  owner_id        uuid not null references public.profiles(id),
  notice_version  text not null check (length(notice_version) between 1 and 120),
  notice_text     text not null check (length(notice_text) between 1 and 20000),
  notice_sha256   text not null check (notice_sha256 ~ '^[0-9a-f]{64}$'),
  explicit_opt_in boolean not null check (explicit_opt_in is true),
  event_sequence  bigint not null,
  accepted_at     timestamptz not null default now()
);

create index if not exists ai_inbox_consent_lookup on public.ai_inbox_consent_evidence
  (tenant_id, owner_id, notice_version, event_sequence desc);

create table if not exists public.ai_inbox_consent_revocations (
  id             uuid primary key default gen_random_uuid(),
  tenant_id      uuid not null references public.tenants(id),
  owner_id       uuid not null references public.profiles(id),
  event_sequence bigint not null,
  revoked_at     timestamptz not null default now()
);

create index if not exists ai_inbox_revocation_lookup on public.ai_inbox_consent_revocations
  (tenant_id, owner_id, event_sequence desc);

alter table public.ai_inbox_consent_evidence enable row level security;
alter table public.ai_inbox_consent_revocations enable row level security;

revoke all on public.ai_inbox_consent_evidence from public, anon, authenticated, service_role;
revoke all on public.ai_inbox_consent_revocations from public, anon, authenticated, service_role;
grant select on public.ai_inbox_consent_evidence to authenticated;
grant select, insert on public.ai_inbox_consent_evidence to service_role;
grant select on public.ai_inbox_consent_revocations to authenticated;
grant select, insert on public.ai_inbox_consent_revocations to service_role;

drop policy if exists ai_inbox_consent_owner_read on public.ai_inbox_consent_evidence;
create policy ai_inbox_consent_owner_read on public.ai_inbox_consent_evidence
  for select to authenticated using (
    owner_id = (select auth.uid())
    and exists (select 1 from public.tenants t
                where t.id = tenant_id and t.owner_id = (select auth.uid()))
  );

drop policy if exists ai_inbox_revocation_owner_read on public.ai_inbox_consent_revocations;
create policy ai_inbox_revocation_owner_read on public.ai_inbox_consent_revocations
  for select to authenticated using (
    owner_id = (select auth.uid())
    and exists (select 1 from public.tenants t
                where t.id = tenant_id and t.owner_id = (select auth.uid()))
  );

-- Serialize against ownership changes and never attach evidence to the wrong
-- tenant. Invoker trigger, never an RPC.
create or replace function public.ai_inbox_consent_owner_guard()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
begin
  perform 1 from public.tenants t
    where t.id = new.tenant_id and t.owner_id = new.owner_id for update;
  if not found then
    raise exception 'tenant_owner_mismatch' using errcode = 'P0001';
  end if;
  new.event_sequence := nextval('public.ai_inbox_consent_event_sequence'::regclass);
  return new;
end $$;

revoke all on function public.ai_inbox_consent_owner_guard() from public, anon, authenticated, service_role;

drop trigger if exists ai_inbox_consent_owner_guard on public.ai_inbox_consent_evidence;
create trigger ai_inbox_consent_owner_guard before insert on public.ai_inbox_consent_evidence
  for each row execute function public.ai_inbox_consent_owner_guard();

drop trigger if exists ai_inbox_revocation_owner_guard on public.ai_inbox_consent_revocations;
create trigger ai_inbox_revocation_owner_guard before insert on public.ai_inbox_consent_revocations
  for each row execute function public.ai_inbox_consent_owner_guard();

-- A previous owner who regains ownership must not silently revive an earlier
-- opt-in: a revocation is written for the new owner of the changed row.
create or replace function public.ai_inbox_invalidate_on_owner_change()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if new.owner_id is not null and new.owner_id is distinct from old.owner_id then
    insert into public.ai_inbox_consent_revocations (tenant_id, owner_id)
      values (new.id, new.owner_id);
  end if;
  return new;
end $$;

revoke all on function public.ai_inbox_invalidate_on_owner_change() from public, anon, authenticated, service_role;

drop trigger if exists ai_inbox_invalidate_on_owner_change on public.tenants;
create trigger ai_inbox_invalidate_on_owner_change after update of owner_id on public.tenants
  for each row execute function public.ai_inbox_invalidate_on_owner_change();

-- Compare-and-write after the tenant row lock; each statement takes a fresh
-- READ COMMITTED snapshot once the lock is held.
create or replace function public.ai_inbox_consent_compare_write(
  p_tenant uuid, p_owner uuid, p_expected bigint, p_action text,
  p_version text, p_text text, p_digest text
) returns text
language plpgsql
security invoker
set search_path = ''
as $$
declare
  current_revision bigint;
  inserted_id uuid;
begin
  perform 1 from public.tenants t where t.id=p_tenant and t.owner_id=p_owner for update;
  if not found then
    return 'unavailable';
  end if;
  select greatest(
    coalesce((select max(e.event_sequence) from public.ai_inbox_consent_evidence e where e.tenant_id=p_tenant), 0),
    coalesce((select max(r.event_sequence) from public.ai_inbox_consent_revocations r where r.tenant_id=p_tenant), 0)
  ) into current_revision;
  if current_revision <> p_expected then
    return 'stale';
  end if;
  if p_action = 'accept' then
    insert into public.ai_inbox_consent_evidence
      (tenant_id,owner_id,notice_version,notice_text,notice_sha256,explicit_opt_in)
      values (p_tenant,p_owner,p_version,p_text,p_digest,true) returning id into inserted_id;
  elsif p_action = 'revoke' then
    insert into public.ai_inbox_consent_revocations (tenant_id,owner_id)
      values (p_tenant,p_owner) returning id into inserted_id;
  else
    return 'unavailable';
  end if;
  return inserted_id::text;
end $$;

revoke all on function public.ai_inbox_consent_compare_write(uuid,uuid,bigint,text,text,text,text)
  from public, anon, authenticated, service_role;
grant execute on function public.ai_inbox_consent_compare_write(uuid,uuid,bigint,text,text,text,text) to service_role;

-- ---------------------------------------------------------------------------
-- 4. Tenant helpers used by RLS predicates and RPCs
-- ---------------------------------------------------------------------------

-- One owner = one business during launch: routing and billing resolve "the"
-- tenant of an owner, so a second live tenant row is refused. Restrictive:
-- it can only narrow the permissive insert policy above it.
create or replace function public.owner_has_business()
returns boolean
language sql
volatile
security definer
set search_path = pg_catalog
as $$
  select exists (
    select 1 from public.tenants
     where owner_id = (select auth.uid()) and status <> 'deleted')
$$;

revoke all on function public.owner_has_business() from public, anon, authenticated, service_role;
grant execute on function public.owner_has_business() to authenticated;

-- Record the tenant id in the owner's JWT app_metadata claim. A security
-- definer trigger is required because auth.users is writable only by trusted
-- roles while the tenant insert itself may run as `authenticated`.
create or replace function public.set_tenant_claim(p_tenant uuid, p_user uuid default null)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_owner uuid;
begin
  select t.owner_id into v_owner from public.tenants t where t.id = p_tenant;
  if v_owner is null then
    raise exception 'unknown tenant %', p_tenant using errcode = '23503';
  end if;
  if p_user is not null and p_user <> v_owner then
    raise exception 'tenant claim: user does not own tenant %', p_tenant using errcode = '42501';
  end if;
  if to_regclass('auth.users') is null then
    return;
  end if;
  update auth.users
     set raw_app_meta_data = coalesce(raw_app_meta_data, '{}'::jsonb)
                             || jsonb_build_object('tenant_id', p_tenant)
   where id = v_owner;
end;
$$;

revoke all on function public.set_tenant_claim(uuid, uuid) from public, anon, authenticated;
grant execute on function public.set_tenant_claim(uuid, uuid) to service_role;

create or replace function public.tenants_set_tenant_claim()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  if new.owner_id is not null then
    perform public.set_tenant_claim(new.id, new.owner_id);
  end if;
  return new;
end;
$$;

revoke all on function public.tenants_set_tenant_claim() from public, anon, authenticated;

drop trigger if exists tenants_set_claim on public.tenants;
create trigger tenants_set_claim
  after insert on public.tenants
  for each row execute function public.tenants_set_tenant_claim();

-- Existing owners receive the claim on their next token refresh. Idempotent:
-- only rows whose claim differs are touched.
do $$
begin
  if to_regclass('auth.users') is null then
    return;
  end if;
  with latest as (
    select distinct on (owner_id) owner_id, id
      from public.tenants
     where status <> 'deleted'
     order by owner_id, updated_at desc, created_at desc
  )
  update auth.users u
     set raw_app_meta_data = coalesce(u.raw_app_meta_data, '{}'::jsonb)
                             || jsonb_build_object('tenant_id', latest.id)
    from latest
   where u.id = latest.owner_id
     and coalesce(u.raw_app_meta_data->>'tenant_id', '') <> latest.id::text;
end $$;

-- Platform-owned tenant columns (status, trial window) are never writable by
-- the owner, only by the service role.
create or replace function public.tenants_guard()
returns trigger
language plpgsql
as $$
begin
  if coalesce(current_setting('role', true), '') = 'service_role' then
    return new;
  end if;
  if coalesce(auth.role(), '') = 'service_role' then
    return new;
  end if;
  if old.status is distinct from new.status then
    raise exception 'tenants_guard: only the service role can modify status (% -> %)',
      old.status, new.status using errcode = '42501';
  end if;
  if old.trial_ends_at is distinct from new.trial_ends_at then
    raise exception 'tenants_guard: only the service role can modify trial_ends_at'
      using errcode = '42501';
  end if;
  return new;
end;
$$;

drop trigger if exists tenants_guard on public.tenants;
create trigger tenants_guard
  before update on public.tenants
  for each row execute function public.tenants_guard();

-- The published agent_config snapshot and its publish marker may only be
-- written through publish_agent_config()/the console publish RPC, which raise
-- the transaction-local `app.publishing` flag after their own checks.
create or replace function public.tenants_block_direct_agent_config()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  if ((new.agent_config is distinct from old.agent_config and old.status <> 'draft')
      or new.config_published_at is distinct from old.config_published_at)
     and coalesce(current_setting('app.publishing', true), '') <> 'on'
     and coalesce(auth.role(), '') <> 'service_role'
     and coalesce(current_setting('role', true), '') <> 'service_role'
  then
    raise exception
      'agent_config can only be changed through publish_agent_config()'
      using errcode = '42501';
  end if;
  return new;
end;
$$;

drop trigger if exists tenants_agent_config_guard on public.tenants;
create trigger tenants_agent_config_guard
  before update on public.tenants
  for each row execute function public.tenants_block_direct_agent_config();

-- Atomic publish for the single business owned by the caller.
create or replace function public.publish_agent_config()
returns timestamptz
language plpgsql
security definer
set search_path = public
as $$
declare
  v_owner uuid := auth.uid();
  v_tenant uuid;
  v_status text;
  v_now timestamptz := now();
begin
  if v_owner is null then
    raise exception 'unauthenticated' using errcode = '42501';
  end if;
  select id, status into v_tenant, v_status
    from public.tenants
   where owner_id = v_owner
   order by created_at asc
   limit 1
   for update;
  if v_tenant is null then
    raise exception 'tenant_not_found';
  end if;
  if v_status = 'draft' and not public.has_current_consent(v_tenant, v_owner) then
    raise exception 'consent_required' using errcode = 'P0001',
      hint = 'accept the current consent document before publishing';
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

create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

drop trigger if exists tenants_set_updated_at on public.tenants;
create trigger tenants_set_updated_at
  before update on public.tenants
  for each row execute function public.set_updated_at();

-- Tenants RLS: owners read and edit their own business; money-adjacent
-- columns stay service-role-only through tenants_guard.
alter table public.tenants enable row level security;

drop policy if exists tenants_select_own on public.tenants;
create policy tenants_select_own on public.tenants
  for select to authenticated
  using ((select auth.uid()) = owner_id);

drop policy if exists tenants_insert_draft on public.tenants;
create policy tenants_insert_draft on public.tenants
  for insert to authenticated
  with check ((select auth.uid()) = owner_id and status = 'draft');

drop policy if exists tenants_update_draft on public.tenants;
create policy tenants_update_draft on public.tenants
  for update to authenticated
  using ((select auth.uid()) = owner_id and status = 'draft')
  with check ((select auth.uid()) = owner_id and status = 'draft');

drop policy if exists tenants_owner_edit_draft on public.tenants;
create policy tenants_owner_edit_draft on public.tenants
  for update to authenticated
  using ((select auth.uid()) = owner_id)
  with check ((select auth.uid()) = owner_id);

drop policy if exists tenants_one_business_per_owner on public.tenants;
create policy tenants_one_business_per_owner on public.tenants
  as restrictive
  for insert to authenticated
  with check (not public.owner_has_business());

grant select, insert, update on public.tenants to authenticated;
grant select, insert, update, delete on public.tenants to service_role;

-- ---------------------------------------------------------------------------
-- 5. Team membership and operator switches
-- ---------------------------------------------------------------------------

create table if not exists public.tenant_staff (
  id         uuid primary key default gen_random_uuid(),
  tenant_id  uuid not null references public.tenants(id) on delete cascade,
  email      text not null check (email = lower(btrim(email)) and length(email) between 3 and 254),
  user_id    uuid references public.profiles(id) on delete cascade,
  state      text not null default 'invited' check (state in ('invited','active','revoked')),
  invited_by uuid not null references public.profiles(id),
  invited_at timestamptz not null default now(),
  accepted_at timestamptz,
  revoked_at  timestamptz,
  unique (tenant_id, email),
  check (state <> 'active' or (user_id is not null and accepted_at is not null))
);

create unique index if not exists tenant_staff_active_login
  on public.tenant_staff (user_id) where state = 'active';
create index if not exists tenant_staff_pending_email
  on public.tenant_staff (email) where state = 'invited';
create index if not exists tenant_staff_tenant on public.tenant_staff (tenant_id);

alter table public.tenant_staff enable row level security;
revoke all on public.tenant_staff from public, anon, authenticated;
grant select, insert, update on public.tenant_staff to service_role;

-- Membership predicate: active staff of a tenant. Not used by the owner-scoped
-- policies below, but available to deployments that expose staff read paths.
create or replace function public.is_tenant_member(p_tenant uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select exists (
    select 1 from public.tenants t
     where t.id = p_tenant and t.owner_id = auth.uid())
  or exists (
    select 1 from public.tenant_staff s
     where s.tenant_id = p_tenant
       and s.user_id = auth.uid()
       and s.state = 'active')
$$;

revoke all on function public.is_tenant_member(uuid) from public, anon;
grant execute on function public.is_tenant_member(uuid) to authenticated, service_role;

-- Operator kill switch for one tenant's AI inbox. Owners can never read or
-- clear it; the host writes it as service_role.
create table if not exists public.tenant_admin_flags (
  tenant_id        uuid primary key references public.tenants(id) on delete cascade,
  ai_inbox_disabled boolean not null default false,
  reason           text,
  updated_at       timestamptz not null default now()
);

drop trigger if exists tenant_admin_flags_set_updated_at on public.tenant_admin_flags;
create trigger tenant_admin_flags_set_updated_at
  before update on public.tenant_admin_flags
  for each row execute function public.set_updated_at();

alter table public.tenant_admin_flags enable row level security;
revoke all on public.tenant_admin_flags from public, anon, authenticated;
grant select, insert, update, delete on public.tenant_admin_flags to service_role;

-- ---------------------------------------------------------------------------
-- 6. Console agent publication handshake
-- ---------------------------------------------------------------------------

create table if not exists public.console_agent_publications (
  tenant_id    uuid primary key references public.tenants(id) on delete cascade,
  attempt_id   uuid,
  expires_at   timestamptz,
  owner_id     uuid,
  draft        jsonb,
  confirmed_at timestamptz,
  agent_id     text
);

alter table public.console_agent_publications enable row level security;
revoke all on public.console_agent_publications from public, anon, authenticated, service_role;
grant select on public.console_agent_publications to service_role;

-- A caller can request a publish, but only the service that received the
-- provider acknowledgement can promote the captured draft.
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
  if t.status = 'draft' and not public.has_current_consent(t.id, t.owner_id) then
    raise exception 'consent_required';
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
       or t.status in ('deleted','suspended')
       or (t.status = 'draft' and not public.has_current_consent(t.id, t.owner_id)) then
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
-- 7. Channel bindings
-- ---------------------------------------------------------------------------

create table if not exists public.channel_bindings (
  id              uuid primary key default gen_random_uuid(),
  tenant_id       uuid not null references public.tenants(id) on delete cascade,
  channel         text not null check (channel in ('whatsapp','messenger','instagram','tiktok')),
  external_id     text not null,
  waba_id         text,
  display_name    text,
  phone_number    text,
  mode            text not null default 'standard' check (mode in ('standard','coexistence')),
  status          text not null default 'active' check (status in ('pending','active','revoked','error')),
  capabilities    jsonb not null default '{"voice": true, "messaging": true}'::jsonb,
  credentials_ref text,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  unique (channel, external_id)
);

create index if not exists channel_bindings_tenant on public.channel_bindings (tenant_id, channel);

drop trigger if exists channel_bindings_set_updated_at on public.channel_bindings;
create trigger channel_bindings_set_updated_at
  before update on public.channel_bindings
  for each row execute function public.set_updated_at();

alter table public.channel_bindings enable row level security;
revoke all on public.channel_bindings from public, anon, authenticated;
grant select, insert, update, delete on public.channel_bindings to service_role;

-- ---------------------------------------------------------------------------
-- 8. Meta (WhatsApp) channel state
-- ---------------------------------------------------------------------------

create table if not exists public.meta_channels (
  tenant_id        uuid primary key references public.tenants(id) on delete cascade,
  waba_id          text not null,
  phone_number_id  text not null unique,
  encrypted_token  text not null,
  writer           text not null default 'qr'
                   check (writer in ('qr','draining','validation','official','paused')),
  onboarding_mode  text not null default 'standard'
                   check (onboarding_mode in ('standard','coexistence')),
  -- Self-hosted (BYO) onboarding metadata. The open-source deployment can
  -- connect its own Meta Business portfolio (App ID + WABA ID + Phone Number
  -- ID + System User token) without Meta Tech Provider approval. The encrypted
  -- access token still lives in `encrypted_token`; these columns only carry
  -- non-secret metadata used by the setup wizard.
  app_id           text,
  verify_token     text,
  onboarding_source text not null default 'tech_provider',
  validation_peer  text,
  qr_seen_at       timestamptz,
  draining_at      timestamptz,
  drained_at       timestamptz,
  message_proven_at timestamptz,
  call_proven_at   timestamptz,
  active_at        timestamptz,
  updated_at       timestamptz not null default now()
);

-- Databases created from the pre-consolidation baseline already contain
-- `meta_channels`; re-applying this file must converge them onto the same
-- columns instead of skipping the table wholesale.
alter table public.meta_channels
  add column if not exists app_id text,
  add column if not exists verify_token text,
  add column if not exists onboarding_source text not null default 'tech_provider';

comment on column public.meta_channels.app_id is
  'Meta App ID for self-hosted (BYO) onboarding';
comment on column public.meta_channels.verify_token is
  'Webhook verify token configured for this binding (non-secret metadata)';
comment on column public.meta_channels.onboarding_source is
  'tech_provider (managed) or byo (self-hosted)';

create table if not exists public.meta_channel_peers (
  tenant_id            uuid not null references public.meta_channels on delete cascade,
  peer                 text not null,
  last_customer_message timestamptz,
  opted_out            boolean not null default false,
  primary key (tenant_id, peer)
);

create table if not exists public.meta_channel_calls (
  tenant_id    uuid not null references public.meta_channels on delete cascade,
  call_id      text not null,
  peer         text not null,
  connected_at timestamptz not null,
  ended_at     timestamptz,
  primary key (tenant_id, call_id)
);

create table if not exists public.meta_channel_events (
  tenant_id       uuid not null references public.meta_channels on delete cascade,
  event_key       text not null,
  kind            text not null check (kind in ('message','call','status')),
  payload         jsonb,
  manual_required boolean not null default false,
  reviewed_by     uuid,
  created_at      timestamptz not null default now(),
  leased_until    timestamptz,
  lease_id        uuid,
  completed_at    timestamptz,
  primary key (tenant_id, event_key)
);

create index if not exists meta_channel_events_pending
  on public.meta_channel_events (tenant_id, created_at) where completed_at is null;
create index if not exists meta_channel_events_created on public.meta_channel_events (created_at);

create table if not exists public.meta_channel_receipts (
  tenant_id   uuid not null references public.meta_channels on delete cascade,
  provider_id text not null,
  peer        text not null,
  state       text not null,
  received_at timestamptz not null default now(),
  primary key (tenant_id, provider_id, peer)
);

create table if not exists public.meta_channel_sends (
  tenant_id      uuid not null references public.meta_channels on delete cascade,
  intent_id      text not null,
  reviewed_at    timestamptz,
  reviewed_by    uuid,
  review_outcome text check (review_outcome in ('observed','not_observed')),
  operation      text not null,
  peer           text not null,
  call_id        text,
  content_hash   text not null,
  callback_key   text not null,
  provider_id    text,
  state          text not null check (state in ('sending','accepted','delivered','read','failed','unknown')),
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  primary key (tenant_id, intent_id)
);

create unique index if not exists meta_channel_sends_callback
  on public.meta_channel_sends (tenant_id, callback_key);
create unique index if not exists meta_channel_sends_by_provider
  on public.meta_channel_sends (tenant_id, provider_id)
  where provider_id is not null and operation = 'text';

-- One durable record per sync type: Meta accepts a single contact/history
-- sync request per onboarding and it must start inside the first 24 hours.
create table if not exists public.meta_channel_sync (
  tenant_id    uuid not null references public.meta_channels on delete cascade,
  sync_type    text not null check (sync_type in ('contacts','history')),
  state        text not null check (state in ('requested','completed','failed')),
  requested_at timestamptz,
  completed_at timestamptz,
  last_error   text,
  primary key (tenant_id, sync_type)
);

-- The durable event ledger also records sync bookkeeping and account update
-- notices; neither is routed to the tenant runtime.
alter table public.meta_channel_events drop constraint if exists meta_channel_events_kind_check;
alter table public.meta_channel_events add constraint meta_channel_events_kind_check
  check (kind in ('message','call','status','sync'));

drop trigger if exists meta_channels_set_updated_at on public.meta_channels;
create trigger meta_channels_set_updated_at
  before update on public.meta_channels
  for each row execute function public.set_updated_at();

drop trigger if exists meta_channel_sends_set_updated_at on public.meta_channel_sends;
create trigger meta_channel_sends_set_updated_at
  before update on public.meta_channel_sends
  for each row execute function public.set_updated_at();

alter table public.meta_channels          enable row level security;
alter table public.meta_channel_peers     enable row level security;
alter table public.meta_channel_calls     enable row level security;
alter table public.meta_channel_events    enable row level security;
alter table public.meta_channel_receipts  enable row level security;
alter table public.meta_channel_sends     enable row level security;
alter table public.meta_channel_sync      enable row level security;

-- These tables hold provider credentials and raw cloud payloads: only the
-- trusted service role may touch them. No tenant-role grants, no policies.
revoke all on public.meta_channels, public.meta_channel_peers, public.meta_channel_calls,
              public.meta_channel_events, public.meta_channel_receipts,
              public.meta_channel_sends, public.meta_channel_sync
  from public, anon, authenticated;

grant select, insert, update, delete on public.meta_channels, public.meta_channel_peers,
      public.meta_channel_calls, public.meta_channel_events, public.meta_channel_receipts,
      public.meta_channel_sends, public.meta_channel_sync
  to service_role;

-- ---------------------------------------------------------------------------
-- 9. Human inbox
-- ---------------------------------------------------------------------------

create table if not exists public.inbox_threads (
  tenant_id       uuid not null references public.tenants(id) on delete cascade,
  channel         text not null default 'whatsapp'
                  check (channel in ('whatsapp','messenger','instagram','tiktok')),
  conversation_id text not null,
  display_name    text,
  mode            text not null default 'ai' check (mode in ('ai','human')),
  generation      integer not null default 0 check (generation >= 0),
  ai_disabled     boolean not null default false,
  opted_out       boolean not null default false,
  handoff_reason  text,
  last_inbound_at timestamptz,
  last_message_at timestamptz,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  primary key (tenant_id, channel, conversation_id)
);

create index if not exists inbox_threads_recent
  on public.inbox_threads (tenant_id, last_message_at desc nulls last);

create table if not exists public.inbox_messages (
  id                  uuid primary key default gen_random_uuid(),
  tenant_id           uuid not null references public.tenants(id) on delete cascade,
  channel             text not null default 'whatsapp',
  conversation_id     text not null,
  direction           text not null check (direction in ('inbound','outbound')),
  sender              text not null check (sender in ('customer','ai','staff','system')),
  body                text,
  media               jsonb not null default '[]'::jsonb,
  provider_message_id text,
  idempotency_key     text not null,
  status              text not null default 'received'
                      check (status in ('received','queued','sent','delivered','read',
                                        'failed','blocked','template_required')),
  provider_error      text,
  actor_id            text,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  unique (tenant_id, channel, idempotency_key)
);

create index if not exists inbox_messages_thread
  on public.inbox_messages (tenant_id, channel, conversation_id, created_at desc);

drop trigger if exists inbox_threads_set_updated_at on public.inbox_threads;
create trigger inbox_threads_set_updated_at
  before update on public.inbox_threads
  for each row execute function public.set_updated_at();

drop trigger if exists inbox_messages_set_updated_at on public.inbox_messages;
create trigger inbox_messages_set_updated_at
  before update on public.inbox_messages
  for each row execute function public.set_updated_at();

alter table public.inbox_threads  enable row level security;
alter table public.inbox_messages enable row level security;

revoke all on public.inbox_threads, public.inbox_messages from public, anon, authenticated;
grant select, insert, update, delete on public.inbox_threads, public.inbox_messages
  to service_role;

-- ---------------------------------------------------------------------------
-- 10. Retrieval augmented generation
-- ---------------------------------------------------------------------------

create table if not exists public.rag_documents (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null references public.tenants(id) on delete cascade,
  title       text,
  source_type text not null check (source_type in ('file','url','paste')),
  source_id   text,
  checksum    text,
  token_count int,
  created_at  timestamptz not null default now()
);

create table if not exists public.rag_chunks (
  id              uuid primary key default gen_random_uuid(),
  document_id     uuid not null references public.rag_documents(id) on delete cascade,
  tenant_id       uuid not null references public.tenants(id) on delete cascade,
  chunk_index     int not null,
  body            text not null,
  token_count     int,
  content_hash    text not null,
  embedding_model text not null default 'text-embedding-3-small',
  embedding       vector(512),
  fts             tsvector generated always as (to_tsvector('simple', coalesce(body, ''))) stored,
  unique (document_id, chunk_index),
  unique (tenant_id, content_hash)
);

create index if not exists idx_rag_chunks_fts on public.rag_chunks using gin (fts);
create index if not exists idx_tenant_hnsw on public.rag_chunks
  using hnsw (embedding vector_cosine_ops) with (m = 16, ef_construction = 64);
create index if not exists idx_rag_chunks_tenant on public.rag_chunks (tenant_id);
create index if not exists idx_rag_chunks_document on public.rag_chunks (document_id);
create index if not exists idx_rag_documents_tenant on public.rag_documents (tenant_id);
create index if not exists idx_rag_chunks_body_trgm on public.rag_chunks using gin (body gin_trgm_ops);

-- Raw source documents live in a private storage bucket when the Supabase
-- storage schema is available (it is not part of plain Postgres validation).
-- The `public` column only exists on storage-api schemas that have been
-- migrated past the legacy bucket layout, so guard on it instead of blindly
-- assuming the modern shape.
do $$
begin
  if to_regclass('storage.buckets') is not null
     and exists (
       select 1
         from information_schema.columns
        where table_schema = 'storage'
          and table_name = 'buckets'
          and column_name = 'public'
     ) then
    insert into storage.buckets (id, name, public)
    values ('documents', 'documents', false)
    on conflict (id) do nothing;
  end if;
end $$;

-- Tenant isolation uses a session GUC set by the host: rows are visible only
-- when their tenant_id matches, and an unset/empty setting fails closed.
alter table public.rag_documents enable row level security;
alter table public.rag_documents force row level security;
alter table public.rag_chunks enable row level security;
alter table public.rag_chunks force row level security;

drop policy if exists rag_documents_tenant_select on public.rag_documents;
create policy rag_documents_tenant_select on public.rag_documents
  for select
  using (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid);

drop policy if exists rag_documents_tenant_insert on public.rag_documents;
create policy rag_documents_tenant_insert on public.rag_documents
  for insert
  with check (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid);

drop policy if exists rag_documents_tenant_update on public.rag_documents;
create policy rag_documents_tenant_update on public.rag_documents
  for update
  using (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid)
  with check (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid);

drop policy if exists rag_documents_tenant_delete on public.rag_documents;
create policy rag_documents_tenant_delete on public.rag_documents
  for delete
  using (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid);

drop policy if exists rag_chunks_tenant_select on public.rag_chunks;
create policy rag_chunks_tenant_select on public.rag_chunks
  for select
  using (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid);

drop policy if exists rag_chunks_tenant_insert on public.rag_chunks;
create policy rag_chunks_tenant_insert on public.rag_chunks
  for insert
  with check (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid);

drop policy if exists rag_chunks_tenant_update on public.rag_chunks;
create policy rag_chunks_tenant_update on public.rag_chunks
  for update
  using (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid)
  with check (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid);

drop policy if exists rag_chunks_tenant_delete on public.rag_chunks;
create policy rag_chunks_tenant_delete on public.rag_chunks
  for delete
  using (tenant_id = nullif(current_setting('app.current_tenant_id', true), '')::uuid);

grant select, insert, update, delete on public.rag_documents, public.rag_chunks to authenticated;
grant select, insert, update, delete on public.rag_documents, public.rag_chunks to service_role;

-- Pure vector search over one tenant's chunks. SECURITY INVOKER: RLS still
-- applies to the calling role.
create or replace function public.match_rag_chunks(
  query_embedding vector(512),
  tenant_filter uuid,
  match_count int default 10
)
returns table (
  id uuid,
  document_id uuid,
  tenant_id uuid,
  chunk_index int,
  body text,
  similarity double precision
)
language sql
stable
security invoker
set search_path = public, extensions
as $$
  select
    c.id,
    c.document_id,
    c.tenant_id,
    c.chunk_index,
    c.body,
    (1 - (c.embedding <=> query_embedding))::double precision as similarity
  from public.rag_chunks c
  where c.tenant_id = tenant_filter
    and c.embedding is not null
    and query_embedding is not null
  order by c.embedding <=> query_embedding asc
  limit least(match_count, 30)
$$;

grant execute on function public.match_rag_chunks(vector, uuid, int) to authenticated;
grant execute on function public.match_rag_chunks(vector, uuid, int) to service_role;

-- Hybrid retrieval: reciprocal rank fusion of full-text and vector results.
-- Both CTEs filter by tenant, and an optional query_model guard refuses to
-- mix embeddings produced by different models for the same tenant.
drop function if exists public.hybrid_search_chunks(text, vector, uuid, int);

create or replace function public.hybrid_search_chunks(
  query_text text,
  query_embedding vector(512),
  tenant_filter uuid,
  match_count int default 10,
  query_model text default null
)
returns table (
  id uuid,
  document_id uuid,
  tenant_id uuid,
  chunk_index int,
  body text,
  score double precision
)
language plpgsql
security invoker
set search_path = public, extensions
as $$
#variable_conflict use_column
begin
  if query_model is not null and query_embedding is not null and exists (
    select 1 from public.rag_chunks c
     where c.tenant_id = tenant_filter
       and c.embedding is not null
       and c.embedding_model is distinct from query_model
  ) then
    raise exception 'embedding_model_mismatch'
      using hint = 'query embedding model differs from tenant chunk embedding_model';
  end if;

  return query
  with q as (
    -- 'a' & 'b' -> 'a' | 'b'; a query without lexemes yields NULL and the
    -- full-text branch is skipped.
    select nullif(replace(plainto_tsquery('simple', query_text)::text, ' & ', ' | '), '')::tsquery as tsq
  ),
  full_text as (
    select
      c.id, c.document_id, c.tenant_id, c.chunk_index, c.body,
      row_number() over (order by ts_rank_cd(c.fts, q.tsq) desc) as rnk
    from public.rag_chunks c, q
    where c.tenant_id = tenant_filter
      and q.tsq is not null
      and c.fts @@ q.tsq
    order by ts_rank_cd(c.fts, q.tsq) desc
    limit least(match_count, 30)
  ),
  semantic as (
    select
      c.id, c.document_id, c.tenant_id, c.chunk_index, c.body,
      row_number() over (order by c.embedding <=> query_embedding asc) as rnk
    from public.rag_chunks c
    where c.tenant_id = tenant_filter
      and c.embedding is not null
      and query_embedding is not null
      and (query_model is null or c.embedding_model = query_model)
    order by c.embedding <=> query_embedding asc
    limit least(match_count, 30)
  )
  select
    coalesce(ft.id, sem.id) as id,
    coalesce(ft.document_id, sem.document_id) as document_id,
    coalesce(ft.tenant_id, sem.tenant_id) as tenant_id,
    coalesce(ft.chunk_index, sem.chunk_index) as chunk_index,
    coalesce(ft.body, sem.body) as body,
    (
      coalesce(1.0 / (50 + ft.rnk), 0) * 1.0
      + coalesce(1.0 / (50 + sem.rnk), 0) * 1.2
    )::double precision as score
  from full_text ft
  full outer join semantic sem on ft.id = sem.id
  order by score desc
  limit least(match_count, 30);
end;
$$;

grant execute on function public.hybrid_search_chunks(text, vector, uuid, int, text) to authenticated;
grant execute on function public.hybrid_search_chunks(text, vector, uuid, int, text) to service_role;

-- ---------------------------------------------------------------------------
-- 11. Automations
-- ---------------------------------------------------------------------------

create table if not exists public.automations (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null references public.tenants(id) on delete cascade,
  template_id  text,
  status       text not null default 'draft' check (status in ('draft','active','off')),
  live         jsonb not null default '{}'::jsonb check (jsonb_typeof(live) = 'object'),
  draft        jsonb not null default '{}'::jsonb check (jsonb_typeof(draft) = 'object'),
  -- Computed server side from the live version: customer | team | system.
  audience     text not null default 'team' check (audience in ('customer','team','system')),
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  activated_at timestamptz
);

create index if not exists automations_tenant_created on public.automations (tenant_id, created_at);
create index if not exists automations_tenant_status on public.automations (tenant_id, status);

drop trigger if exists automations_touch_updated_at on public.automations;
create trigger automations_touch_updated_at
  before update on public.automations
  for each row execute function public.set_updated_at();

-- One row per execution. `steps` keeps per-step results and wait positions so a
-- restarted worker resumes instead of re-sending.
create table if not exists public.automation_runs (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null references public.tenants(id) on delete cascade,
  automation_id uuid references public.automations(id) on delete cascade,
  trigger_type  text not null,
  trigger_ref   text not null default '',
  status        text not null default 'running'
                check (status in ('running','waiting','done','failed','skipped')),
  skipped_reason text,
  steps         jsonb not null default '[]'::jsonb check (jsonb_typeof(steps) = 'array'),
  started_at    timestamptz not null default now(),
  finished_at   timestamptz,
  resume_at     timestamptz,
  resume        jsonb,
  variables     jsonb not null default '{}'::jsonb,
  worker_lease  uuid
);

create index if not exists automation_runs_due
  on public.automation_runs (resume_at) where status = 'waiting';
create index if not exists automation_runs_tenant_started
  on public.automation_runs (tenant_id, started_at desc);
create unique index if not exists automation_runs_once
  on public.automation_runs (automation_id, trigger_type, trigger_ref)
  where trigger_ref <> '';
create index if not exists automation_runs_waiting
  on public.automation_runs (status, started_at) where status = 'waiting';

-- One row per delivery attempt. It is the source of the daily tenant and
-- per-customer send caps.
create table if not exists public.automation_sends (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null references public.tenants(id) on delete cascade,
  automation_id uuid references public.automations(id) on delete set null,
  run_id        uuid references public.automation_runs(id) on delete cascade,
  channel       text not null default 'whatsapp' check (channel in ('whatsapp','email','webhook')),
  step_id       text,
  recipient     text not null default '',
  direction     text not null default 'out' check (direction in ('out','in')),
  status        text not null check (status in ('sent','unknown','failed','skipped','deferred')),
  reason        text,
  created_at    timestamptz not null default now()
);

create index if not exists automation_sends_tenant_created
  on public.automation_sends (tenant_id, created_at desc);
create index if not exists automation_sends_customer_window
  on public.automation_sends (tenant_id, recipient, created_at desc)
  where direction = 'out' and status in ('sent','unknown');
create unique index if not exists automation_sends_once
  on public.automation_sends (run_id, step_id)
  where step_id is not null;

-- STOP/opt-out replies mark a recipient as no longer receiving automations
-- from that tenant; every later automation honours the row.
create table if not exists public.automation_optouts (
  tenant_id  uuid not null references public.tenants(id) on delete cascade,
  recipient  text not null,
  source     text not null default 'stop_reply',
  created_at timestamptz not null default now(),
  primary key (tenant_id, recipient)
);

-- Durable dispatch per (tenant, trigger, step), separate from the execution
-- log. `key` is a hash of the intent.
create table if not exists public.automation_effects (
  tenant_id     uuid not null references public.tenants(id) on delete cascade,
  key           text not null check (key ~ '^[0-9a-f]{64}$'),
  automation_id uuid not null references public.automations(id) on delete cascade,
  revision      text not null,
  kind          text not null check (kind in ('message','notify','webhook')),
  recipient     text not null default '',
  ticket_call_id text not null default '',
  ticket_source text not null default '',
  status        text not null default 'claimed'
                check (status in ('claimed','queued','sent','unknown','failed','skipped')),
  created_at    timestamptz not null default now(),
  primary key (tenant_id, key)
);

create index if not exists automation_effects_quota
  on public.automation_effects (tenant_id, created_at)
  where kind = 'message' and status not in ('failed','skipped');

-- Webhook signing keys are kept away from tenants/agent_config reads.
create table if not exists public.automation_webhook_credentials (
  tenant_id   uuid primary key references public.tenants(id) on delete cascade,
  signing_key text not null
);

alter table public.automations                   enable row level security;
alter table public.automation_runs               enable row level security;
alter table public.automation_sends              enable row level security;
alter table public.automation_optouts            enable row level security;
alter table public.automation_effects            enable row level security;
alter table public.automation_webhook_credentials enable row level security;

revoke all on public.automations from public, anon, authenticated, service_role;
revoke all on public.automation_runs from public, anon, authenticated, service_role;
revoke all on public.automation_sends from public, anon, authenticated, service_role;
revoke all on public.automation_optouts from public, anon, authenticated, service_role;

grant select on public.automations, public.automation_runs,
      public.automation_sends, public.automation_optouts to authenticated;
grant select, insert, update, delete on public.automations to service_role;
grant select, insert, update on public.automation_runs to service_role;
grant select, insert on public.automation_sends to service_role;
grant select, insert, delete on public.automation_optouts to service_role;
grant delete on public.automations to authenticated;

drop policy if exists automations_owner_read on public.automations;
create policy automations_owner_read on public.automations
  for select to authenticated
  using (public.owns_tenant(tenant_id));

drop policy if exists automations_owner_write on public.automations;
create policy automations_owner_write on public.automations
  for all to authenticated
  using (public.owns_tenant(tenant_id))
  with check (public.owns_tenant(tenant_id));

drop policy if exists automation_runs_owner_read on public.automation_runs;
create policy automation_runs_owner_read on public.automation_runs
  for select to authenticated
  using (public.owns_tenant(tenant_id));

drop policy if exists automation_sends_owner_read on public.automation_sends;
create policy automation_sends_owner_read on public.automation_sends
  for select to authenticated
  using (public.owns_tenant(tenant_id));

drop policy if exists automation_optouts_owner_read on public.automation_optouts;
create policy automation_optouts_owner_read on public.automation_optouts
  for select to authenticated
  using (public.owns_tenant(tenant_id));

drop policy if exists automation_optouts_owner_write on public.automation_optouts;
create policy automation_optouts_owner_write on public.automation_optouts
  for all to authenticated
  using (public.owns_tenant(tenant_id))
  with check (public.owns_tenant(tenant_id));

revoke all on public.automation_effects, public.automation_webhook_credentials
  from public, anon, authenticated;
grant select, insert, update on public.automation_effects to service_role;
grant select, insert, update on public.automation_webhook_credentials to service_role;

-- Customer-facing automations always start as a draft: an insert that already
-- claims to be active for a customer audience is refused unless it carries the
-- server-side activation marker.
create or replace function public.automations_require_draft_first()
returns trigger
language plpgsql
as $$
begin
  if tg_op = 'INSERT'
     and new.status = 'active'
     and new.audience = 'customer'
     and new.activated_at is null then
    raise exception
      'customer automations must start as a draft and be activated by the server'
      using errcode = '42501';
  end if;
  return new;
end;
$$;

drop trigger if exists automations_require_draft_first on public.automations;
create trigger automations_require_draft_first
  before insert on public.automations
  for each row execute function public.automations_require_draft_first();

-- Serialize capacity reservations per tenant and recheck the live definition
-- inside the claim. Returns a small jsonb decision document.
create or replace function public.claim_automation_effect(
  p_tenant uuid, p_key text, p_automation uuid, p_live jsonb, p_revision text, p_kind text,
  p_recipient text, p_call text, p_source text, p_day_start timestamptz,
  p_tenant_cap integer, p_customer_cap integer
) returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  previous public.automation_effects%rowtype;
  qr_blocked boolean;
begin
  perform 1 from public.tenants
   where id = p_tenant and automation_enabled and not agent_paused
     and status not in ('suspended','expired','deleted')
   for update;
  if not found then
    return '{"status":"skipped","reason":"tenant_inactive"}'::jsonb;
  end if;
  if p_kind = 'message' and pg_catalog.to_regclass('public.meta_channels') is not null then
    -- A Meta channel cutover locks the same tenant row before declaring the QR
    -- writer drained; skip while the QR writer is no longer authoritative.
    execute 'select exists(select 1 from public.meta_channels where tenant_id=$1 and writer <> ''qr'')'
      into qr_blocked using p_tenant;
    if qr_blocked then
      return '{"status":"skipped","reason":"qr_not_writer"}'::jsonb;
    end if;
  end if;
  perform 1 from public.automations
   where id = p_automation and tenant_id = p_tenant and status = 'active'
     and live = p_live
   for share;
  if not found then
    return '{"status":"skipped","reason":"workflow_changed"}'::jsonb;
  end if;
  if p_kind = 'message'
     and (p_recipient !~ '^[0-9]{8,20}$'
          or exists(select 1 from public.automation_optouts
                     where tenant_id = p_tenant and recipient = p_recipient)) then
    return '{"status":"skipped","reason":"recipient_unavailable"}'::jsonb;
  end if;
  select * into previous from public.automation_effects
   where tenant_id = p_tenant and key = p_key;
  if found then
    if previous.automation_id <> p_automation or previous.kind <> p_kind
       or previous.recipient <> p_recipient or previous.revision <> p_revision then
      return '{"status":"skipped","reason":"intent_changed"}'::jsonb;
    end if;
    return jsonb_build_object('status', previous.status, 'acquired', false);
  end if;
  if p_kind = 'message' and (select count(*) from public.automation_effects
                              where tenant_id = p_tenant and kind = 'message'
                                and created_at >= p_day_start
                                and status not in ('failed','skipped')) >= p_tenant_cap then
    return '{"status":"skipped","reason":"daily_tenant_cap"}'::jsonb;
  end if;
  if p_kind = 'message' and (select count(*) from public.automation_effects
                              where tenant_id = p_tenant and kind = 'message'
                                and recipient = p_recipient
                                and created_at >= now() - interval '24 hours'
                                and status not in ('failed','skipped')) >= p_customer_cap then
    return '{"status":"skipped","reason":"daily_customer_cap"}'::jsonb;
  end if;
  insert into public.automation_effects
    (tenant_id, key, automation_id, revision, kind, recipient, ticket_call_id, ticket_source)
  values
    (p_tenant, p_key, p_automation, p_revision, p_kind, p_recipient, p_call, p_source);
  return '{"status":"claimed","acquired":true}'::jsonb;
end;
$$;

revoke all on function public.claim_automation_effect(uuid, text, uuid, jsonb, text, text, text, text, text, timestamptz, integer, integer)
  from public, anon, authenticated;
grant execute on function public.claim_automation_effect(uuid, text, uuid, jsonb, text, text, text, text, text, timestamptz, integer, integer)
  to service_role;

-- ---------------------------------------------------------------------------
-- 12. Verified data policy deletion requests
-- ---------------------------------------------------------------------------

create table if not exists public.data_policy_delete_requests (
  tenant_id    uuid primary key references public.tenants(id),
  owner_id     uuid not null references public.profiles(id),
  requested_at timestamptz not null default now(),
  verified_by  text not null,
  receipt      text not null,
  created_at   timestamptz not null default now()
);

comment on table public.data_policy_delete_requests is
  'Durable verified deletion requests: first write wins, server clock, bound to tenant and canonical owner.';

alter table public.data_policy_delete_requests enable row level security;
revoke all on table public.data_policy_delete_requests from public, anon, authenticated;
grant select, insert on table public.data_policy_delete_requests to service_role;

drop policy if exists data_policy_delete_requests_select_own on public.data_policy_delete_requests;
create policy data_policy_delete_requests_select_own on public.data_policy_delete_requests
  for select to authenticated
  using (public.owns_tenant(tenant_id));

-- Binding guard: the tenant must exist, owner_id must equal the tenant's
-- canonical owner at write time, and the evidence fields must be non-blank.
-- Requests are immutable tombstones.
create or replace function public.data_policy_request_guard()
returns trigger
language plpgsql
as $$
declare
  v_owner uuid;
begin
  if tg_op = 'INSERT' then
    select t.owner_id into v_owner from public.tenants t where t.id = new.tenant_id;
    if not found then
      raise exception 'data_policy_request_guard: unknown tenant %', new.tenant_id
        using errcode = '42501';
    end if;
    if new.owner_id is distinct from v_owner then
      raise exception 'data_policy_request_guard: owner binding mismatch for tenant %', new.tenant_id
        using errcode = '42501';
    end if;
    if new.verified_by is null or btrim(new.verified_by) = '' then
      raise exception 'data_policy_request_guard: verified_by required'
        using errcode = '23514';
    end if;
    if new.receipt is null or btrim(new.receipt) = '' then
      raise exception 'data_policy_request_guard: receipt required'
        using errcode = '23514';
    end if;
    return new;
  end if;
  raise exception 'data_policy_request_guard: verified requests are immutable (% forbidden)', tg_op
    using errcode = '42501';
end;
$$;

drop trigger if exists data_policy_request_guard on public.data_policy_delete_requests;
create trigger data_policy_request_guard
  before insert or update or delete on public.data_policy_delete_requests
  for each row execute function public.data_policy_request_guard();

-- ---------------------------------------------------------------------------
-- 13. Broadcast drafts (simulation only, no delivery queue)
-- ---------------------------------------------------------------------------

create table if not exists public.broadcast_drafts (
  tenant_id  uuid not null references public.tenants(id) on delete cascade,
  id         uuid not null,
  revision   integer not null default 1 check (revision > 0),
  name       text not null check (length(name) between 1 and 100),
  message    text not null check (length(message) between 1 and 4096),
  segment    text not null default '' check (length(segment) <= 80),
  entries    jsonb not null default '[]'
             check (jsonb_typeof(entries) = 'array' and jsonb_array_length(entries) <= 1000),
  updated_at timestamptz not null default now(),
  primary key (tenant_id, id)
);

create index if not exists broadcast_drafts_recent
  on public.broadcast_drafts (tenant_id, updated_at desc, id);

drop trigger if exists broadcast_drafts_set_updated_at on public.broadcast_drafts;
create trigger broadcast_drafts_set_updated_at
  before update on public.broadcast_drafts
  for each row execute function public.set_updated_at();

alter table public.broadcast_drafts enable row level security;
revoke all on public.broadcast_drafts from public, anon, authenticated, service_role;
grant select, insert, update on public.broadcast_drafts to service_role;

-- A simulation only reads the draft and the tenant's existing STOP records at
-- the same database snapshot; nothing is queued.
create or replace function public.simulate_broadcast_draft(p_tenant uuid, p_id uuid, p_revision integer)
returns jsonb
language sql
stable
security invoker
set search_path = ''
as $$
  with draft as (
    select * from public.broadcast_drafts
     where tenant_id = p_tenant and id = p_id and revision = p_revision
  ), entries as (
    select r.*, (d.segment = '' or lower(r.segment) = lower(d.segment)) as matches
      from draft d
      cross join lateral jsonb_to_recordset(d.entries)
        as r(phone text, segment text, consent text, reference text)
  ), optouts as materialized (
    select regexp_replace(regexp_replace(recipient, '[^0-9]', '', 'g'), '^0', '62') as phone
      from public.automation_optouts
     where tenant_id = p_tenant
  ), per_phone as (
    -- A withdrawal excludes the same number even if it appeared under another segment.
    select phone,
           bool_or(consent = 'withdrawn') or phone in (select phone from optouts) as opted_out,
           bool_or(consent = 'yes' and length(trim(reference)) > 0) as recorded_permission
      from entries e
     where phone <> ''
     group by phone
    having bool_or(matches)
  ), counts as (
    select count(*) filter (where matches) as input,
           count(*) filter (where matches and phone = '') as invalid
      from entries
  )
  select jsonb_build_object(
    'rows_in_segment', c.input,
    'invalid', c.invalid,
    'unique_contacts', (select count(*) from per_phone),
    'duplicates', c.input - c.invalid - (select count(*) from per_phone),
    'opted_out', (select count(*) from per_phone where opted_out),
    'missing_consent', (select count(*) from per_phone where not opted_out and not recorded_permission),
    'candidates', (select count(*) from per_phone where not opted_out and recorded_permission),
    'sent', 0)
  from counts c
  where exists (select 1 from draft)
$$;

revoke all on function public.simulate_broadcast_draft(uuid, uuid, integer) from public, anon, authenticated;
grant execute on function public.simulate_broadcast_draft(uuid, uuid, integer) to service_role;

-- ---------------------------------------------------------------------------
-- 14. Usage metering, concurrency leases, entitlements, audit trail
-- ---------------------------------------------------------------------------

-- Append-only metering, written only by the control plane.
create table if not exists public.usage_events (
  id          bigint generated always as identity primary key,
  tenant_id   uuid not null references public.tenants(id),
  call_id     text,
  seconds     int not null,
  kind        text not null default 'call_seconds',
  reported_at timestamptz not null,
  ingested_at timestamptz not null default now()
);

-- A retried relay whose first answer was lost must not bill the same call twice.
create unique index if not exists usage_events_call_once
  on public.usage_events (tenant_id, call_id, kind)
  where call_id is not null and kind = 'call_seconds';
-- One AI chat reply is charged once per inbound message id.
create unique index if not exists usage_events_chat_once
  on public.usage_events (tenant_id, call_id, kind)
  where call_id is not null and kind = 'chat_reply';
create index if not exists usage_events_tenant_reported
  on public.usage_events (tenant_id, reported_at desc);

alter table public.usage_events enable row level security;

drop policy if exists usage_events_select_own on public.usage_events;
create policy usage_events_select_own on public.usage_events
  for select to authenticated
  using (public.owns_tenant(tenant_id));

grant select on public.usage_events to authenticated;
grant select, insert on public.usage_events to service_role;

-- Concurrent-call cap per tenant.
create table if not exists public.call_leases (
  tenant_id   uuid not null references public.tenants(id) on delete cascade,
  call_id     text not null,
  channel     text not null default 'whatsapp',
  acquired_at timestamptz not null default now(),
  expires_at  timestamptz not null,
  primary key (tenant_id, call_id)
);

create index if not exists call_leases_live on public.call_leases (tenant_id, expires_at);

alter table public.call_leases enable row level security;
revoke all on public.call_leases from public, anon, authenticated;
grant select, insert, update, delete on public.call_leases to service_role;

-- Credit threshold notifications, deduplicated per cycle.
create table if not exists public.credit_alerts (
  tenant_id  uuid not null references public.tenants(id) on delete cascade,
  threshold  smallint not null check (threshold between 1 and 100),
  cycle_key  text not null,
  notified_at timestamptz not null default now(),
  primary key (tenant_id, threshold, cycle_key)
);

alter table public.credit_alerts enable row level security;
revoke all on public.credit_alerts from public, anon, authenticated;
grant select, insert, update, delete on public.credit_alerts to service_role;

-- Optional product add-ons granted to a tenant.
create table if not exists public.tenant_addons (
  id         uuid primary key default gen_random_uuid(),
  tenant_id  uuid not null references public.tenants(id) on delete cascade,
  addon_code text not null,
  status     text not null check (status in ('active','trial','pilot_override','expired','revoked')),
  period_end timestamptz,
  granted_by text,
  note       text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (tenant_id, addon_code)
);

create index if not exists idx_tenant_addons_lookup
  on public.tenant_addons (tenant_id, addon_code, status);

drop trigger if exists tenant_addons_set_updated_at on public.tenant_addons;
create trigger tenant_addons_set_updated_at
  before update on public.tenant_addons
  for each row execute function public.set_updated_at();

alter table public.tenant_addons enable row level security;

drop policy if exists tenant_addons_owner_read on public.tenant_addons;
create policy tenant_addons_owner_read on public.tenant_addons
  for select to authenticated
  using (public.owns_tenant(tenant_id));

grant select on public.tenant_addons to authenticated;
grant select, insert, update, delete on public.tenant_addons to service_role;

-- Owner-visible activity log. Append-only for everyone below the table owner;
-- rows leave with their tenant through the cascade.
create table if not exists public.audit_events (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null references public.tenants(id) on delete cascade,
  actor_id    uuid,
  actor_email text,
  action      text not null,
  category    text not null check (category in
               ('reservations','inbox','agent','knowledge','settings','billing','account')),
  target      text,
  detail      jsonb not null default '{}'::jsonb check (jsonb_typeof(detail) = 'object'),
  created_at  timestamptz not null default now()
);

create index if not exists audit_events_tenant_created
  on public.audit_events (tenant_id, created_at desc);

alter table public.audit_events enable row level security;

drop policy if exists audit_events_owner_read on public.audit_events;
create policy audit_events_owner_read on public.audit_events
  for select to authenticated
  using (public.owns_tenant(tenant_id));

revoke all on public.audit_events from public, anon, authenticated, service_role;
grant select on public.audit_events to authenticated;
grant select, insert on public.audit_events to service_role;

-- Read-only alias for deployments and integrations that refer to the audit
-- trail as `audit_logs`. security_invoker keeps the caller's RLS in force.
create or replace view public.audit_logs
  with (security_invoker = true) as
  select id, tenant_id, actor_id, actor_email, action, category, target, detail, created_at
    from public.audit_events;

grant select on public.audit_logs to authenticated;
grant select on public.audit_logs to service_role;

-- ---------------------------------------------------------------------------
-- 15. Tenant deletion cleanup
-- ---------------------------------------------------------------------------

-- Tenant deletion is normally a status transition. On that path erase channel
-- enrollment credentials and outstanding team invitations as well.
create or replace function private.clear_staff_and_meta_on_deletion()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  delete from public.meta_channels where tenant_id = new.id;
  delete from public.tenant_staff where tenant_id = new.id;
  return new;
end;
$$;

revoke all on function private.clear_staff_and_meta_on_deletion() from public, anon, authenticated;

drop trigger if exists clear_staff_and_meta_on_deletion on public.tenants;
create trigger clear_staff_and_meta_on_deletion
  after update of status on public.tenants
  for each row
  when (new.status = 'deleted' and old.status is distinct from new.status)
  execute function private.clear_staff_and_meta_on_deletion();

-- ---------------------------------------------------------------------------
-- 16. Sequence privileges
-- ---------------------------------------------------------------------------

grant usage, select on all sequences in schema public to service_role;

-- ---------------------------------------------------------------------------
-- Single-business self-hosted install.
--
-- A self-hosted deployment normally represents ONE business: the first signup
-- claims that business and later people join as staff. This migration adds the
-- two pieces the application layer needs without touching the existing
-- multi-tenant schema:
--
--   * `install_claim` — a one-row table that gives the claim a *uniqueness
--     guarantee*. Concurrent first signups serialize on the primary key, so
--     exactly one of them can create the tenant. Nothing is dropped; a
--     deployment that sets ALLOW_ADDITIONAL_TENANTS=true simply never writes
--     this row and keeps the old "every signup creates its own tenant" path.
--   * invitation tokens on `tenant_staff` (the members table) so an owner can
--     copy a single-use link when no email provider is configured.
--
-- Idempotent: safe to apply twice, like the baseline.
-- ---------------------------------------------------------------------------

-- ---------------------------------------------------------------------------
-- 1. Install claim (singleton)
-- ---------------------------------------------------------------------------

create table if not exists public.install_claim (
  id            boolean primary key default true check (id),
  tenant_id     uuid unique references public.tenants(id) on delete cascade,
  claimed_by    uuid not null references public.profiles(id),
  business_name text not null,
  claimed_at    timestamptz not null default now()
);

comment on table public.install_claim is
  'Single row that proves which tenant owns this self-hosted install. Written only through claim_install_owner().';

alter table public.install_claim enable row level security;
revoke all on public.install_claim from public, anon, authenticated;
grant select on public.install_claim to service_role;

-- ---------------------------------------------------------------------------
-- 2. Claim the install as the owner (atomic, race-safe)
-- ---------------------------------------------------------------------------

-- Called by the API as service_role. The function itself runs as the migration
-- owner (a superuser), so it bypasses the owner-facing insert policy while the
-- uniqueness guarantee below still serializes concurrent callers:
--
--   1. a caller who already owns a business is resumed (idempotent retries),
--   2. otherwise exactly one concurrent caller succeeds at
--      `insert into install_claim ... on conflict (id) do nothing`,
--   3. only that winner creates the tenant, inside the same transaction.
--
-- `p_allow_additional` restores the legacy multi-tenant behaviour: it skips the
-- singleton and creates a tenant for the caller (each signup gets its own).
create or replace function public.claim_install_owner(
  p_user uuid,
  p_name text,
  p_vertical text,
  p_slug text,
  p_allow_additional boolean,
  p_email text
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_existing uuid;
  v_claimed uuid;
  v_tenant uuid;
  v_inserted boolean;
  v_email text := lower(btrim(coalesce(p_email, '')));
begin
  if p_user is null then
    raise exception 'unauthenticated' using errcode = '42501';
  end if;

  -- 1. Resume: this account already owns a business.
  select t.id into v_existing
    from public.tenants t
   where t.owner_id = p_user and t.status <> 'deleted'
   order by t.created_at, t.id
   limit 1;
  if v_existing is not null then
    return jsonb_build_object('status', 'owner', 'tenant_id', v_existing, 'created', false);
  end if;

  -- 2. Legacy multi-tenant mode: one tenant per signup, no install claim.
  if coalesce(p_allow_additional, false) then
    insert into public.tenants (owner_id, name, vertical, status, agent_config)
    values (p_user, p_name, p_vertical, 'draft',
            jsonb_build_object('language', 'en', 'install_slug', p_slug, 'onboarding_step', 0))
    returning id into v_tenant;
    return jsonb_build_object('status', 'owner', 'tenant_id', v_tenant, 'created', true);
  end if;

  -- 3. Fast path: the install is already claimed.
  select ic.tenant_id into v_claimed from public.install_claim ic where ic.id for update;
  if v_claimed is not null then
    return jsonb_build_object('status', 'claimed', 'tenant_id', v_claimed, 'created', false);
  end if;

  -- 4. The unique primary key is the race breaker. A concurrent caller blocks
  --    here until the winner commits, then sees `on conflict` and inserts
  --    nothing, so `found` is false.
  insert into public.install_claim (id, claimed_by, business_name, claimed_at)
  values (true, p_user, p_name, now())
  on conflict (id) do nothing;
  v_inserted := found;

  if not v_inserted then
    select ic.tenant_id into v_claimed from public.install_claim ic where ic.id;
    return jsonb_build_object('status', 'claimed', 'tenant_id', v_claimed, 'created', false);
  end if;

  insert into public.tenants (owner_id, name, vertical, status, agent_config)
  values (p_user, p_name, p_vertical, 'draft',
          jsonb_build_object('language', 'en', 'install_slug', p_slug, 'onboarding_step', 0))
  returning id into v_tenant;

  update public.install_claim set tenant_id = v_tenant where id;

  return jsonb_build_object('status', 'owner', 'tenant_id', v_tenant, 'created', true);
end;
$$;

revoke all on function public.claim_install_owner(uuid, text, text, text, boolean, text)
  from public, anon, authenticated;
grant execute on function public.claim_install_owner(uuid, text, text, text, boolean, text)
  to service_role;

-- Existing membership lookup used before applying the signup policy. It keeps
-- an active staff account working on every later sign-in (and when
-- PUBLIC_SIGNUP_MODE=disabled) instead of treating it as a new signup.
create or replace function public.install_member_role(p_user uuid)
returns jsonb
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select case
   when exists (select 1 from public.tenants t
                 where t.owner_id = p_user and t.status <> 'deleted')
   then jsonb_build_object('role', 'owner',
          'tenant_id', (select t.id from public.tenants t
                         where t.owner_id = p_user and t.status <> 'deleted'
                         order by t.created_at, t.id limit 1))
   when exists (select 1 from public.tenant_staff m
                  join public.install_claim ic on ic.tenant_id = m.tenant_id
                 where ic.id and m.user_id = p_user and m.state = 'active')
   then jsonb_build_object('role', 'staff',
          'tenant_id', (select m.tenant_id from public.tenant_staff m
                         join public.install_claim ic on ic.tenant_id = m.tenant_id
                        where ic.id and m.user_id = p_user and m.state = 'active'
                        order by m.accepted_at nulls last limit 1))
   else jsonb_build_object('role', 'none', 'tenant_id', null)
  end
$$;

revoke all on function public.install_member_role(uuid) from public, anon, authenticated;
grant execute on function public.install_member_role(uuid) to service_role;

-- ---------------------------------------------------------------------------
-- 3. Join the one business as staff
-- ---------------------------------------------------------------------------

-- `PUBLIC_SIGNUP_MODE=staff`: a later signup joins the install's tenant with
-- the staff role instead of getting a business of its own. The unique indexes
-- on tenant_staff ((tenant_id,email) and user_id where active) remain the
-- guarantee that an account cannot be bound twice.
create or replace function public.join_install_staff(p_user uuid, p_email text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_tenant uuid;
  v_owner uuid;
  v_id uuid;
  v_email text := lower(btrim(coalesce(p_email, '')));
begin
  if p_user is null then
    raise exception 'unauthenticated' using errcode = '42501';
  end if;
  if length(v_email) < 3 or position('@' in v_email) < 2 then
    return jsonb_build_object('status', 'needs_email');
  end if;

  select ic.tenant_id, t.owner_id into v_tenant, v_owner
    from public.install_claim ic
    join public.tenants t on t.id = ic.tenant_id
   where ic.id and t.status <> 'deleted'
   for update of ic;
  if v_tenant is null then
    return jsonb_build_object('status', 'unclaimed');
  end if;

  -- An owner can never also become staff of the same install.
  if exists (select 1 from public.tenants t
              where t.owner_id = p_user and t.status <> 'deleted') then
    return jsonb_build_object('status', 'owner', 'tenant_id', v_tenant);
  end if;

  insert into public.tenant_staff as m (tenant_id, email, user_id, state, invited_by, accepted_at)
  values (v_tenant, v_email, p_user, 'active', v_owner, now())
  on conflict (tenant_id, email) do update
     set state = 'active',
         user_id = excluded.user_id,
         accepted_at = coalesce(m.accepted_at, now()),
         revoked_at = null,
         invite_token_hash = null,
         invite_expires_at = null
   where m.state in ('invited', 'active')
  returning id into v_id;

  if v_id is null then
    return jsonb_build_object('status', 'conflict', 'tenant_id', v_tenant);
  end if;
  return jsonb_build_object('status', 'staff', 'tenant_id', v_tenant);
end;
$$;

revoke all on function public.join_install_staff(uuid, text) from public, anon, authenticated;
grant execute on function public.join_install_staff(uuid, text) to service_role;

-- ---------------------------------------------------------------------------
-- 4. Invitation tokens on the members table (tenant_staff)
-- ---------------------------------------------------------------------------

alter table public.tenant_staff add column if not exists invite_token_hash text;
alter table public.tenant_staff add column if not exists invite_expires_at timestamptz;

comment on column public.tenant_staff.invite_token_hash is
  'SHA-256 of the single-use invitation token. NULL once accepted, revoked or reissued.';

create unique index if not exists tenant_staff_invite_token
  on public.tenant_staff (invite_token_hash)
  where invite_token_hash is not null;

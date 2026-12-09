-- ---------------------------------------------------------------------------
-- 0010 — First-run onboarding state for the WhatsApp one-paste wizard
--
-- A self-hoster connects their own Meta app in one pass: paste the App ID, App
-- secret and access token, let the server discover the WhatsApp Business
-- Account, link the app, register the webhook, register the number and prove
-- inbound traffic. This migration stores where that pass stopped, so a restart,
-- a container rebuild or a skipped step never loses progress.
--
-- Two design choices:
--
--   * The state row is keyed by tenant and is the only mutable row. Every
--     transition also appends one row to `meta_onboarding_events`, which is the
--     audit trail `reset` must not delete.
--   * The credentials saved before a WABA is known live in a sibling table
--     (`meta_onboarding_secrets`) rather than as new columns on
--     `meta_channels`. `meta_channels.waba_id` and `phone_number_id` are NOT
--     NULL and `phone_number_id` is UNIQUE, so a row cannot exist until the
--     binding is known. The sibling table holds the same Fernet ciphertext
--     produced by `src.meta_channel.encrypt_secret`, never a raw value.
--
-- Idempotent and additive: re-running this file leaves the same schema.
-- ---------------------------------------------------------------------------

-- ---------------------------------------------------------------------------
-- 1. Wizard state
-- ---------------------------------------------------------------------------

create table if not exists public.meta_onboarding_state (
  tenant_id  uuid primary key references public.tenants(id) on delete cascade,
  -- Ordered stages. `inbound_proven` is the only terminal stage.
  stage      text not null default 'idle'
             check (stage in ('idle','secrets_saved','token_verified',
                              'waba_resolved','app_linked','webhook_registered',
                              'number_ready','inbound_proven')),
  -- Non-secret facts: resolved ids, the discovery path, the verify token,
  -- token expiry, masked ids and the D2/D5 skip flags. Never a secret.
  payload    jsonb not null default '{}'::jsonb,
  -- Last time the person skipped a step (D2 "Later", D5 "Skip for now").
  skipped_at timestamptz,
  updated_at timestamptz not null default now()
);

comment on table public.meta_onboarding_state is
  'Per-tenant position in the one-paste WhatsApp wizard; payload holds non-secret facts only.';
comment on column public.meta_onboarding_state.payload is
  'Non-secret facts (ids, discovery path, verify token, expiry, D2/D5 skips). No token, secret or PIN.';

-- ---------------------------------------------------------------------------
-- 2. Pre-binding credentials
-- ---------------------------------------------------------------------------

create table if not exists public.meta_onboarding_secrets (
  tenant_id            uuid primary key references public.tenants(id) on delete cascade,
  app_id               text,
  -- Same Fernet scheme as meta_channels.encrypted_token
  -- (META_TOKEN_ENCRYPTION_KEY via src.meta_channel.encrypt_secret).
  app_secret_encrypted text,
  app_secret_updated_at timestamptz,
  access_token_encrypted text,
  token_updated_at     timestamptz,
  -- Shared handshake string (vn-verify-<hex>), shown to the user on purpose.
  verify_token         text,
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now()
);

comment on table public.meta_onboarding_secrets is
  'Credentials saved before a WABA is known. Ciphertext only, same Fernet key as meta_channels.';
comment on column public.meta_onboarding_secrets.access_token_encrypted is
  'Cleared once the binding copies the token into meta_channels.encrypted_token.';

-- ---------------------------------------------------------------------------
-- 3. Audit trail (survives reset)
-- ---------------------------------------------------------------------------

create table if not exists public.meta_onboarding_events (
  id         bigint generated always as identity primary key,
  tenant_id  uuid not null references public.tenants(id) on delete cascade,
  stage      text not null,
  event      text not null check (event ~ '^[a-z_]{2,32}$'),
  created_at timestamptz not null default now()
);

create index if not exists meta_onboarding_events_recent
  on public.meta_onboarding_events (tenant_id, created_at desc);

comment on table public.meta_onboarding_events is
  'One row per wizard transition or reset. Kept when the state row is reset.';

-- ---------------------------------------------------------------------------
-- 4. Grants and RLS (matching the other meta_* tables)
-- ---------------------------------------------------------------------------

alter table public.meta_onboarding_state   enable row level security;
alter table public.meta_onboarding_secrets enable row level security;
alter table public.meta_onboarding_events  enable row level security;

revoke all on public.meta_onboarding_state, public.meta_onboarding_secrets,
  public.meta_onboarding_events from public;

do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on public.meta_onboarding_state, public.meta_onboarding_secrets, public.meta_onboarding_events from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on public.meta_onboarding_state, public.meta_onboarding_secrets, public.meta_onboarding_events from authenticated';
  end if;
end $$;

grant select, insert, update, delete on public.meta_onboarding_state,
  public.meta_onboarding_secrets, public.meta_onboarding_events to service_role;

-- ---------------------------------------------------------------------------
-- 5. updated_at trigger for the secrets row only (the state row writes its own)
-- ---------------------------------------------------------------------------

create or replace function public.touch_meta_onboarding_secrets()
returns trigger language plpgsql as $$
begin
  new.updated_at := now();
  return new;
end $$;

drop trigger if exists meta_onboarding_secrets_touch on public.meta_onboarding_secrets;
create trigger meta_onboarding_secrets_touch
  before update on public.meta_onboarding_secrets
  for each row execute function public.touch_meta_onboarding_secrets();

-- ---------------------------------------------------------------------------
-- 0009 — Agent MCP server: tenant agent tokens, tool audit, WhatsApp token links
--
-- A business owner can hand their own AI agent (Claude Code/Desktop, Codex,
-- ChatGPT) a scoped token for the VoiceNow MCP endpoint at /api/mcp. The agent
-- then drives the last mile of WhatsApp setup while it also talks to Meta's
-- WhatsApp Business Tools MCP server.
--
-- Three rules shape this schema:
--
--   * A token is shown once. Only its SHA-256 hash is stored, so a database
--     read cannot recover a working credential.
--   * The WhatsApp access token is never a tool argument. The agent receives a
--     one-time dashboard link instead, and the user pastes the token there.
--     The link row carries only the public Meta ids plus, after the user
--     submits, the Fernet ciphertext of that token (the same
--     META_TOKEN_ENCRYPTION_KEY scheme the BYO binding uses).
--   * Every tool call writes one audit row: tenant, tool, actor token id,
--     outcome. No token material is ever part of a row.
--
-- Idempotent and additive: re-running this file leaves the same schema.
-- ---------------------------------------------------------------------------

-- ---------------------------------------------------------------------------
-- 1. Agent tokens
-- ---------------------------------------------------------------------------

create table if not exists public.agent_tokens (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null references public.tenants(id) on delete cascade,
  name        text not null check (char_length(name) between 1 and 60),
  -- SHA-256 hex of the presented token. The plain value is never stored.
  token_hash  text not null unique check (token_hash ~ '^[0-9a-f]{64}$'),
  -- First characters of the random part, so the owner can tell tokens apart.
  token_hint  text not null check (token_hint ~ '^[A-Za-z0-9_-]{4,16}$'),
  scopes      text[] not null
              check (scopes <@ array['read','channels:write','flows:publish']::text[]),
  created_by  uuid,
  created_at  timestamptz not null default now(),
  expires_at  timestamptz,
  revoked_at  timestamptz,
  last_used_at timestamptz
);

create index if not exists agent_tokens_tenant
  on public.agent_tokens (tenant_id, created_at desc);

comment on table public.agent_tokens is
  'Scoped bearer tokens for the tenant MCP endpoint; only the SHA-256 hash is stored.';
comment on column public.agent_tokens.scopes is
  'Subset of read, channels:write, flows:publish. A tool whose scope is absent is refused.';

alter table public.agent_tokens enable row level security;
revoke all on public.agent_tokens from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on public.agent_tokens from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on public.agent_tokens from authenticated';
  end if;
end $$;
grant select, insert, update, delete on public.agent_tokens to service_role;

-- ---------------------------------------------------------------------------
-- 2. Tool audit
-- ---------------------------------------------------------------------------

create table if not exists public.agent_token_audit (
  id         bigint generated always as identity primary key,
  tenant_id  uuid not null references public.tenants(id) on delete cascade,
  token_id   uuid references public.agent_tokens(id) on delete set null,
  tool       text not null check (tool ~ '^[a-z_]{3,64}$'),
  outcome    text not null check (outcome in ('ok','denied','error')),
  created_at timestamptz not null default now()
);

create index if not exists agent_token_audit_recent
  on public.agent_token_audit (tenant_id, created_at desc);

comment on table public.agent_token_audit is
  'One row per MCP tool call: tenant, tool, actor token id, outcome. Never token material.';

alter table public.agent_token_audit enable row level security;
revoke all on public.agent_token_audit from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on public.agent_token_audit from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on public.agent_token_audit from authenticated';
  end if;
end $$;
grant select, insert on public.agent_token_audit to service_role;

-- ---------------------------------------------------------------------------
-- 3. One-time WhatsApp access-token links
-- ---------------------------------------------------------------------------

create table if not exists public.whatsapp_token_links (
  id               uuid primary key default gen_random_uuid(),
  tenant_id        uuid not null references public.tenants(id) on delete cascade,
  -- SHA-256 hex of the link secret carried in the dashboard URL fragment.
  link_hash        text not null unique check (link_hash ~ '^[0-9a-f]{64}$'),
  -- Public Meta ids the agent asked to bind. Present when the link was created
  -- by voicenow_bind_whatsapp; empty for a plain voicenow_token_link.
  app_id           text,
  waba_id          text,
  phone_number_id  text,
  created_by_token uuid references public.agent_tokens(id) on delete set null,
  -- Fernet ciphertext of the pasted WhatsApp access token, set on submit.
  encrypted_token  text,
  created_at       timestamptz not null default now(),
  expires_at       timestamptz not null,
  used_at          timestamptz
);

create index if not exists whatsapp_token_links_tenant
  on public.whatsapp_token_links (tenant_id, created_at desc);

comment on table public.whatsapp_token_links is
  'Single-use, short-lived dashboard links where the user pastes the WhatsApp access token.';
comment on column public.whatsapp_token_links.encrypted_token is
  'Fernet ciphertext (META_TOKEN_ENCRYPTION_KEY); null until the user submits the link.';

alter table public.whatsapp_token_links enable row level security;
revoke all on public.whatsapp_token_links from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on public.whatsapp_token_links from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on public.whatsapp_token_links from authenticated';
  end if;
end $$;
grant select, insert, update, delete on public.whatsapp_token_links to service_role;

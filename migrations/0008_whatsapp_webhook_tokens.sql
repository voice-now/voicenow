-- ---------------------------------------------------------------------------
-- 0008 — Per-tenant WhatsApp webhook verify token
--
-- Meta asks for a verify token during the webhook GET handshake. Until now the
-- only value was META_WEBHOOK_VERIFY_TOKEN, an operator-only env var that the
-- dashboard could not show, so a self-hoster could not give it to their own AI
-- agent (Meta's WhatsApp Business Tools MCP server). Each tenant now gets its
-- own random, URL-safe token that the owner can read, copy and rotate.
--
-- The env var keeps working as an operator fallback. The token is not a
-- signature secret: every POST /api/meta/webhook still has to pass the
-- X-Hub-Signature-256 check with META_APP_SECRET.
--
-- Idempotent and additive: re-running this file leaves the same schema.
-- ---------------------------------------------------------------------------

create table if not exists public.meta_webhook_tokens (
  tenant_id  uuid primary key references public.tenants(id) on delete cascade,
  token      text not null unique check (token ~ '^[A-Za-z0-9_-]{16,128}$'),
  created_at timestamptz not null default now(),
  rotated_at timestamptz not null default now()
);

comment on table public.meta_webhook_tokens is
  'Dashboard-visible WhatsApp webhook verify tokens, one per tenant.';
comment on column public.meta_webhook_tokens.token is
  'URL-safe verify token copied into Meta; rotated_at marks the latest value.';

alter table public.meta_webhook_tokens enable row level security;

-- The API reaches this table as service_role; no tenant-role access is needed.
revoke all on public.meta_webhook_tokens from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on public.meta_webhook_tokens from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on public.meta_webhook_tokens from authenticated';
  end if;
end $$;

grant select, insert, update, delete on public.meta_webhook_tokens to service_role;

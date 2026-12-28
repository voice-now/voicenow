-- ---------------------------------------------------------------------------
-- 0017 — Manual Messenger (and future Instagram DM) channel binding columns
--
-- `public.channel_bindings` already lists the Meta-social channel names but
-- had no place to store an encrypted Page access token or the per-binding
-- webhook verify token. These additive columns follow the same Fernet scheme
-- as `meta_channels.encrypted_token` (META_TOKEN_ENCRYPTION_KEY via
-- src.meta_channel.encrypt_secret) and are readable only by service_role.
--
-- One social asset per tenant and channel for the MVP; a future Instagram DM
-- binding reuses the same table and columns without another migration.
--
-- Idempotent and additive: re-running this file leaves the same schema.
-- ---------------------------------------------------------------------------

alter table public.channel_bindings
  add column if not exists encrypted_token text,
  add column if not exists verify_token text,
  add column if not exists app_id text,
  add column if not exists verified_at timestamptz;

comment on column public.channel_bindings.encrypted_token is
  'Fernet ciphertext of the Page/Instagram access token; never plaintext.';
comment on column public.channel_bindings.verify_token is
  'Webhook verify token shown to the owner for the manual Meta-social setup.';
comment on column public.channel_bindings.app_id is
  'Optional Meta App ID used by the manual Messenger verification report.';
comment on column public.channel_bindings.verified_at is
  'Last successful live Graph verification; NULL while pending.';

create unique index if not exists channel_bindings_social_tenant_channel
  on public.channel_bindings (tenant_id, channel)
  where channel in ('messenger', 'instagram');

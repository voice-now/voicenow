-- ---------------------------------------------------------------------------
-- 17. Self-hosted BYO Meta app metadata
-- ---------------------------------------------------------------------------
--
-- The open-source deployment can connect its own Meta Business portfolio
-- (App ID + WABA ID + Phone Number ID + System User token) without Meta Tech
-- Provider approval. The encrypted access token still lives in
-- `encrypted_token`; these columns only carry non-secret metadata used by the
-- setup wizard to show what is configured.

alter table public.meta_channels
  add column if not exists app_id text,
  add column if not exists verify_token text,
  add column if not exists onboarding_source text not null default 'tech_provider';

comment on column public.meta_channels.app_id is 'Meta App ID for self-hosted (BYO) onboarding';
comment on column public.meta_channels.verify_token is 'Webhook verify token configured for this binding (non-secret metadata)';
comment on column public.meta_channels.onboarding_source is 'tech_provider (managed) or byo (self-hosted)';

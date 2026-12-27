-- ---------------------------------------------------------------------------
-- 0019 — Managed Cloud Social (Meta Hub) binding metadata
--
-- The Hub's signed ``hub-bind`` envelope for Messenger and Page-linked
-- Instagram DM carries the Page token expiry, granted scopes, token kind and
-- the asset's display metadata. ``public.channel_bindings`` already stores the
-- encrypted token and the linked Page ID (0017/0018); these additive nullable
-- columns keep the remaining non-secret routing metadata alongside the binding
-- without touching any existing row.
--
-- Idempotent and additive: re-running this file leaves the same schema.
-- ---------------------------------------------------------------------------

alter table public.channel_bindings
  add column if not exists token_kind text,
  add column if not exists token_expires_at timestamptz,
  add column if not exists granted_scopes jsonb,
  add column if not exists onboarding_source text,
  add column if not exists asset_name text,
  add column if not exists asset_handle text;

comment on column public.channel_bindings.token_kind is
  'Provider token kind for Meta-social bindings (page for Messenger/Page-linked Instagram).';
comment on column public.channel_bindings.token_expires_at is
  'Advisory token expiry delivered by the Hub; NULL when Meta reports no expiry.';
comment on column public.channel_bindings.granted_scopes is
  'Granted Meta scopes for a Hub-bound social route; never contains credentials.';
comment on column public.channel_bindings.onboarding_source is
  'Onboarding provenance recorded from the Hub envelope (hub or tech_provider).';
comment on column public.channel_bindings.asset_name is
  'Display name of the Hub-bound Page or Instagram Professional account.';
comment on column public.channel_bindings.asset_handle is
  'Instagram handle (without @) for a Hub-bound Page-linked Instagram account.';

-- ---------------------------------------------------------------------------
-- 0014 — Owner-configurable "Other" model destinations
--
-- The two built-in custom templates (`custom_openai`, `custom_anthropic`) point
-- at no server URL: the owner supplies one from the model setup form. The
-- normalized URL and the protocol it was saved with live next to the destination
-- pin in `provider_id` (`custom_openai@<16-hex-pin>`), so a runtime restart can
-- rebuild the exact destination without ever trusting a URL from a request.
--
-- The pin is derived from the normalized URL (see `src.model_binding`), which
-- means re-pointing a custom profile invalidates the saved binding and forces
-- an explicit re-save with a new key; the previous ciphertext can never be sent
-- to a different host.
--
-- Idempotent and additive: re-running this file leaves the same schema. RLS and
-- grants from 0012 are unchanged; these are two new nullable columns, never a
-- plaintext key column.
-- ---------------------------------------------------------------------------

alter table public.tenant_model_config
  add column if not exists custom_base_url text,
  add column if not exists custom_protocol text;

comment on column public.tenant_model_config.custom_base_url is
  'Normalized owner-supplied HTTPS base URL for custom_* destinations. No API key.';
comment on column public.tenant_model_config.custom_protocol is
  'Protocol recorded with the custom destination; the server preset stays authoritative.';

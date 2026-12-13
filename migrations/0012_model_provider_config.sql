-- ---------------------------------------------------------------------------
-- 0011 — Owner-saved AI model destination
--
-- The first-run form (issue #38) lets the business owner choose the destination
-- the agent actually uses, instead of hand-editing `.env`. This table holds one
-- row per install tenant:
--
--   * `provider_id` is a server-defined destination id (`bundled_ollama`,
--     `openai`). It is NOT a URL: the browser cannot make the server call an
--     arbitrary host.
--   * `model` is a bounded OpenAI-compatible model id.
--   * `api_key_ciphertext` is Fernet ciphertext produced by
--     `src.model_credentials` (MODEL_CONFIG_ENCRYPTION_KEY, or a key derived
--     from JWT_SECRET with a distinct HKDF label). The plain key never reaches
--     Postgres, a log, a response or the browser.
--   * `verified_at` is the last successful `/models` catalog read. It is not an
--     inference proof; the docs and the UI say exactly that.
--
-- Precedence is resolved in `src/model_config.py`: explicit operator env →
-- saved row → bundled Compose default. Existing env-only installs need no
-- change and this table stays empty for them.
--
-- Idempotent and additive: re-running this file leaves the same schema.
-- ---------------------------------------------------------------------------

create table if not exists public.tenant_model_config (
  tenant_id           uuid primary key references public.tenants(id) on delete cascade,
  provider_id         text not null
                      check (char_length(provider_id) between 1 and 40),
  model               text not null
                      check (char_length(model) between 1 and 128),
  -- Fernet ciphertext only. NULL for a bundled destination that needs no key.
  api_key_ciphertext  text,
  -- Last successful catalog read (`GET {base}/models`), not an inference test.
  verified_at         timestamptz,
  updated_by          uuid,
  updated_at          timestamptz not null default now()
);

comment on table public.tenant_model_config is
  'Owner-saved OpenAI-compatible destination for one install tenant; ciphertext key only.';
comment on column public.tenant_model_config.api_key_ciphertext is
  'Fernet ciphertext from src.model_credentials. Never a plaintext API key.';
comment on column public.tenant_model_config.verified_at is
  'Last successful GET {base}/models catalog read, not an inference proof.';

alter table public.tenant_model_config enable row level security;

do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on public.tenant_model_config from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on public.tenant_model_config from authenticated';
  end if;
end $$;

grant select, insert, update, delete on public.tenant_model_config to service_role;

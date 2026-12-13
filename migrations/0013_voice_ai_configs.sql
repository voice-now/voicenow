-- ---------------------------------------------------------------------------
-- 0013 — Owner-saved multi-role Voice AI credentials
--
-- Two roles share one tenant-scoped table:
--
--   * `voice_note` — WhatsApp voice notes (inbound STT, chat LLM, outbound TTS).
--   * `voice_call` — WhatsApp Calling. The media bridge is not implemented in
--     this release (`meta_voice.calling_status()` says so), so the row is stored
--     honestly as configuration only; it never pretends calls can be answered.
--
-- Only server-defined preset ids are stored (`bundled_whisper`, `openai_tts`,
-- `gemini_live`, ...), never a browser-supplied URL. Every API key column holds
-- Fernet ciphertext produced by `src.model_credentials`; the plain key never
-- reaches Postgres, a log, a response or the browser.
--
-- `llm_mode = 'use_chat_model'` reuses the install's saved/active chat model;
-- `custom` pins the provider/model in the columns below.
--
-- Idempotent and additive: re-running this file leaves the same schema.
-- ---------------------------------------------------------------------------

create table if not exists public.tenant_voice_ai_configs (
  tenant_id             uuid not null references public.tenants(id) on delete cascade,
  role                  text not null check (role in ('voice_note', 'voice_call')),

  -- Call architecture. `speech_to_speech` uses a realtime model; `cascade`
  -- chains STT -> LLM -> TTS. Voice notes always use the cascade fields.
  architecture          text not null default 'cascade'
                        check (architecture in ('cascade', 'speech_to_speech')),

  whatsapp_call_enabled boolean not null default false,
  voice_call_enabled    boolean not null default false,
  voice_note_enabled    boolean not null default true,

  -- Offline/raw capture is deliberately absent: nothing in this release can
  -- open live call audio, so no column implies it.

  llm_mode              text not null default 'use_chat_model'
                        check (llm_mode in ('use_chat_model', 'custom')),
  llm_provider_id       text,
  llm_model             text,
  llm_key_ciphertext    text,

  stt_provider_id       text,
  stt_model             text,
  stt_key_ciphertext    text,

  tts_provider_id       text,
  tts_model             text,
  tts_voice             text,
  tts_key_ciphertext    text,

  realtime_provider_id  text,
  realtime_model        text,
  realtime_voice        text,
  realtime_key_ciphertext text,

  updated_by            uuid,
  updated_at            timestamptz not null default now(),

  primary key (tenant_id, role)
);

comment on table public.tenant_voice_ai_configs is
  'Owner-saved Voice AI destinations per tenant role; Fernet ciphertext keys only.';
comment on column public.tenant_voice_ai_configs.role is
  'voice_note (WhatsApp voice notes) or voice_call (Calling configuration only).';
comment on column public.tenant_voice_ai_configs.architecture is
  'cascade = STT -> LLM -> TTS; speech_to_speech = one realtime model.';
comment on column public.tenant_voice_ai_configs.llm_mode is
  'use_chat_model reuses the active chat model; custom pins llm_provider_id/model.';
comment on column public.tenant_voice_ai_configs.stt_key_ciphertext is
  'Fernet ciphertext from src.model_credentials. Never a plaintext API key.';
comment on column public.tenant_voice_ai_configs.updated_at is
  'Last save time; call transport readiness is reported dynamically, not stored.';

alter table public.tenant_voice_ai_configs enable row level security;

do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on public.tenant_voice_ai_configs from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on public.tenant_voice_ai_configs from authenticated';
  end if;
end $$;

grant select, insert, update, delete on public.tenant_voice_ai_configs to service_role;

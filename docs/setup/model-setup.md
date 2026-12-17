# In-app AI model setup (first-run onboarding)

The first-run wizard can configure the agent's model without editing `.env`.
Step 3 (`/start/model`) asks one actionable question: **where does the model
run, and which model?** It also carries the speech (voice notes) and MCP
substeps and always opens after `/start/template`, even when the install is
already verified. The step is optional: "Skip to WhatsApp" advances to
`/start/whatsapp` without saving the model or claiming AI is ready. The old
`/start/consent` URL is a retired redirect; WhatsApp consent is requested only
at the point where a channel is connected/published.

This page documents the behaviour an operator can rely on. The code lives in
`src/model_config.py` (single resolver), `src/model_credentials.py` (cipher),
`src/unified_server_model_routes.py` (owner API) and
`web/app/(auth)/start/model/page.tsx` (form).

## Precedence (one resolver, three sources)

`src.model_config.effective_config()` is the only precedence:

| Order | Source | When | Who sees it |
|---|---|---|---|
| 1 | **operator** | An endpoint that is not the bundled Compose target, a partial `LLM_*` env, or `LLM_CONFIG_ORIGIN=operator` | Read-only in the form: the server operator manages it |
| 2 | **saved** | A verified row in `public.tenant_model_config` for the install tenant | Editable by the install owner |
| 3 | **bundled** | The Compose defaults (`http://ollama:11434/v1`, `llama3.2`) | Editable; this is the fallback, not an operator promise |
| 4 | **none** | No endpoint at all | The form and the skip path |

Consequences:

- Existing env-only installs are unchanged: operator config wins and the
  adapter receives the process environment verbatim.
- On the default stack the bundled fallback is used until the owner saves a
  destination. If the local model is down, the form still works (save another
  destination, or skip); nothing forces a `.env` edit.
- The bundled fallback is exactly the Compose target
  (`http://ollama:11434/v1`). Any other host, including a remote Ollama on port
  11434, is operator-managed and is not overridden by the form. A different
  model or key on the bundled container stays "bundled", so the form still
  works there; set `LLM_CONFIG_ORIGIN=operator` to pin it as operator-managed.
  Compose passes the marker through; it is empty by default.

Deterministic for tests and alternate resolvers: `ProviderRegistry(environ=…)`
never reads the saved row. Only the process registry does, through
`effective_llm_env()`.

## Destinations are server-defined

The API accepts a typed `provider_id`, a bounded model id and an optional API
key. For the two `custom_*` templates only, it also accepts an owner-supplied
`base_url`, validated server-side. It never accepts a header, tenant id or owner
id, and a fixed built-in refuses a `base_url`.

| `provider_id` | URL | Key / notes |
|---|---|---|
| `openai` | `https://api.openai.com/v1` | required |
| `anthropic` | `https://api.anthropic.com` | required; native Messages wire (`anthropic_messages`) |
| `gemini` | `https://generativelanguage.googleapis.com/v1beta/openai` | required |
| `opencode_go` | `https://opencode.ai/zen/go/v1` | required |
| `kimi_coding` | `https://api.moonshot.ai/coding/v1` | required |
| `kimi_api` | `https://api.moonshot.ai/v1` | required |
| `minimax` | `https://api.minimax.io/v1` | required |
| `qwen` | `https://dashscope-intl.aliyuncs.com/compatible-mode/v1` | required |
| `deepseek` | `https://api.deepseek.com/v1` | required |
| `bundled_ollama` | `http://ollama:11434/v1` | not needed (the Compose placeholder `ollama` is used) |
| `custom_openai` | owner-supplied `base_url` | required; validated HTTPS URL |
| `custom_anthropic` | owner-supplied `base_url` | required; validated HTTPS URL, path empty or `/v1` |

> These base URLs are the providers' documented endpoints as wired in
> `src/model_config.py`. They were **not** live-verified with real provider
> credentials for the v1.0.0 release (plain unauthenticated requests may return
> 4xx); confirm the URL against your provider before saving a key.

`bundled_ollama` is offered only when the process actually points at the bundled
target. An operator-configured custom endpoint stays on the environment path and
appears as read-only (`source: operator`); it is not selectable from the browser
and cannot be overwritten in-app.

Adding a fixed destination is a server change: add a `ProviderPreset` in
`src/model_config.py` (or `src/model_profiles.py`). Custom destinations store a
destination pin (`<profile-id>@<16-hex>`) over protocol, canonical URL, catalog,
API version and key requirement; reusing an id for another URL cannot reuse the
old key. A browser can never introduce a URL except through the validated
`custom_*` templates.

### Advanced operator profiles (flag-gated)

`MODEL_ADVANCED_PROFILES=1` gates only the operator-supplied `MODEL_PROFILES`
list (default off, so the list is ignored unless enabled). Built-in
destinations, including the first-party Anthropic Messages adapter
(`anthropic_messages`, native `/v1/messages` wire), are always available.

`MODEL_PROFILES` is a JSON list interpreted by the server only:

```json
[
  {"id": "local_vllm", "label": "Local vLLM",
   "protocol": "openai_compat",
   "base_url": "http://vllm:8000/v1",
   "catalog": "openai_models",
   "requires_key": false,
   "allow_private_network": true}
]
```

- `id` is 1–23 lowercase letters/digits/`_`/`-`; reserved ids are refused.
- `protocol` is `openai_compat` or `anthropic_messages`; `catalog` is
  `openai_models`, `anthropic_models` or `none`.
- A public URL must use HTTPS; a private/loopback URL needs
  `allow_private_network: true`; metadata and link-local addresses are refused.
- One malformed, duplicate or reserved entry refuses the whole list (the form
  reports it) rather than silently skipping entries.
- The `custom_*` templates use the same pinning and validation: public HTTPS
  only unless the operator sets `MODEL_ALLOW_PRIVATE_CUSTOM_URLS=1`; userinfo,
  query strings, fragments, metadata/link-local hosts and endpoint suffixes
  (`/chat/completions`, `/messages`, `/models`) are refused.

## What "verified" means

Saving and testing perform a bounded `GET {base}/models` catalog read:

- 200 + the model listed → `verified`
- 200 + the model absent → `model_missing`
- 401/403 → `invalid_key`
- 408/425/429/503 → `loading` (retryable)
- catalog not published (for example `catalog: "none"`) → `catalog_unsupported`
- connection failure, timeout, other status, unparseable body → `unreachable`
- no endpoint → `not_configured`

It is **not** an inference test: no message is sent to the provider, no request
body is sent at all, and the UI says "checks that the endpoint answers and lists
this model. It does not send a test message." That keeps saving free and
avoids sending customer data.

Ollama lists `llama3.2` as `llama3.2:latest`. For a positively identified Ollama
target only (the bundled host, a host name containing `ollama`, or port 11434) a
missing tag is normalised to `:latest`. An explicitly tagged model
(`llama3.2:7b`) and every non-Ollama endpoint keep exact matching.

The probe refuses HTTP redirects, uses a 2.5 s timeout, caps the response at
1 MiB, and sends only `Accept` plus the bearer key. A saved credential can never
be forwarded to another host by a redirect.

## Credential storage

`public.tenant_model_config.api_key_ciphertext` holds Fernet ciphertext
(`migrations/0012_model_provider_config.sql`). The plain key never reaches
Postgres, a log, a response or the browser. RLS is enabled and only
`service_role` is granted; `anon`/`authenticated` are revoked.

Cipher material, in order:

1. `MODEL_CONFIG_ENCRYPTION_KEY` — a 32-byte url-safe Base64 Fernet key.
   Recommended in production for domain separation.
2. `JWT_SECRET` — a key is derived with HKDF-SHA256 and the fixed label
   `aead:model-api-key`. This keeps the default Compose path working without a
   new user-entered secret, and no key is hardcoded in source.

The scheme is independent of `META_TOKEN_ENCRYPTION_KEY`: rotating one does not
break the other. If neither variable is available the route fails closed with
`storage_unavailable`; it never falls back to plaintext.

Operational note: rotating `JWT_SECRET` without a dedicated
`MODEL_CONFIG_ENCRYPTION_KEY` orphans previously saved keys (they can no longer
be decrypted; the form reports a saved key but the runtime reads it as
unconfigured). Set the dedicated key first, or re-save the key after rotating.
The WhatsApp ciphertext is unaffected either way.

Test/save are rate limited per owner in-process (10 tests/min, 5 saves/min; a
restart resets the window). Invalid input never replaces the last-known-good
row: validation and the catalog probe run first, and a failed probe returns a
retryable error without writing. A key is reused only for the same destination,
so switching providers cannot forward the old key to a new host.

## API

All model routes require a verified session and the **owner** of the install
tenant. Staff, anonymous and cross-tenant callers are refused before any read,
write or outbound request. Tenant and user ids come from the bearer token, never
from the body (`extra="forbid"`).

- `GET /api/model/status[?refresh=true]` — effective source, state, provider id,
  configured and resolved model, masked key hint (`…last4`), saved verification
  time, preset list, storage readiness. Owner readiness uses a 10 s cache scoped
  to the exact destination (changing the key changes the fingerprint).
- `POST /api/model/test` — same validation and probe, writes nothing.
- `POST /api/model/save` — validate, probe, then upsert ciphertext only.
- `POST /api/model/catalog` — non-writing catalog read for built-in, voice and
  custom destinations; returns sanitized model ids and a state only.

No response contains the endpoint URL, the key, the ciphertext, the request
body or upstream/exception text. FastAPI's default 422 echoes the submitted
body; `/api/model/*` overrides it with a bounded `invalid_request` code.

The runtime reads the same row on the next provider resolve (`src/model_config`
cache is invalidated on save), so a save is consumed by the live Webchat and
WhatsApp LLM path, not by a parallel store. A process restart re-reads the row;
no in-memory authoring state is involved.

## Public `/api/install/state`

The public first-run strip keeps its historical shape (`configured`, `provider`,
`model`, `reason`). It probes **operator/bundled env only**: an unauthenticated
page load must not become a way to drive an outbound request with credentials
saved through the form. Owner-side readiness is the authenticated route above.

## Voice AI credentials (voice notes and calls)

`migrations/0013_voice_ai_configs.sql` adds
`public.tenant_voice_ai_configs`: one row per `(tenant_id, role)` with
`role in ('voice_note', 'voice_call')`. It stores server-defined preset ids,
bounded model/voice ids and **Fernet ciphertext only** (`stt_*`, `tts_*`,
`llm_*`, `realtime_*` key columns). RLS is enabled and only `service_role` is
granted; `anon`/`authenticated` are revoked. The browser can never submit a URL.

`GET /api/model/voice/status` and `POST /api/model/voice/save` are owner-only
(`resolve_staff_access` + `role == 'owner'`), rate limited and `extra="forbid"`.
Both return the same snapshot: the two roles, masked key hints, the preset
lists (`stt`, `tts`, `realtime`, `llm`) and `storage_ready`. A blank `*_api_key`
reuses the saved ciphertext only while the provider id is unchanged; switching
destination clears the old ciphertext.

Presets (server-defined):

| Kind | Presets |
|---|---|
| STT | `bundled_whisper` (`http://stt:8080/v1`, key optional), `openai_stt` (key required), `gemini_stt` (key required) |
| TTS | `bundled_kokoro` (`http://tts:8880/v1`, key optional), `openai_tts` (key required), `qwen_tts` (DashScope, key required), `minimax_tts` (key required) |
| Realtime | `openai_realtime`, `gemini_live`, `qwen_realtime` (all key required) |
| Voice LLM | `use_chat_model`, `bundled_ollama`, `openai`, `anthropic`, `gemini`, `opencode_go`, `kimi_coding`, `kimi_api`, `minimax`, `qwen`, `deepseek`; operator profiles when `MODEL_ADVANCED_PROFILES=1` |

Honesty about calls: live WhatsApp Calling audio is **not implemented**.
`voice_call` stores configuration only, and the status payload reports
`transport_ready: false`, `media_bridge: "not_implemented"` and
`blocker: "media_bridge_unavailable"`. Those three fields are read from the live
`meta_voice.calling_status()`, so they change the day a real media bridge
exists — the database stores no readiness claim.

For voice notes, `src.voice_model_config.effective_voice_note_env(tenant_id=…)`
returns the STT/TTS environment for that tenant (and an optional custom LLM).
An operator-managed endpoint still wins: only bundled defaults or unset values
are replaced.

## What this does not do

- No auto-download, console access, billing call or inference request.
- No arbitrary browser URL beyond the validated `custom_*` templates, no custom
  headers and no proxy behaviour.
- No change to STT/TTS/realtime providers or the scoped WhatsApp consent policy.
- No WhatsApp connection from this step; both Finish and Skip advance to `/start/whatsapp`, where the separate WhatsApp consent gate runs.

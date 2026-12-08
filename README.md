# Voice Now

Open-source, self-hosted, model-agnostic omnichannel AI & voice agent platform.
Apache-2.0 licensed — no vendor lock-in, no external account required to run it.

Voice Now answers customers across WhatsApp, Messenger, Instagram and TikTok,
handles voice notes end-to-end (speech-to-text → LLM → text-to-speech), and
keeps a human in the loop through a shared inbox. Every AI provider, channel
gateway and booking/ticketing backend is an adapter: swap it with an
environment variable or a small class.

---

## Contents

- [What is in the box](#what-is-in-the-box)
- [Architecture](#architecture)
- [Quickstart (5 minutes)](#quickstart-5-minutes)
- [One-Click Deploy](#one-click-deploy)
- [First-run walkthrough](#first-run-walkthrough)
- [Offline AI with `--profile local`](#offline-ai-with---profile-local)
- [Guided Meta Business Portfolio wizard](#guided-meta-business-portfolio-wizard)
- [Plugins](#plugins)
- [Repository layout](#repository-layout)
- [Development](#development)
- [Security notes](#security-notes)
- [License](#license)

---

## What is in the box

| Capability | What ships |
| --- | --- |
| **Omnichannel inbox** | First-party web chat plus WhatsApp / Messenger / Instagram / TikTok channel bindings, shared Human Inbox, ticket promises and handoff, consent evidence |
| **Voice notes** | STT → agent turn → TTS pipeline for WhatsApp audio messages, with a typed degraded path that routes audio to the inbox instead of guessing |
| **Meta onboarding** | Self-hosted *bring your own* Meta app wizard (App ID, WABA ID, Phone Number ID, System User token). No Meta Tech Provider approval needed |
| **Agent configuration** | Versioned prompts, knowledge base (RAG with pgvector), flows/automations, tools, and usage metering |
| **Providers** | One neutral provider seam for LLM, STT, TTS and realtime voice. Ships OpenAI-compatible LLM, faster-whisper STT, Kokoro TTS and stubs for tests |
| **Plugins** | Manifest-driven HTTP plugins with HMAC-SHA256 signing, SSRF protection and a `capture_only` fail-safe |
| **Self-hosted stack** | Docker Compose for Postgres + pgvector, GoTrue, PostgREST, Kong, the API and the dashboard — plus an optional offline AI profile |

## Architecture

```mermaid
flowchart LR
  Browser["Browser<br/>(dashboard, Meta wizard, inbox)"]

  subgraph Edge["Self-hosted Supabase edge"]
    Kong["Kong gateway<br/>:54321"]
    Auth["GoTrue<br/>/auth/v1"]
    Rest["PostgREST<br/>/rest/v1"]
  end

  Web["Next.js dashboard<br/>:3001"]
  API["FastAPI unified server<br/>:3000"]
  DB[("Postgres 15<br/>+ pgvector")]

  LLM["LLM provider<br/>(OpenAI-compatible)"]
  STT["STT service<br/>(faster-whisper)"]
  TTS["TTS service<br/>(Kokoro)"]
  Plugins["Plugins<br/>(booking, sales, …)"]

  Browser --> Web
  Browser --> Kong
  Web -- "/api, /control proxy" --> API
  Kong --> Auth
  Kong --> Rest
  Auth --> DB
  Rest --> DB
  API -- "psycopg" --> DB
  API -- "JWKS" --> Auth
  API -- "HTTP (OpenAI-compatible)" --> LLM
  API -- "HTTP /v1/audio/transcriptions" --> STT
  API -- "HTTP /v1/audio/speech" --> TTS
  API -- "HMAC-SHA256" --> Plugins
```

Request paths in one line each:

- The dashboard calls the API through same-origin `/api` (Next.js rewrite), or a
  configurable `NEXT_PUBLIC_API_BASE_URL`.
- Login/signup and direct table reads go through Kong → GoTrue / PostgREST.
- GoTrue signs user tokens with the local ES256 demo key; the API verifies them
  against `http://kong:8000/auth/v1/.well-known/jwks.json`.
- The API talks to Postgres directly (psycopg) and calls AI providers over plain
  HTTP; no vendor SDKs are imported by the core.

## Quickstart (5 minutes)

### Requirements

- Docker Engine 24+ with the Compose v2 plugin (`docker compose`, not `docker-compose`)
- ~5 GB free disk for the core stack (the optional `--profile local` AI models need much more)
- Nothing else — no Supabase account, no API keys

### Start the stack

```bash
git clone https://github.com/voice-now/voicenow.git
cd voicenow

cp .env.example .env        # safe local demo values, explained below
docker compose up -d
```

The first run pulls Postgres + Supabase edge images and builds two slim images
(`voicenow-api` < 400 MB, `voicenow-web`). Subsequent starts are seconds.

Watch it come up:

```bash
docker compose ps
curl -fsS http://127.0.0.1:3000/healthz            # API liveness
curl -fsS http://127.0.0.1:3000/api/healthz        # API liveness (monitored path)
curl -fsS http://127.0.0.1:54321/auth/v1/health    # GoTrue
```

Then open:

| URL | What |
| --- | --- |
| <http://127.0.0.1:3001> | Dashboard — create an account on `/signup`, then complete onboarding |
| <http://127.0.0.1:3001/setup> | Setup guide + Guided Meta wizard |
| <http://127.0.0.1:54321> | Supabase-compatible gateway (auth + REST) |
| `127.0.0.1:54322` | Postgres (published for `psql`, bound to loopback) |

Ports are configurable in `.env` (`API_PORT`, `WEB_PORT`, `SUPABASE_PORT`,
`POSTGRES_PORT`); every published port binds to `127.0.0.1` only.

### Optional: knowledge base

The agent answers from the RAG documents you upload in the dashboard. A static
YAML knowledge base (offerings, policies, FAQ, legal, payment) is optional and
rendered into the prompt when present:

```bash
cp data/knowledge.example.yaml data/knowledge.yaml   # or set DEMO_KNOWLEDGE_PATH
```

Without `data/knowledge.yaml` the agent starts with an empty knowledge block —
no error, no placeholder text in the prompt.

### Local demo credentials

`.env.example` ships **public, local-development-only** credentials so the
quickstart works offline:

- `JWT_SECRET` — HS256 secret that signs the demo `anon` / `service_role` API keys
- `GOTRUE_JWT_KEYS` — demo ES256 signing key; GoTrue issues user tokens with it
- `PGRST_JWT_SECRET` — JWK set PostgREST uses to verify both user and demo keys

They are all part of one matching set and are allowlisted in `.gitleaks.toml`
because they are not secrets in any deployment. Rotate all of them together
and regenerate the keys in `docker/kong.yml` before exposing the stack to a
network you do not own. See [Security notes](#security-notes).

### Stop / clean up

```bash
docker compose down          # stop, keep data
docker compose down -v       # stop, delete the Postgres volume
```

## One-Click Deploy

The same two images ship with templates for the platforms below. Every target
reads the same environment variables; pick the one that matches how much of the
stack you want to own.

| Target | Best for | Template | Guide |
| --- | --- | --- | --- |
| **Coolify** | Full self-hosted stack (Supabase + API + dashboard) on your own server, automatic TLS | [`deploy/coolify/docker-compose.yml`](deploy/coolify/docker-compose.yml) | [docs/deploy/coolify.md](docs/deploy/coolify.md) |
| **Railway** | Managed API + dashboard, Supabase Cloud or a Supabase template | [`railway.toml`](railway.toml) + [`deploy/railway/`](deploy/railway) | [docs/deploy/railway.md](docs/deploy/railway.md) |
| **Render** | Fastest public HTTPS deployment with a Blueprint | [`render.yaml`](render.yaml) | [docs/deploy/render.md](docs/deploy/render.md) |

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/voice-now/voicenow)

Publishing from a fork? Replace `voice-now` in the button URL with your GitHub organization.
The API and dashboard images honour a platform-assigned `$PORT`, so Render,
Railway and Coolify can inject their own port without changing the Compose
defaults. See the [deployment overview](docs/deploy/README.md) for a side-by-side
comparison and the [launch pack](docs/launch/README.md) for release materials.

## First-run walkthrough

1. **Create the first account** at <http://127.0.0.1:3001/signup>. Signups
   auto-confirm locally (`GOTRUE_MAILER_AUTOCONFIRM=true`) so no SMTP is needed.
2. **Onboarding** asks for the business profile, language and agent persona. The
   baseline schema creates the tenant, consent evidence and a profile row
   (`auth.users` → `public.profiles` trigger).
3. **Open the Setup guide** at `/setup` (also linked from the dashboard). It
   tracks what is still missing: provider configuration, channel binding, first
   automation.
4. **Connect your Meta business** with the guided wizard (next section).
5. **Send a test message** to the bound WhatsApp number. Voice notes are
   transcribed, answered by the agent, and (when TTS is configured) answered with
   a voice note. Everything is visible in the Human Inbox.

## Web chat (no third-party account)

The first-party web chat channel proves the whole pipeline — inbound message,
usage/consent gate, agent flow and knowledge base, Human Inbox, and staff
handoff — without a Meta account:

1. Copy `data/knowledge.example.yaml` to `data/knowledge.yaml` (optional) and
   configure an OpenAI-compatible model (`LLM_BASE_URL`, `LLM_API_KEY`,
   `LLM_MODEL`). Without a model the visitor gets a neutral message and the
   thread lands in the inbox with `ai_seam_unavailable` as the handoff reason.
2. Start the stack and sign in. Open **`/console`** for the web chat console:
   it sends a visitor message, shows the streamed reply, shows the inbox thread
   with `customer` / `ai` / `human` sender labels, and lets staff take over and
   reply. Replies are delivered to the visitor over a server-sent-events stream.
3. Open **`/webchat-demo.html`** to test the embeddable widget. To embed it on
   another site, add that origin to the allow-list and copy the snippet:

   ```html
   <script src="https://your-app.example.com/webchat.js"
           data-site-key="site-local" defer></script>
   ```

Configuration lives in the environment (see `.env.example`):

- `WEBCHAT_SITE_KEY` — one public site key (default `site-local`).
- `WEBCHAT_ALLOWED_ORIGINS` — comma-separated origins for that site; the
  default is the local dashboard origin.
- `WEBCHAT_TENANT_ID` — tenant for the site; empty means the first active
  tenant, which is the right default for a single-business install.
- `WEBCHAT_SITES` — JSON object when one install serves several sites, each
  with its own origins and tenant.
- `WEBCHAT_MAX_MESSAGE_CHARS`, `WEBCHAT_RATE_LIMIT_PER_MINUTE`,
  `WEBCHAT_RATE_LIMIT_PER_IP_PER_MINUTE` — limits enforced by the public
  endpoint before any database work.

The public endpoints (`POST /api/webchat/message`, `GET /api/webchat/stream`,
`GET /api/webchat/config`) verify the site key and the request origin against
the site allow-list, deduplicate by client message id, and never return a tenant
id or an internal error. Staff actions use the existing Human Inbox routes with
`channel=webchat`.

The SSE broker and the rate limiter are in-process, which matches the Compose
stack's single API worker. A horizontally scaled deployment needs a shared bus
and limiter (for example Redis) in front of these routes.

## Offline AI with `--profile local`

The default stack deliberately ships **no** AI models: providers degrade in a
typed way instead of failing. To run entirely offline, add the optional profile:

```bash
docker compose --profile local up -d
docker compose exec ollama ollama pull llama3.2
```

Then point the API at the local services in `.env`:

```dotenv
LLM_BASE_URL=http://ollama:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=llama3.2

STT_BASE_URL=http://stt:8080/v1
TTS_BASE_URL=http://tts:8880/v1
```

and recreate the API so it picks the values up:

```bash
docker compose up -d api web
```

What the profile starts (all bound to `127.0.0.1`):

| Service | Image | Port | API |
| --- | --- | --- | --- |
| `ollama` | `ollama/ollama:latest` | `11434` | OpenAI-compatible `/v1/chat/completions` |
| `stt` | `fedirz/faster-whisper-server:latest-cpu` | `8080` | `/v1/audio/transcriptions` |
| `tts` | `ghcr.io/remsky/kokoro-fastapi-cpu:latest` | `8880` | `/v1/audio/speech` |

Validate the profile without downloading the model images:

```bash
docker compose --profile local config -q
```

## Guided Meta Business Portfolio wizard

Voice Now can operate with *your own* Meta app, WABA and phone number — no Meta
Tech Provider review. Open **`/setup`** and use the
**“Connect your Meta Business portfolio”** card (also linked from `/connect`).

1. **Prepare** — create a Business-type app in Meta for Developers, add the
   WhatsApp product, create a System User with `whatsapp_business_messaging`
   and `whatsapp_business_management`, and generate a permanent token.
2. **Credentials** — paste the **App ID**, **WABA ID**, **Phone Number ID**,
   **Webhook Verify Token** and **System User Access Token**. The token is
   encrypted at rest with `META_TOKEN_ENCRYPTION_KEY` (Fernet) and never
   returned by the API.
3. **Expose the webhook** — the wizard shows the callback URL
   (`<your public origin>/api/meta/webhook`). It must be reachable over HTTPS;
   use a tunnel or reverse proxy for local development.
4. **Verify** — the wizard calls the Graph API, checks the phone profile and
   confirms that the server knows the webhook secrets (`META_WEBHOOK_VERIFY_TOKEN`
   and `META_APP_SECRET`).

Before using the wizard, set:

```dotenv
META_BYO_ENABLED=1
META_TOKEN_ENCRYPTION_KEY=<fernet key>
META_WEBHOOK_VERIFY_TOKEN=<random string>
META_APP_SECRET=<Meta app secret>
PUBLIC_BASE_URL=https://your-public-origin.example
```

Generate the Fernet key with:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

The wizard is backed by `/api/integrations/meta`, `/api/integrations/meta/byo/save`
and `/api/integrations/meta/byo/verify`; the webhook lives at
`/api/meta/webhook`.

## Plugins

Booking and sales functionality is not baked into the core. Each integration is
an HTTP plugin described by a typed manifest (`PluginManifest`); the same shape
is used in documentation and in the wire contract:

```json
{
  "schema_version": "1",
  "name": "booking",
  "display_name": "Booking",
  "version": "1.0.0",
  "tools": [
    {
      "name": "booking_prepare",
      "description": "Prepare a reservation",
      "side_effect": "write",
      "timeout_s": 3
    }
  ],
  "auth": { "type": "hmac", "secret_env": "PLUGIN_BOOKING_SECRET" }
}
```

Enable it with environment variables — the plugin keeps its own deployment and
its own release cycle:

```dotenv
PLUGINS_ENABLED=booking
PLUGIN_BOOKING_URL=https://booking.example.com
PLUGIN_BOOKING_SECRET=<shared secret>
```

The core signs every call (`X-VoiceNow-Signature`, HMAC-SHA256 over
`timestamp.raw_body`), enforces a 300-second clock skew, blocks private
addresses (SSRF guard) and never lets a failing plugin break a conversation:
errors become `{"ok": false, "fallback": "capture_only", "reason": …}` so the
agent falls back to capturing the request in the Human Inbox.

Read the full wire protocol, signing examples and a reference FastAPI plugin in
[`docs/plugins.md`](docs/plugins.md). Provider adapters (LLM/STT/TTS/realtime)
are documented in [`docs/providers.md`](docs/providers.md); the opt-in
standalone WhatsApp reply path is described in
[`docs/whatsapp-orchestrator.md`](docs/whatsapp-orchestrator.md).

## Repository layout

```
src/                 FastAPI API, agents, inbox, automations, providers, plugins
src/providers/       LLM / STT / TTS / realtime contracts + adapters
src/plugins/         manifest, HMAC signing, HTTP client, registry
web/                 Next.js 16 dashboard (App Router, shadcn/ui)
migrations/          Single idempotent baseline (0001_init.sql)
docker/              Kong declarative config
Dockerfile           API image (python:3.13-slim, uv, non-root)
web/Dockerfile       Dashboard image (node:22-alpine, standalone)
docker-compose.yml   Core self-hosted stack
compose.local.yml    Optional offline AI profile
render.yaml          Render Blueprint (API + dashboard)
railway.toml         Railway config-as-code for the API service
deploy/              Coolify Compose stack and Railway per-service configs
docs/deploy/         Deployment guides (Coolify, Railway, Render)
docs/launch/         v1.0 launch checklist, demo script and release copy
tests/               pytest suite (providers, plugins, inbox, Meta, RAG, …)
docs/                Provider, plugin and deployment guides
```

## Development

Run the API and dashboard directly on the host:

```bash
uv sync --extra dev
uv run uvicorn src.unified_server:app --reload --port 3000

cd web
npm ci
npm run dev
```

Quality gates (the same ones CI runs):

```bash
uv run ruff check src/ tests/
uv run pytest -q

cd web
npm run typecheck
npm run lint
npm run build

docker compose --profile local config -q
```

End-to-end check of a running stack (signup → tenant → consent → agent
template → publish → prompt → dashboard routes), against a local Compose stack:

```bash
docker compose up -d
python3 scripts/smoke-compose.py
```

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the full workflow, branch/commit
conventions and the provider/plugin guidelines.

## Security notes

- `.env.example` contains **demo** credentials only. They are intentionally
  public, allowlisted in `.gitleaks.toml`, and must be rotated together before
  any non-local deployment.
- All Compose ports bind to `127.0.0.1`. Put a TLS reverse proxy in front of the
  dashboard and webhook before exposing them.
- Auth fails closed: the API verifies Supabase JWTs against the gateway JWKS.
  `ALLOW_OPEN_API=1` disables that check and is meant only for standalone local
  tests. Never enable it in production.
- Plugin and automation webhooks are HMAC-signed and SSRF-guarded (HTTPS only,
  public DNS resolution, private/loopback/link-local addresses rejected,
  redirects disabled).
- Meta access tokens are encrypted at rest with Fernet
  (`META_TOKEN_ENCRYPTION_KEY`); rotating the key makes stored tokens
  unreadable.
- Run `./scripts/check-internal-identifiers.sh` and gitleaks before publishing a
  fork — CI runs both.

## License

Apache License 2.0. See [`LICENSE`](LICENSE).

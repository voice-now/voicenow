# Voice Now

Self-hosted AI receptionist for WhatsApp: chats, voice notes and a shared human
inbox, running on your own infrastructure.

- **Apache-2.0** — no vendor lock-in, no paid tier or billing UI in the shipped
  app, no account to create before you can run it.
- **Bring your own Meta app** — you connect your own WhatsApp Business number
  with your own Meta app, WABA and System User token (guided wizard in the app).
- **Bring your own model keys** — LLM, speech-to-text, text-to-speech and realtime
  voice are adapters behind one neutral provider seam; point them at any
  OpenAI-compatible service, or run the optional offline profile.

This repository ships **the app only**. The public site — feature pages, the
managed cloud, the privacy policy and the terms — lives on
[voicenow.id](https://voicenow.id) and is not served from here. That is why `/`
redirects straight to `/login`: there is no marketing page in this codebase, and
legal links in the UI point at the project site.

- Project site / managed cloud: <https://voicenow.id>
- Privacy policy: <https://voicenow.id/privacy>
- Terms: <https://voicenow.id/terms>

> **Release status:** this repository is public. Tag `v1.0.0` and GitHub
> Release `v1.0.0` were published on 2026-12-16 at commit `2f119ca`. Tag
> `v1.0.1` (`3e26527`) and its GitHub Release are also published; `v1.0.1`
> shipped the copy, documentation and commercial-cleanup corrections over
> `v1.0.0`. Tag `v1.0.2` (`0b85975`) and its GitHub Release were published on
> 2026-12-22: it removes the WhatsApp/AI Inbox consent feature and its records
> (`migrations/0016_drop_consents.sql` irreversibly drops the legacy consent
> tables, so back up first), fixes the intermittent first-owner signup claim
> race, and ships the three live-E2E webhook fixes plus the `/console` 390px
> overflow fix. The next release candidate, `v1.0.3`, is in this tree and ready
> for release review: it accepts Meta access tokens that start with `EA`
> followed by an uppercase letter (such as `EAA` or `EAG`) and redacts all
> `EA[A-Z]` tokens from provider errors and logs. `v1.0.3` has not been tagged
> or published yet; the owner supplies the release date and hosted demo/video
> links after release review.

> **Channels and calls today:** WhatsApp, manually configured Messenger
> (Meta Page, text replies inside the 24-hour window), and manually configured
> Instagram DM (Instagram Professional account linked to a Meta Page, text
> replies inside the 24-hour window) are active third-party channels alongside
> the built-in web chat. Instagram Login without a Page, TikTok, and live voice
> calls are not implemented yet; they are on the roadmap.

---

## Quickstart

Requirements: Docker with the Compose v2 plugin (Docker Engine 24+ is a
reasonable baseline; not verified across versions). The core stack is
estimated at roughly 5 GB of free disk — measure your own disk use; the
`--profile local` model images need substantially more. Nothing else — no cloud
account, no API keys.

```bash
git clone https://github.com/voice-now/voicenow.git
cd voicenow
cp .env.example .env
docker compose --profile local up -d
```

`--profile local` also starts the optional offline AI services (Ollama, a
faster-whisper STT server and a Kokoro TTS server), so the stack can answer
without any external API key and without editing `.env`: the API's provider
defaults already point at those containers (`http://ollama:11434/v1`,
`http://stt:8080/v1`, `http://tts:8880/v1`). The `ollama-pull` service fetches
the default model (`llama3.2`) on the first start, so there is no manual
`ollama pull` step; follow it with `docker compose logs -f ollama-pull` if you
want the very first message answered. Until the model is ready the turn fails
with a typed, retryable error instead of a dead conversation.

On a CPU-only machine the first Ollama turn can take a few minutes (model load
plus evaluating the full tenant prompt). The API allows a 180-second local text
turn budget (240 s for voice notes) and a 240-second model read timeout; override
them with `AGENT_TEXT_BUDGET_S`, `AGENT_VOICE_BUDGET_S` and `LLM_READ_TIMEOUT_S`.
If a turn still exceeds the budget, the conversation moves to the Human Inbox
with a retryable handoff: click **Return to AI**, then send the message again.

Drop the flag for the leaner stack and supply your own provider keys instead:

```bash
docker compose up -d
```

Then open:

| URL | What |
| --- | --- |
| <http://localhost:3001> | Dashboard — `/` → `/login`; create the first account on `/signup` |
| <http://localhost:3001/setup> | Setup guide + the guided Meta wizard |
| <http://localhost:3001/help> | In-app help |
| <http://localhost:54321> | Supabase-compatible gateway (auth + REST) |
| `localhost:54322` | Postgres, published for `psql` (loopback only) |

Every published port binds to `127.0.0.1` and is configurable in `.env`
(`API_PORT`, `WEB_PORT`, `SUPABASE_PORT`, `POSTGRES_PORT`). The offline profile
also exposes `OLLAMA_PORT`, `STT_PORT` and `TTS_PORT` on loopback for debugging;
each default is a small range (`11434-11443`, `8090-8099`, `8880-8889`) so a
port that is already busy — `8080` is a common one — falls through to the next
free port instead of aborting the whole `up`. The API always uses the container
port, so the host mapping never changes how the stack talks to its services.

### Changing ports after the first build

The dashboard hands the browser its endpoints on every request, so changing
`API_PORT`, `WEB_PORT` or `SUPABASE_PORT` in `.env` needs
`docker compose up -d` — a recreate, not an image rebuild. The browser talks
only to the dashboard origin: the Next.js server proxies `/api` and `/control`
to the API and `/auth/v1` + `/rest/v1` to Supabase. That also removes the
mixed-content failure where an HTTPS dashboard tried to call an HTTP Supabase.

Three values are **public** (visible to every visitor, like any `NEXT_PUBLIC_*`
value) and may be overridden at runtime:

| Variable | Purpose |
| --- | --- |
| `PUBLIC_SUPABASE_URL` | Empty (default) = same-origin proxy; set it only when the browser must reach Supabase directly |
| `PUBLIC_SUPABASE_ANON_KEY` | The Supabase anon key; defaults to `NEXT_PUBLIC_SUPABASE_ANON_KEY` |
| `PUBLIC_API_BASE_URL` | Empty (default) = same-origin `/api` proxy; set it only for a separate API origin |

The service-role key, `JWT_SECRET`, `META_APP_SECRET`,
`META_TOKEN_ENCRYPTION_KEY` and provider API keys stay private — never expose
them through a `PUBLIC_*` variable. If you change `WEB_PORT`, also update
`SITE_URL` to the matching origin so Supabase email links point at the right
port; then run `docker compose up -d`.

Stop the stack with `docker compose down`, or `docker compose down -v` to drop the
Postgres volume as well.

A second `docker compose up -d` on the same volume is a no-op: migrations are
recorded in `public.schema_migrations` and the SQL under `migrations/` is not
replayed.

## Upgrading from v1.0.x (irreversible consent removal)

Existing `v1.0.0` (`2f119ca`) and `v1.0.1` (`3e26527`) installs may contain the legacy WhatsApp/AI Inbox consent
tables `public.consents`, `public.ai_inbox_consent_evidence` and
`public.ai_inbox_consent_revocations`. Migration `0016_drop_consents.sql`
permanently deletes those tables and every row in them on the next `db-init`
run (or manual `psql` run); no archive or copy is retained by default. If you
need those rows for your own records, back up or export them before upgrading:

```sh
# Full database backup (Docker Compose `db` service)
docker compose exec -T db pg_dump -U postgres -d postgres -Fc > voicenow-pre-0016.dump

# Or export only the legacy consent tables as SQL
docker compose exec -T db pg_dump -U postgres -d postgres \
  -t public.consents -t public.ai_inbox_consent_evidence \
  -t public.ai_inbox_consent_revocations > voicenow-consent-rows.sql
```

For a manual `psql` install, run the equivalent `pg_dump "$DATABASE_URL"`
command first. `docker/db-init.sh` prints a clear preflight warning before
applying `0016` when those tables are still present. Broadcast draft
contact-permission fields and the optional demo transcript capture tables are
separate features and are not dropped; see
[`docs/setup/privacy-and-data.md`](docs/setup/privacy-and-data.md).

## What is in the box

| Capability | What ships |
| --- | --- |
| **Shared inbox** | First-party web chat plus WhatsApp channel binding, shared Human Inbox, ticket promises and handoff |
| **Voice notes** | STT → agent turn → TTS pipeline for WhatsApp audio: unconfigured STT routes audio to the Human Inbox (`unsupported_media`), failed STT hands off with a typed `ai_stt_failed` reason, and missing/failed TTS falls back to a text reply. Transcripts are used for the turn and are not stored in the inbox |
| **Meta onboarding** | Self-hosted *bring your own* Meta app wizard (App ID, WABA ID, Phone Number ID, System User token). No Meta Tech Provider approval needed |
| **Agent configuration** | Versioned prompts, knowledge base (RAG with pgvector), flows/automations, tools, and usage metering |
| **Providers** | One neutral provider seam for LLM, STT, TTS and realtime voice: OpenAI-compatible LLM, faster-whisper STT, Kokoro TTS, Qwen realtime/TTS adapters and test stubs. Realtime adapters ship; live voice calls are not implemented |
| **Plugins** | Manifest-driven HTTP plugin contract with HMAC-SHA256 signing, SSRF protection and a `capture_only` fail-safe. The failing call returns the fallback; the integration decides whether to capture it for a human. Wiring into an agent loop is an integration step |
| **Stack** | Docker Compose for Postgres + pgvector, GoTrue, PostgREST, Kong, the API and the dashboard, plus an optional offline AI profile |
| **Deploy** | Templates for Coolify, Railway and Render that read the same environment variables |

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
  Plugins["Plugins<br/>(booking, ticketing, …)"]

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
  HTTP; the LLM/STT/TTS turn path imports no model-vendor SDKs. Optional RAG
  ingestion lazily imports the `openai` SDK from the optional `rag` extra, and
  flow checkpoints import `langchain_core`/`langgraph`.

## Bring your own model keys

Providers are chosen with environment variables; nothing is baked into the
image. The default stack ships **no** model credentials on purpose — its
provider defaults are the offline services from `compose.local.yml`, which need
no key. When one of those services is not running (the lean `docker compose up`
without a key) the turn degrades in a typed way instead of failing a
conversation. Set `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` (and
`STT_BASE_URL` / `TTS_BASE_URL`) to point at a hosted OpenAI-compatible
provider.

## Web chat (no third-party account)

The first-party web chat channel proves the whole pipeline — inbound message,
usage gate, agent flow and knowledge base, Human Inbox, and staff handoff —
without a Meta account:

1. Copy `data/knowledge.example.yaml` to `data/knowledge.yaml` (optional; see
   “Optional: knowledge base” below) and, unless you use `--profile local`,
   configure an OpenAI-compatible model (`LLM_BASE_URL`, `LLM_API_KEY`,
   `LLM_MODEL`). Without a model the visitor gets a neutral message and the
   thread lands in the Human Inbox with a typed `ai_*` handoff reason (`ai_provider_error` for a provider failure, `ai_orchestrator_timeout` for a slow local model).
2. Start the stack and sign in. Open **`/console`** for the web chat console:
   it sends a visitor message, shows the streamed reply, shows the inbox thread
   with `customer` / `ai` / `human` sender labels, and lets staff take over and
   reply. Replies are delivered to the visitor over a server-sent-events stream.
   The self-hosted open-source core has no WhatsApp or AI Inbox consent gate or
   record, so the AI answers as soon as the install and a bound channel are
   ready. If the assistant is still starting up, the console explains that the
   thread moved to your team and keeps the draft so you can click **Return to
   AI** and send the message again.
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


```dotenv
# Any OpenAI-compatible chat endpoint
LLM_BASE_URL=https://your-provider.example/v1
LLM_API_KEY=<your key>
LLM_MODEL=<model name>

# Optional speech services (the offline profile fills these in for you)
STT_BASE_URL=http://stt:8080/v1
TTS_BASE_URL=http://tts:8880/v1
```

The full contract — every variable, the adapter classes and how to add a
provider — is in [`docs/providers.md`](docs/providers.md).

## Bring your own Meta app

Open **`/setup`** and use the **“Meta Business portfolio”** card (the setup
sidebar on `/connect` also links to it; the same wizard is in
**Settings → Channels**). You supply the App ID, WABA ID, Phone Number ID,
webhook verify token and a System User token; the token is encrypted at rest with
`META_TOKEN_ENCRYPTION_KEY` (Fernet) and never returned by the API. The wizard
shows the webhook URL (`<your public origin>/api/meta/webhook`) and, after you
save, runs **Verify connection**: the backend subscribes your app to the WABA,
reads the number back from Meta, and shows the callback URL plus this business's
verify token to paste into Meta. Each failing step names Meta's error and the
next step. See
[`docs/setup/whatsapp-manual.md`](docs/setup/whatsapp-manual.md) for the in-app
route, the three alternatives (MCP agent, in-app, fully manual) and the error
mapping. The fully manual route is
[`docs/setup/meta-app-checklist.md`](docs/setup/meta-app-checklist.md): exact
pages, what each step must show, and the error → cause → fix table — including
the `subscribed_apps` subscription without which no webhook ever reaches the
app. An agent driving the same setup itself should read
[`docs/setup/agent-setup.md`](docs/setup/agent-setup.md), which lists the
ordered calls, the response gates and the stop conditions.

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

### Set up the webhook with your own AI agent

Meta ships a beta WhatsApp Business Tools MCP server
(`https://mcp.facebook.com/whatsapp_business_tools`) that Claude Code/Desktop,
ChatGPT and the Codex CLI/app can connect to. Your agent can then configure the
Meta webhook for you instead of you filling Meta's forms by hand.

The setup page **`/setup`** shows a **Set up with your AI agent (Meta MCP)**
panel with the callback URL and a per-business, rotatable verify token to copy.
The manual wizard above is unchanged, and the operator env token keeps working
as a fallback. Prerequisites, the three copy-paste prompts, the System User
token deep link and troubleshooting are in
[`docs/setup/whatsapp-mcp.md`](docs/setup/whatsapp-mcp.md).

### Finish the setup from that same agent (VoiceNow MCP)

VoiceNow also exposes its own MCP server at `/api/mcp`, so the agent that talks
to Meta can bind the WABA and phone number and publish the flow without you
copying ids between windows. Create a scoped **agent token** in
**Settings → Agents & API**, connect the endpoint as a remote (Streamable HTTP)
MCP server, and give the agent the token as a Bearer credential.

The WhatsApp access token is never a tool argument: binding accepts ids only,
and when no token is stored the tool returns a single-use dashboard link where
**you** paste the token. Endpoint setup for Claude Code/Desktop and Codex, the
tool/scope table and one worked prompt are in
[`docs/setup/agent-mcp.md`](docs/setup/agent-mcp.md).

The opt-in standalone WhatsApp reply path is described in
[`docs/whatsapp-orchestrator.md`](docs/whatsapp-orchestrator.md).

## Plugins

The core ships a plugin contract for integrations such as booking, ticketing
or CRM. Each integration is an HTTP service described by a typed manifest; the
core signs every call (`X-VoiceNow-Signature`, HMAC-SHA256), enforces a
300-second clock skew, blocks private addresses (SSRF guard) and never lets a
failing plugin break a conversation. Wiring a plugin's tools into an agent loop
is a deliberate integration step: register the manifest and route tool calls
through `PluginRegistry.call()`. No third-party plugin is registered by
default.

```dotenv
PLUGINS_ENABLED=booking
PLUGIN_BOOKING_URL=https://booking.example.com
PLUGIN_BOOKING_SECRET=<shared secret>
```

The wire protocol, signing examples and a reference FastAPI plugin are in
[`docs/plugins.md`](docs/plugins.md).

## One-Click Deploy

The same two images ship with templates for the platforms below. Every target
reads the same environment variables; pick the one that matches how much of the
stack you want to own.

| Target | Best for | Template | Guide |
| --- | --- | --- | --- |
| **Coolify** | Full self-hosted stack (Supabase + API + dashboard) on your own server, automatic TLS | [`deploy/coolify/docker-compose.yml`](deploy/coolify/docker-compose.yml) | [docs/deploy/coolify.md](docs/deploy/coolify.md) |
| **Railway** | Managed API + dashboard, Supabase Cloud or a Supabase template | [`railway.toml`](railway.toml) + [`deploy/railway/`](deploy/railway) | [docs/deploy/railway.md](docs/deploy/railway.md) |
| **Render** | Fastest public HTTPS deployment with a Blueprint | [`render.yaml`](render.yaml) | [docs/deploy/render.md](docs/deploy/render.md) |

Publishing from a fork? Replace `voice-now` in the template URLs with your GitHub
organization. The API and dashboard images honour a platform-assigned `$PORT`, so
Render, Railway and Coolify can inject their own port without changing the
Compose defaults. The side-by-side comparison is in
[`docs/deploy/README.md`](docs/deploy/README.md); release materials (demo script,
release copy, launch checklist) are in the launch pack at
[`docs/launch/README.md`](docs/launch/README.md).

## Where the docs live

| Document | What it covers |
| --- | --- |
| [`docs/providers.md`](docs/providers.md) | LLM / STT / TTS / realtime contract and adapter guide |
| [`docs/plugins.md`](docs/plugins.md) | Plugin manifest, HMAC signing, SSRF rules, reference plugin |
| [`docs/setup/meta-app-checklist.md`](docs/setup/meta-app-checklist.md) | Manual Meta app → WABA → webhook path, with pass criteria and the error table |
| [`docs/setup/agent-setup.md`](docs/setup/agent-setup.md) | The same setup as ordered Graph calls and response gates for an AI agent |
| [`docs/setup/whatsapp-manual.md`](docs/setup/whatsapp-manual.md) | In-app **Verify connection** route and Meta's error mapping |
| [`docs/setup/whatsapp-mcp.md`](docs/setup/whatsapp-mcp.md) | Configure Meta's webhook through Meta's beta WhatsApp MCP server |
| [`docs/setup/agent-mcp.md`](docs/setup/agent-mcp.md) | Voice Now's own MCP server: scoped agent tokens, bind, publish |
| [`docs/setup/privacy-and-data.md`](docs/setup/privacy-and-data.md) | What a self-hosted install stores, what leaves the server, and how deletion works |
| [`llms.txt`](llms.txt) | Machine-oriented index for AI agents: what this is, install, doc map |
| [`docs/whatsapp-orchestrator.md`](docs/whatsapp-orchestrator.md) | Standalone WhatsApp reply path |
| [`docs/deploy/`](docs/deploy/README.md) | Side-by-side deployment overview |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Branch/commit conventions, provider and plugin rules |
| [`SECURITY.md`](SECURITY.md) | How to report a vulnerability (not a public issue) |
| [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) | Contributor Covenant |
| [`CHANGELOG.md`](CHANGELOG.md) | What changed, release by release |
| [`docs/launch/README.md`](docs/launch/README.md) | v1.0 launch checklist and demo script |

## Repository layout

```
src/                 FastAPI API, agents, inbox, automations, providers, plugins
src/providers/       LLM / STT / TTS / realtime contracts + adapters
src/plugins/         manifest, HMAC signing, HTTP client, registry
web/                 Next.js 16 dashboard (App Router, shadcn/ui) — the whole UI
migrations/          Migration files (0001 baseline → 0016: 15 files, including 0012_model_provider_config.sql, 0013_voice_ai_configs.sql, 0014_custom_model_destination.sql, 0015_sales_lite_lead_tags.sql and 0016_drop_consents.sql), applied once by docker/db-init.sh
docker/              Kong config, the migration ledger runner and the API entrypoint
Dockerfile           API image (python:3.13-slim, uv, non-root)
web/Dockerfile       Dashboard image (node:22-alpine, standalone)
docker-compose.yml   Core self-hosted stack
compose.local.yml    Optional offline AI profile
render.yaml          Render Blueprint (API + dashboard)
railway.toml         Railway config-as-code for the API service
deploy/              Coolify Compose stack and Railway per-service configs
docs/                Provider, plugin and deployment guides
docs/setup/          Meta app checklist, in-app verify, the two MCP setup paths, privacy and data
docs/deploy/         Deployment guides (Coolify, Railway, Render)
docs/launch/         v1.0 launch checklist, demo script and release copy
llms.txt             Machine-oriented doc index for AI agents
tests/               pytest suite (providers, plugins, inbox, Meta, RAG, …)
```

## First-run walkthrough

1. **Create the first account** at `/signup`. Signups auto-confirm locally
   (`GOTRUE_MAILER_AUTOCONFIRM=true`) so no SMTP is needed.
2. **Onboarding** walks through the first-run wizard: `/start` collects the
   business name and vertical, `/start/template` picks an agent template and the
   admin phone number, `/start/model` configures the LLM, speech and MCP
   settings, and `/start/whatsapp` connects the WhatsApp channel. The
   onboarding flow writes the tenant and a profile row (`auth.users` →
   `public.profiles` trigger). The self-hosted open-source core has no WhatsApp
   or AI Inbox consent gate or record; the operator is responsible for any
   lawful notices and consent required in their jurisdiction (see
   [`docs/setup/privacy-and-data.md`](docs/setup/privacy-and-data.md)).
3. **Open the setup guide** at `/setup` (also linked from the dashboard). It
   tracks the draft checklist: job and voice, knowledge, agent flow, test,
   publish, and connect WhatsApp.
4. **Connect your Meta business** with the guided wizard in `/setup` (or
   **Settings → Channels**). `/connect` is the WhatsApp onboarding wizard
   (seven steps) and shows the verified card once the connection is verified.
5. **Publish and test** the agent, then send a test message to the bound
   WhatsApp number. Voice notes are transcribed, answered by the agent, and
   (when TTS is configured) answered with a voice note. Everything is visible in
   the inbox as the inbound message and agent reply; the voice-note transcript
   itself is not stored.

## Optional: knowledge base

The agent answers from the RAG documents you upload in the dashboard. A static
YAML knowledge base is optional and rendered into the prompt when present:

```bash
cp data/knowledge.example.yaml data/knowledge.yaml   # before `docker compose up`
```

Compose mounts the clone's `data/` directory read-only at `/app/data-seed`, and
the API entrypoint seeds the writable `/app/data` copy on first boot, so the
file reaches the running agent without a rebuild. The seed never overwrites a
knowledge base you edited in the dashboard afterwards; to push a new host copy
into a running container use
`docker compose cp data/knowledge.yaml api:/app/data/knowledge.yaml` and
restart the API. You can also point at any file with `DEMO_KNOWLEDGE_PATH`.

Without `data/knowledge.yaml` the agent starts with an empty knowledge block — no
error, no placeholder text in the prompt — and logs one line saying the file was
not found. An explicit path (`DEMO_KNOWLEDGE_PATH`) that does not exist is an
operator error and fails the prompt build instead of silently degrading.

## Development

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
./scripts/check-internal-identifiers.sh

cd web
npm run typecheck
npm run lint
npm run build

docker compose --profile local config -q
```

End-to-end check of a running stack (signup → tenant → agent template →
publish → prompt → dashboard routes):

```bash
docker compose up -d
python3 scripts/smoke-compose.py
```

## Security

Please do **not** open a public issue for a vulnerability. The process, scope and
response expectations are in [`SECURITY.md`](SECURITY.md).

Operational notes for anyone exposing the stack:

- `.env.example` contains **demo** credentials only. They are intentionally
  public, allowlisted in `.gitleaks.toml`, and must be rotated together before
  any non-local deployment.
- All Compose ports bind to `127.0.0.1`. Put a TLS reverse proxy in front of the
  dashboard and the webhook before exposing them.
- Auth fails closed: the API verifies Supabase JWTs against the gateway JWKS.
  `ALLOW_OPEN_API=1` disables that check and is meant only for local tests.
- Meta access tokens are encrypted at rest with Fernet
  (`META_TOKEN_ENCRYPTION_KEY`); rotating the key makes stored tokens unreadable.
- Run `./scripts/check-internal-identifiers.sh` and gitleaks before publishing a
  fork — CI runs both.

## Contributing

Read [`CONTRIBUTING.md`](CONTRIBUTING.md) (workflow, branch/commit conventions,
provider and plugin guidelines) and
[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md). Changes are recorded in
[`CHANGELOG.md`](CHANGELOG.md).

## License

Apache License 2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).

# Release posts — Voice Now v1.0.2 (release candidate)

Ready-to-edit drafts and release notes. Known repository links are filled in;
the owner supplies the hosted demo/video links and release date before posting:

> **Public state:** `voice-now/voicenow` is public. Tag `v1.0.0` and GitHub
> Release `v1.0.0` were published on 2026-12-16 at commit `2f119ca`. Tag
> `v1.0.1` (`3e26527`) and its GitHub Release are also published; `v1.0.1`
> shipped the copy, documentation and commercial-cleanup corrections over
> `v1.0.0`. The `v1.0.2` candidate in this tree is **not** tagged or published
> yet: it removes the WhatsApp/AI Inbox consent feature and records, documents
> the irreversible `0016_drop_consents.sql` upgrade path, and fixes the
> first-owner signup claim race. Nothing has been pushed, tagged or published
> by the preparer. **Draft A** below is an optional accurate replacement body
> for the existing `v1.0.0` release (tag stays at `2f119ca`); **Draft B** is the
> planned `v1.0.2` release body for after owner merge, QA approval and Meta
> E2E. See the owner decisions in
> [README.md](README.md#0-owner-decisions-and-remaining-owner-actions).

| Field | Value |
| --- | --- |
| Repository | `https://github.com/voice-now/voicenow` |
| Docs | `https://github.com/voice-now/voicenow/tree/main/docs` |
| Changelog | `https://github.com/voice-now/voicenow/blob/main/CHANGELOG.md` |
| `<video-url>` | Demo video URL (owner supplies) |
| `<demo-url>` | Hosted demo, if any (owner supplies; optional) |
| `<release-date>` | Date for the planned `v1.0.2` release after approval and Meta E2E (owner supplies) |

**Voice rules:** write like a maintainer, not a marketer. State what works,
name the limitations, and never invent benchmarks, customer counts, statistics
or comparisons you cannot support. Do not claim features that are not wired in
this release (transcript persistence, turn traces, live third-party plugins,
enabled non-WhatsApp channels, live calls, or a hosted Railway template).

---

## 1A. GitHub Release — Draft A: optional accurate replacement for existing v1.0.0

Use this body only if the owner chooses to replace the body of the
already-published release `v1.0.0`; keep tag `v1.0.0` at commit `2f119ca` and do
not move it. `v1.0.1` (`3e26527`) is already published with the copy and
documentation corrections; the `v1.0.2` candidate in the tree is not tagged or
published yet and is described in Draft B.

**Title:** Voice Now v1.0.0 — self-hosted AI agents for WhatsApp

**Body:**

````markdown
Voice Now v1.0.0 is the first public release: an Apache-2.0, self-hosted,
model-agnostic AI agent platform. It answers customers on WhatsApp and the
built-in web chat, handles WhatsApp voice notes end-to-end (speech-to-text →
agent turn → text-to-speech), and keeps a human in the loop through a shared
Human Inbox.

This is the `v1.0.0` tag snapshot at commit `2f119ca`. Documentation, copy and
commercial-cleanup fixes after this tag shipped in `v1.0.1` at commit
`3e26527`. The pending `v1.0.2` candidate removes the legacy WhatsApp/AI Inbox
consent feature and records (with an irreversible `0016_drop_consents.sql`
upgrade) and fixes the first-owner signup race; it is tracked in `CHANGELOG.md`
and is not part of tag `v1.0.0`.

## Highlights

- **Zero-key quickstart.** `cp .env.example .env && docker compose --profile
  local up -d` brings up Postgres + pgvector, Supabase-compatible auth and REST
  (GoTrue, PostgREST, Kong), the FastAPI API, the Next.js dashboard, and local
  Ollama, faster-whisper and Kokoro containers. No cloud account and no API
  keys. Prefer your own provider? Drop the profile: `docker compose up -d` and
  set `LLM_*` / `STT_*` / `TTS_*` in `.env`.
- **Voice notes, with an honest fallback.** Inbound WhatsApp voice notes run
  STT → agent turn → TTS and return as a voice note when TTS is configured,
  with a text fallback if TTS is unavailable or audio send fails. When STT is
  unconfigured, the audio is routed to the Human Inbox (`unsupported_media`);
  a failed STT call also hands off (`ai_stt_failed`) instead of being guessed
  at. Transcripts are used for the turn and are not persisted or displayed in
  the inbox in this release.
- **Bring your own Meta app.** A three-tab wizard at `/setup` (Prepare,
  Credentials, Verify) collects the App ID, WABA ID, Phone Number ID, webhook
  verify token and System User token. Tokens are encrypted at rest with
  Fernet and never returned by the API. **Verify connection** subscribes the
  app to the WABA and reads the phone number and webhook status back through
  the Graph API. No Meta Tech Provider approval required.
- **Shared Human Inbox.** WhatsApp and built-in web chat conversations,
  handoff reasons, one-click **Take over** / **Return to AI**, and linked
  requests. This `v1.0.0` snapshot still includes the legacy WhatsApp/AI Inbox
  consent gate and consent record; the `v1.0.2` candidate removes that feature
  and its records.
- **Offline AI profile.** `docker compose --profile local up -d` adds Ollama,
  faster-whisper and Kokoro (`llama3.2` is pulled on first start).
- **Plugin contract.** The core ships a typed `PluginManifest`, an HTTP client
  with HMAC-SHA256 signing over `timestamp.raw_body` (±300 s clock skew), an
  SSRF guard and a `capture_only` fail-safe. Wiring a plugin into an agent
  loop is a deliberate integration step in this release; no third-party plugin
  is registered by default. A failed call returns the `capture_only` fallback;
  the integration decides whether to capture the request for a human.
- **Deploy where it fits.** Docker Compose locally, a Coolify Compose stack
  for a full self-hosted deployment, a Render Blueprint, and Railway
  config-as-code (no hosted Railway template is published yet).

## What is in the box

| Capability | What ships |
| --- | --- |
| Shared inbox | WhatsApp binding, built-in web chat (console + embeddable widget), shared Human Inbox, handoff |
| Voice notes | WhatsApp STT → agent turn → TTS pipeline; unconfigured STT routes audio to the Human Inbox (`unsupported_media`), failed STT hands off (`ai_stt_failed`), unavailable TTS falls back to text; no transcript persistence |
| Meta onboarding | Three-tab self-hosted *bring your own* Meta app wizard, Fernet token encryption, Verify connection checks |
| Agent configuration | Versioned prompts, pgvector knowledge base, flows/automations, tools, operator-set usage limits |
| Providers | OpenAI-compatible LLM, faster-whisper STT, Kokoro TTS, neutral provider seam (realtime adapters exist; live calls are not implemented) |
| Plugin contract | Manifest-driven HTTP plugin contract, signed client, SSRF guard, `capture_only` fallback returned to the integration (wiring is an integration step) |
| Deployment | Compose, Coolify stack/guide, Render Blueprint, Railway config-as-code |

## Quickstart

```bash
git clone https://github.com/voice-now/voicenow.git
cd voicenow
cp .env.example .env
docker compose --profile local up -d
```

Open http://127.0.0.1:3001, create the first account on `/signup`, and follow
onboarding and `/setup`.

The first start pulls container images and the default `llama3.2` model. The
first Ollama turn on a CPU-only machine can take a few minutes while the model
loads; follow `docker compose logs -f ollama-pull` to see when it is ready.
To use your own OpenAI-compatible LLM/STT/TTS endpoints instead, run
`docker compose up -d` and set the provider variables in `.env`.

## Docs

- Self-hosting overview: `docs/deploy/README.md`
- Coolify: `docs/deploy/coolify.md`
- Render: `docs/deploy/render.md`
- Railway: `docs/deploy/railway.md`
- Plugins: `docs/plugins.md`
- Providers: `docs/providers.md`
- Privacy and data: `docs/setup/privacy-and-data.md`
- Meta app checklist: `docs/setup/meta-app-checklist.md`

## Known limitations

- The self-hosted Compose stack is single-node. Automation scheduling and the
  worker run in-process, so run one API replica.
- The demo credentials in `.env.example` are public by design. Rotate the
  matched auth key set (and Meta demo values) before exposing a deployment to
  real traffic.
- WhatsApp is the only active third-party channel in this release; the
  built-in web chat also works without a Meta account. The Messenger,
  Instagram and TikTok adapters are present but disabled.
- Live voice calls are not implemented yet; voice support means voice notes.
- Voice-note transcripts are not stored or shown in the inbox, and the inbox
  does not include a turn-trace drawer yet. This `v1.0.0` snapshot still
  includes the legacy WhatsApp/AI Inbox consent gate and consent record; the
  `v1.0.2` candidate removes them.
- There is no automatic deletion job. Settings → Privacy & security → Delete
  account records an audit entry only; an operator must remove Postgres and
  file data manually per `docs/setup/privacy-and-data.md`.
- This tag snapshot retains the earlier stale copy and links that `v1.0.1`
  fixes: residual plan/trial/billing strings in the web bundle plus the legacy
  `/onboarding` route; the old Help FAQ contradiction (saying a conversation
  does not transfer / the agent does not hand off); the old Delete-account
  dialog promising a 30-day deletion deadline and billing records; the
  Indonesian `web/public/conversations/README.md` with a broken relative link;
  and shared JSON schemas whose `$id` URLs return 404. These are fixed in tag
  `v1.0.1` (`3e26527`), not in tag `v1.0.0`.
- The plugin contract, client and registry ship and are tested; no third-party
  plugin is wired into the agent loop by default.
- The offline profile is CPU-oriented; speech quality and latency depend on
  your hardware, and the first Ollama turn can take a few minutes.
- Render and Railway deployments need a Supabase-compatible Postgres (Supabase
  Cloud or a self-hosted Supabase); a plain Render/Railway Postgres does not
  include GoTrue or PostgREST. Railway ships config-as-code, not a hosted
  template.

## License

Apache-2.0. Contributions are welcome — see `CONTRIBUTING.md`.

**Full changelog:** https://github.com/voice-now/voicenow/blob/main/CHANGELOG.md
````

---

## 1B. GitHub Release — Draft B: planned v1.0.2 release after owner approval

Use this body when the owner has merged the `v1.0.2` candidate, QA approval and
the owner-authorized Meta E2E checkpoint are recorded, and the owner creates and
pushes tag `v1.0.2` and publishes the release. Do not create the tag or publish
from this task; `v1.0.0` stays published at `2f119ca`, `v1.0.1` stays published
at `3e26527`, and `v1.0.2` is published as a new release (marked Latest if the
owner chooses).

**Title:** Voice Now v1.0.2 — consent-free self-hosted core and signup race fix

**Body:**

````markdown
Voice Now v1.0.2 is a patch over v1.0.1 (`3e26527`) that removes the legacy
WhatsApp/AI Inbox consent gate and consent records from the self-hosted
open-source core, documents the irreversible upgrade path, and fixes an
intermittent first-owner signup race.

## Upgrade warning: irreversible consent removal

On an existing `v1.0.0` or `v1.0.1` install, migration
`migrations/0016_drop_consents.sql` permanently deletes `public.consents`,
`public.ai_inbox_consent_evidence` and `public.ai_inbox_consent_revocations`
together with every row in them; no archive or copy is retained by default.
Back up or export those tables before upgrading if you need the records:

```bash
docker compose exec -T db pg_dump -U postgres -d postgres -Fc > voicenow-pre-0016.dump

docker compose exec -T db pg_dump -U postgres -d postgres \
  -t public.consents -t public.ai_inbox_consent_evidence \
  -t public.ai_inbox_consent_revocations > voicenow-consent-rows.sql
```

`docker/db-init.sh` prints a preflight warning before applying `0016` when those
tables still exist. The migration also redefines the publish RPCs for existing
databases. The operator is responsible for any lawful notices and consent
required in their jurisdiction. Broadcast draft contact-permission fields
(`public.broadcast_drafts`) and the optional internal demo transcript capture
tables are separate features and remain documented in
`docs/setup/privacy-and-data.md`.

## What changed since v1.0.1

- **Consent gate and records removed.** The WhatsApp/AI Inbox consent dialog,
  onboarding/connect gate, publish and AI Inbox activation checks, consent API
  routes, consent components/dictionaries and consent tables, functions and
  journal are gone from the self-hosted open-source core. The AI answers as
  soon as the install and a bound channel are ready.
- **First-owner signup race fixed.** Concurrent duplicate `POST
  /api/install/claim` calls from the account that just won the install now
  resolve idempotently to `200` with that tenant instead of `403
  install_claimed`; a different second account still receives `403
  install_claimed`. The dashboard single-flights the claim across the signup
  handler, auth callback and reverse auth gate and re-checks membership before
  signing anyone out, so fresh first-run signup lands on `/start` with no
  console 403 and no logout.
- **Upgrade and policy hardening.** `docker/db-init.sh` reconciles the rewritten
  legacy migration checksums, logs the old-to-new checksum mapping and orphan
  `0003` ledger row, and fails closed on unknown drift. Legacy `v1.0.0`/`v1.0.1`
  policy activation state files are validated and rewritten in the current
  format instead of silently downgrading `/api/policy` to `candidate`.
- **Documentation.** Deploy guides cover all migrations `0001`–`0016`,
  including the irreversible consent-removal warning; privacy and data wording
  is scoped to the removed WhatsApp/AI Inbox consent feature; release status
  accurately records the published `v1.0.0` (`2f119ca`) and `v1.0.1`
  (`3e26527`) releases and this `v1.0.2` candidate.

## Known limitations

Unchanged: single-node Compose with one API replica recommended, WhatsApp as the
only active third-party channel (plus built-in web chat), no live voice calls,
no persisted voice-note transcripts or turn-trace drawer, plugins as a shipped
contract requiring integration, CPU-oriented offline models, and public demo
credentials in `.env.example` that must be rotated for real deployments.

## Quickstart

```bash
git clone https://github.com/voice-now/voicenow.git
cd voicenow
cp .env.example .env
docker compose --profile local up -d
```

Open http://127.0.0.1:3001, create the first account on `/signup`, and follow
onboarding and `/setup`.

**Full changelog:** https://github.com/voice-now/voicenow/blob/main/CHANGELOG.md
````

---

## 2. Hacker News — Show HN

**Title:**

```
Show HN: Voice Now – self-hosted WhatsApp agents that hear voice notes
```

**URL:** `https://github.com/voice-now/voicenow`

**Maker comment (post immediately):**

```
Hi HN — I maintain Voice Now, an Apache-2.0, self-hosted agent platform for
WhatsApp with a built-in web chat and a shared Human Inbox.

What it does today:

- WhatsApp channel binding plus a shared Human Inbox with handoff reasons,
  one-click takeover. The built-in web chat works without a Meta account.
- Inbound voice notes run STT → agent turn → TTS and return as a voice note
  when TTS is configured, with a text fallback if TTS is unavailable or audio
  send fails. Unconfigured STT routes the audio to the Human Inbox
  (`unsupported_media`); a failed STT call hands off (`ai_stt_failed`) instead
  of being guessed at. Transcripts are used for the turn and are not stored or
  displayed in the inbox in this release.
- A guided bring-your-own-Meta-app wizard at /setup (Prepare, Credentials,
  Verify): App ID, WABA ID, Phone Number ID, webhook verify token and System
  User token. The token is encrypted at rest with Fernet and never returned by
  the API. Verify connection subscribes the app to the WABA and reads the phone
  number and webhook status back from Meta. No Meta Tech Provider approval.
- Zero-key quickstart: `cp .env.example .env && docker compose --profile local
  up -d` starts the stack plus Ollama, faster-whisper and Kokoro locally. Drop
  the profile for `docker compose up -d` and point LLM/STT/TTS at your own
  endpoints.
- Plugin contract in src/plugins: typed manifest, HMAC-SHA256 over
  timestamp.raw_body (±300 s window), SSRF guard and a capture_only fail-safe.
  A failed call returns the capture_only fallback for the integration to
  capture. Wiring a plugin into the agent loop is a deliberate integration
  step; no third-party plugin is wired by default.
- Deploy guides/templates for Compose, Coolify, Render (Blueprint) and Railway
  (config-as-code; no hosted Railway template yet).

Honest limitations: the Compose stack is single-node and automation scheduling
is in-process, so run one API replica; the offline models are CPU-oriented and
slow on first load; transcripts are not persisted in the inbox; Delete account
only records an audit entry and deletion is manual by an operator; the
self-hosted open-source core in v1.0.2 has no WhatsApp or AI Inbox consent gate
or record (operators upgrading from v1.0.0/v1.0.1 should back up before the
irreversible `0016` migration), so the operator is responsible for any lawful
notices and consent required in their jurisdiction;
and the demo credentials in .env.example are public values that must be rotated
for real deployments.

Feedback on the Meta wizard flow and the plugin contract would be especially
useful. Docs and deploy guides are in the repo.
```

**Reply templates:**

- _Question about scaling:_ explain single API replica, Postgres as the shared
  state, and that horizontal scaling is on the roadmap.
- _Question about data retention:_ point to `docs/setup/privacy-and-data.md`.
  Nothing is deleted automatically in this build; deletion is an operator
  command, and the page names the parts that still need manual SQL.
- _Question about voice latency:_ explain that STT/TTS are HTTP adapters, so
  latency is dominated by the provider; local CPU models are slower,
  especially the first load.

---

## 3. Reddit

Post **one tailored post per subreddit**, spaced out over the day. Read each
subreddit's self-promotion rules first and disclose that you are the maintainer
in the first sentence.

### r/selfhosted

**Title:**

```
Voice Now: open-source, self-hosted AI agent platform with a WhatsApp inbox (Apache-2.0)
```

**Body:**

```
I maintain Voice Now, an Apache-2.0, self-hosted agent platform that runs as a
Docker Compose stack.

What you get:

- A shared Human Inbox for WhatsApp and a built-in web chat (no Meta account
  needed to try the web chat).
- A WhatsApp voice-note pipeline: STT → agent turn → TTS, with a text fallback
  if TTS is unavailable or audio send fails. Unconfigured STT routes audio to
  the Human Inbox (`unsupported_media`); a failed STT call also hands off
  (`ai_stt_failed`). Transcripts are not stored or shown in the inbox in this
  release.
- Self-hosted Supabase-compatible auth/REST (Postgres 15 + pgvector, GoTrue,
  PostgREST, Kong) in the same Compose project.
- A guided bring-your-own Meta app wizard (App ID, WABA ID, Phone Number ID,
  System User token encrypted with Fernet); Verify connection subscribes the
  app to the WABA and reads the phone number back from Meta.
- An offline profile: Ollama + faster-whisper + Kokoro, all local.
- A plugin contract (typed manifest, HMAC-SHA256 signing, SSRF guard,
  capture_only fail-safe returned to the integration); wiring a plugin into
  the agent loop is an integration step in this release.

Quickstart:

    git clone https://github.com/voice-now/voicenow.git
    cd voicenow
    cp .env.example .env
    docker compose --profile local up -d

Core stack disk use is estimated at roughly 5 GB — measure it on your own
machine; the offline model profile needs more RAM and disk. Everything binds to
127.0.0.1 by default. The example credentials are public demo values; rotate
the matched auth key set before exposing it to a network you do not own.

There are deploy guides for Coolify, Render (Blueprint) and Railway
(config-as-code) in docs/deploy.

Limitations I am aware of: single-node stack, one API replica recommended
because automation scheduling is in-process, WhatsApp is the only active
third-party channel, live calls are not implemented, and transcripts are not
persisted in the inbox. Delete account only records an audit entry; deletion
is manual by an operator. Feedback on Compose ergonomics and the backup story
is very welcome.
```

### r/LocalLLaMA

**Title:**

```
Open-source WhatsApp agent that runs voice notes through local STT → LLM → TTS (Apache-2.0)
```

**Body:**

```
Sharing a project we have been building: Voice Now, a self-hosted agent
platform that treats WhatsApp voice notes as a first-class message type.

The pipeline is deliberately plain HTTP and OpenAI-compatible:

- STT: any `/v1/audio/transcriptions` endpoint (bundled profile uses
  faster-whisper)
- LLM: any `/v1/chat/completions` endpoint (bundled profile uses Ollama)
- TTS: any `/v1/audio/speech` endpoint (bundled profile uses Kokoro)

The local stack is one profile, and the API points at its own services with no
`.env` edits and no API key:

    cp .env.example .env
    docker compose --profile local up -d

The profile pulls `llama3.2` on first start. These are the defaults it wires;
set them in `.env` only to use another provider:

    LLM_BASE_URL=http://ollama:11434/v1
    LLM_API_KEY=ollama
    LLM_MODEL=llama3.2
    STT_BASE_URL=http://stt:8080/v1
    TTS_BASE_URL=http://tts:8880/v1

Everything else (built-in web chat, WhatsApp inbox, knowledge base, agent
flows) is the same stack you would run with a cloud provider. The LLM/STT/TTS
turn path talks plain HTTP and imports no model-vendor SDKs; optional RAG
embeddings use the optional `openai` extra, and flow checkpoints import
`langchain_core`/`langgraph`. The provider seam is a small adapter interface,
so swapping in another local server is an env change.

If STT is unconfigured (empty endpoint), the system does not hallucinate a
transcript: the audio message goes to the Human Inbox as an `unsupported_media`
handoff; a failed STT call hands off as `ai_stt_failed`. If TTS is unavailable
or audio send fails, the reply falls back to text. Voice-note transcripts are
not persisted or shown in the inbox in this release. On CPU, the first Ollama
turn can take a few minutes while the model loads.

Repo (Apache-2.0): https://github.com/voice-now/voicenow
Docs: https://github.com/voice-now/voicenow/tree/main/docs

I would be interested in hearing which local STT/TTS servers people would want
first-class adapters for, and whether CPU-only Whisper + Kokoro is usable
enough for a small inbox in your experience.
```

### r/AI_Agents

**Title:**

```
An open-source agent runtime with a typed plugin contract (not another chat wrapper)
```

**Body:**

```
Most "AI agent" projects stop at a chat loop. We wanted the unglamorous parts:
channel webhooks, a human inbox, tenant isolation, operator-set usage limits,
tool contracts, and a way to plug in a booking or CRM backend without forking
the core.

Voice Now is an Apache-2.0, self-hosted runtime for that:

- Channels: WhatsApp and a built-in web chat behind a channel adapter
  interface, normalized into one inbox and one conversation model.
- Agent turn: versioned prompt + knowledge base (pgvector) + tool calls.
- Plugin contract: each integration is an HTTP service described by a typed
  manifest (`schema_version`, `name`, `tools[]` with `name`, `description`,
  `side_effect`, `timeout_s`, `auth`). The core ships the manifest model, the
  signed HTTP client and the registry; wiring a plugin's tools into an agent
  loop is a deliberate integration step in this release.
- Plugin client: HMAC-SHA256 over `timestamp.raw_body`, with a 300-second
  clock-skew window. Private/loopback addresses are blocked, timeouts are
  enforced, and failures return `{"ok": false, "fallback": "capture_only",
  ...}` so the conversation can continue and the integration can capture the
  request for a human.

Why this design: plugin authors keep their own deploy and release cycle, and
the core stays small. It also lets an agency ship one integration per client
without patching the agent.

Quickstart is Docker Compose with a self-hosted Supabase-compatible stack, and
there is an optional offline model profile.

Repo: https://github.com/voice-now/voicenow
Plugin docs: https://github.com/voice-now/voicenow/tree/main/docs/plugins.md

What I would like feedback on: the tool contract (side_effect + timeout +
HMAC) versus MCP-style tool servers, and whether capture_only is the right
default when a tool fails.
```

---

## 4. Indonesian communities

Post in Bahasa Indonesia, tailored to the community. Disclose that you are the
maintainer in the first sentence, read each group's self-promotion rules first,
and answer questions instead of dropping a link and leaving. Keep it in
Indonesian where the audience is Indonesian; repository docs remain
English-first.

### Indonesian developer / self-hosting communities

**Judul:**

```
Voice Now: platform agen AI self-hosted untuk WhatsApp + voice note (Apache-2.0)
```

**Isi:**

```
Saya salah satu maintainer Voice Now, proyek Apache-2.0 yang bisa dijalankan
sendiri dengan Docker Compose. Semua data percakapan, konfigurasi agen dan
kunci provider tetap di server Anda.

Yang sudah ada di rilis v1.0.2:

- Inbox bersama untuk WhatsApp dan web chat bawaan (web chat bisa dicoba tanpa
  akun Meta).
- Voice note WhatsApp diproses STT → agen → TTS, lalu dibalas dengan voice
  note bila TTS aktif (ada fallback teks bila TTS tidak tersedia atau kirim
  audio gagal). Bila STT belum dikonfigurasi, audio diteruskan ke Human Inbox
  (`unsupported_media`); bila panggilan STT gagal, handoff sebagai
  `ai_stt_failed`. Transkrip belum disimpan atau ditampilkan di inbox pada
  rilis ini.
- Wizard "bring your own Meta app" di /setup (Prepare, Credentials, Verify):
  App ID, WABA ID, Phone Number ID, verify token dan System User token;
  token dienkripsi dengan Fernet. Verify connection mengecek langganan WABA dan
  membaca profil nomor lewat Graph API.
- Profil offline: Ollama + faster-whisper + Kokoro berjalan lokal.
- Kontrak plugin HTTP dengan manifest bertipe, tanda tangan HMAC-SHA256, guard
  SSRF dan fallback capture_only yang dikembalikan ke integrasi. Menyambungkan
  plugin ke agent loop masih langkah integrasi di rilis ini.
- Panduan deploy Coolify, Render (Blueprint) dan Railway (config-as-code).

Quickstart:

    git clone https://github.com/voice-now/voicenow.git
    cd voicenow
    cp .env.example .env
    docker compose --profile local up -d

Lalu buka http://127.0.0.1:3001, buat akun pertama di /signup. Tarikan image
dan model pertama (`llama3.2`) bisa lama; di CPU, giliran pertama Ollama bisa
beberapa menit.

Batasan yang perlu diketahui: stack Compose single-node (jalankan satu replika
API karena scheduler otomatis berjalan in-process), kredensial di .env.example
adalah nilai demo publik yang wajib dirotasi sebelum dipakai untuk trafik
nyata, channel pihak ketiga yang aktif baru WhatsApp (Messenger/Instagram/
TikTok masih nonaktif), panggilan suara langsung belum ada, dan transkrip voice
note belum disimpan di inbox.

Repo: https://github.com/voice-now/voicenow
Dokumentasi: https://github.com/voice-now/voicenow/tree/main/docs

Masukan tentang alur wizard Meta dan kontrak plugin sangat saya tunggu.
```

### Indonesian UMKM / pemilik bisnis WhatsApp communities

**Judul:**

```
Agen AI WhatsApp self-hosted, tanpa biaya per pengguna di dalam kode (open source)
```

**Isi:**

```
Saya maintainer Voice Now, aplikasi open-source (Apache-2.0) yang bisa dipasang
di server/VPS sendiri untuk membantu membalas chat dan voice note WhatsApp.

- Chat WhatsApp dan web chat masuk ke satu inbox; tim bisa mengambil alih
  percakapan kapan saja.
- Voice note masuk ditranskripsi untuk agen, lalu dijawab lewat teks atau
  voice note bila layanan suara dikonfigurasi. Bila STT belum dikonfigurasi,
  audio masuk ke inbox untuk ditangani staf; bila TTS tidak tersedia, balasan
  dikirim sebagai teks.
- Pakai aplikasi Meta Anda sendiri lewat wizard di /setup; token akses
  disimpan terenkripsi.
- Bisa jalan lokal dengan model AI lokal (Ollama, faster-whisper, Kokoro) atau
  memakai penyedia OpenAI-compatible pilihan Anda.

Ini proyek teknis: Anda perlu Docker, server/VPS, dan aplikasi Meta sendiri
untuk WhatsApp. Kredensial di .env.example hanya untuk demo lokal dan harus
diganti sebelum dipakai sungguhan. Channel pihak ketiga yang aktif baru
WhatsApp, panggilan suara langsung belum tersedia, dan transkrip voice note
belum ditampilkan di inbox.

Coba dan pelajari di: https://github.com/voice-now/voicenow
Panduan bahasa Inggris ada di https://github.com/voice-now/voicenow/tree/main/docs

Saya akan menjawab pertanyaan sebisanya; kritik dan laporan bug sangat
membantu.
```

---

## 5. Product Hunt

**Launch timing:** 12:01 AM PT, and stay available in the comments all day.
(Only use if the owner decides to launch on Product Hunt.)

**Tagline (52 chars):**

```
Self-hosted WhatsApp AI agents that hear voice notes
```

**Short description (≤260 chars):**

```
Voice Now is an open-source, self-hosted agent platform for WhatsApp and web chat. Connect your own Meta app, run voice notes through STT → agent → TTS, and keep a human in the loop. Docker Compose, Apache-2.0.
```

**Topics:** Artificial Intelligence · Open Source · Customer Communication ·
Developer Tools · Self-Hosted

**First maker comment:**

```
Hi Product Hunt! I maintain Voice Now.

We wanted a self-hosted agent stack we could actually inspect: WhatsApp
channels, voice notes, a Human Inbox and model providers we choose.

Voice Now v1.0.2 is Apache-2.0 and runs with Docker Compose:

- Bring your own Meta app: a three-tab wizard at /setup (Prepare, Credentials,
  Verify) for the App ID, WABA ID, Phone Number ID and System User token. Token
  is encrypted at rest with Fernet; Verify connection subscribes the app to the
  WABA and reads the phone number back from Meta. No Meta Tech Provider
  approval.
- Voice notes: STT → agent turn → TTS, with a text fallback if TTS is
  unavailable or audio send fails; if STT is unconfigured, audio goes to the
  Human Inbox (`unsupported_media`), and a failed STT call hands off as
  `ai_stt_failed`. Transcripts are not persisted or shown in the inbox in this
  release.
- Human Inbox with handoff reasons and one-click takeover/return to AI, for
  WhatsApp and the built-in web chat.
- Plugin contract (typed manifest, HMAC-SHA256 signing, SSRF guard,
  capture_only fallback); wiring a plugin into the agent loop is an integration
  step in this release.
- Zero-key quickstart:

      cp .env.example .env && docker compose --profile local up -d

  That starts the stack plus local Ollama, faster-whisper and Kokoro. Deploy
  guides for Coolify, Render (Blueprint) and Railway (config-as-code) are in
  docs/deploy.

We are at v1.0.2, so please be honest: tell us what breaks, what is missing,
and what you would need before running it for real customers. Known limits:
single-node Compose, one API replica recommended, CPU local models are slow on
first load, Delete account records an audit entry only and deletion is manual
by an operator, and demo credentials in .env.example must be rotated. I will
be here all day to answer questions.
```

**Screenshot / gallery shot list (1272×760 or 16:10):**

1. **Hero:** split shot of a WhatsApp voice note and the dashboard Human Inbox
   with the agent reply. Caption: "Voice notes, answered — with a human in the
   loop."
2. **Quickstart terminal:** `docker compose --profile local up -d` and healthy
   services. Caption: "Zero-key self-hosted quickstart. No cloud account."
3. **Meta wizard:** Prepare / Credentials / Verify tabs with masked fields.
   Caption: "Bring your own Meta Business portfolio."
4. **Human Inbox thread:** AI reply, Take over button and handoff banner.
   Caption: "One-click takeover. Real handoff state."
5. **Setup checklist:** `/setup` checklist with completed steps. Caption: "A
   setup guide that shows what is left."
6. **Plugin manifest:** `docs/plugins.md` manifest and HMAC header.
   Caption: "Plugin contract: signed HTTP services, not forked code."
7. **Deploy options:** Compose, Render Blueprint, Railway config, Coolify
   guide. Caption: "Deploy where you want. Apache-2.0."

**Gallery notes:** no real customer names, phone numbers, tokens or internal
hostnames; use one consistent demo tenant; keep captions inside the image safe
area. Do not mock up a transcript panel or turn-trace drawer that the product
does not have.

---

## 6. n8n / Make / AI-agency builder community

**Where:** n8n community forum, Make community, AI-agency Slack/Discord
communities, and relevant weekly self-promo threads. Follow each community's
self-promotion rules.

**Title:**

```
Open-source WhatsApp agent runtime with a signed HTTP plugin contract
```

**Body:**

```
If you build client automations, you have probably hit the same wall: the
client wants WhatsApp + an AI agent + a human inbox, and per-seat pricing or
data-residency rules kill the project.

Voice Now is an Apache-2.0, self-hosted runtime you can deploy per client:

- WhatsApp inbound, normalized into one conversation model, plus a built-in web
  chat channel.
- Voice notes: STT → agent → TTS, with a typed fallback that routes audio to the
  Human Inbox when STT is unconfigured (`unsupported_media`) or fails
  (`ai_stt_failed`), and a text reply when TTS is unavailable. Transcripts are
  not persisted in the inbox in this release.
- A Human Inbox for handoff, with handoff reasons stored in Postgres.
- A plugin contract for the rest of the stack: booking, CRM, calendar, internal
  APIs. Each plugin is your own HTTP service, described by a small manifest and
  signed with HMAC-SHA256 over `timestamp.raw_body`. The core ships the
  manifest model, client and registry; wiring the tool calls into an agent loop
  is an integration step in this release.

That last part is the useful bit for automation builders: you can put an n8n
webhook (or a small FastAPI service) behind the contract, keep your client
logic in your own repo, and avoid forking the agent core. Failures return a
`capture_only` fallback when a tool call is wired, so the conversation can
continue and the integration can capture the request for a human.

Deploy: Docker Compose locally, Coolify guide for a client server, or Render
Blueprint / Railway config-as-code for a managed test environment. Offline
models are an optional `--profile local` profile.

Repo: https://github.com/voice-now/voicenow
Plugin contract: https://github.com/voice-now/voicenow/tree/main/docs/plugins.md

Happy to answer questions about the contract, the HMAC verification, or the
Meta onboarding flow.
```

---

## 7. Claim checklist (read before publishing)

Safe to say:

- Apache-2.0, self-hosted, model-agnostic. The LLM/STT/TTS turn path talks
  plain HTTP and imports no model-vendor SDKs; optional RAG embeddings use the
  optional `openai` extra and flow checkpoints import `langchain_core`.
- WhatsApp is the only active third-party channel; the built-in web chat also
  works without a Meta account.
- Voice notes: STT → agent turn → TTS. Unconfigured STT routes audio to the
  Human Inbox (`unsupported_media`); a failed STT call hands off
  (`ai_stt_failed`); missing/failed TTS falls back to a text reply. Transcripts
  are used for the turn and are not stored or displayed in the inbox.
- Guided three-tab bring-your-own Meta app wizard (Prepare, Credentials,
  Verify); tokens encrypted with Fernet; Verify connection checks the WABA
  subscription, phone number and webhook values.
- Plugin contract: typed manifest, HMAC-SHA256, SSRF guard, `capture_only`
  fallback returned to the integration. Wiring a plugin into the agent loop is
  an integration step; no third-party plugin is wired by default.
- The `v1.0.2` candidate self-hosted open-source core has no WhatsApp or AI
  Inbox consent gate or record (tags `v1.0.0`/`v1.0.1` still include the legacy
  consent feature; upgrading with `0016_drop_consents.sql` irreversibly deletes
  the consent tables, so back up first);
  Delete account records an audit entry only and deletion is manual by an
  operator per `docs/setup/privacy-and-data.md`.
- Repository is public; tags and GitHub Releases `v1.0.0` (`2f119ca`) and
  `v1.0.1` (`3e26527`) are already published. The `v1.0.2` candidate in this
  tree is not tagged or published yet; the owner approves and publishes it
  after QA approval and the Meta E2E checkpoint.
- Deployment: Docker Compose locally, Coolify stack/guide, Render Blueprint,
  Railway config-as-code (no hosted Railway template yet).
- Offline profile with Ollama, faster-whisper and Kokoro; CPU-oriented, first
  Ollama turn can take minutes.
- Demo credentials in `.env.example` are public and must be rotated for real
  deployments.

Do **not** say:

- That transcripts or turn traces are stored/displayed in the inbox, or that a
  ticket drawer contains a full turn trace.
- That Messenger, Instagram, TikTok or live voice calls work: they are not
  active yet.
- That booking/sales plugins are wired out of the box.
- That Railway or Coolify have a one-click hosted template: Railway ships
  config-as-code, Coolify ships a Compose template/guide, Render has a Blueprint.
- That nothing is published, that no `v1.0.0` or `v1.0.1` tag/release exists,
  that the `v1.0.0` or `v1.0.1` tag already contains the consent removal or
  first-owner signup race fix, or that the `v1.0.2` candidate is already
  tagged/published.
- That account deletion happens automatically within 30 days, that invoices or
  billing records exist in this self-hosted app, or that the `v1.0.2` candidate
  asks for or records WhatsApp/AI Inbox consent during onboarding (tags
  `v1.0.0`/`v1.0.1` still included the legacy consent feature).
- "Better than <competitor>" or any comparison or statistic (including "half
  of messages are voice notes") you did not measure.
- "Production-ready at any scale", "unlimited messages/agents", or uptime/SLA
  claims.
- "Fully offline by default" — offline requires the `--profile local` models.
- "No setup required" — the quickstart needs Docker, and WhatsApp needs a Meta
  app and public HTTPS endpoint.
- Anything about customers, revenue, stars or benchmarks that is not verifiable
  on launch day.

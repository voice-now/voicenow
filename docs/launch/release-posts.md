# Release posts — Voice Now v1.0.0

Ready-to-edit drafts and release notes. Known repository links are filled in;
the owner supplies the hosted demo/video links and release date before posting:

| Field | Value |
| --- | --- |
| Repository | `https://github.com/voice-now/voicenow` |
| Docs | `https://github.com/voice-now/voicenow/tree/main/docs` |
| Changelog | `https://github.com/voice-now/voicenow/blob/main/CHANGELOG.md` |
| `<video-url>` | Demo video URL (owner supplies) |
| `<demo-url>` | Hosted demo, if any (owner supplies; optional) |
| `<release-date>` | Launch date, also added to the `CHANGELOG.md` v1.0.0 heading |

**Voice rules:** write like a maintainer, not a marketer. State what works,
name the limitations, and never invent benchmarks, customer counts, statistics
or comparisons you cannot support. Do not claim features that are not wired in
this release (transcript persistence, turn traces, live third-party plugins,
enabled non-WhatsApp channels, live calls, or a hosted Railway template).

---

## 1. GitHub Release — v1.0.0

**Title:** Voice Now v1.0.0 — self-hosted AI agents for WhatsApp

**Body:**

```markdown
Voice Now v1.0.0 is the first public release: an Apache-2.0, self-hosted,
model-agnostic AI agent platform. It answers customers on WhatsApp and the
built-in web chat, handles WhatsApp voice notes end-to-end (speech-to-text →
agent turn → text-to-speech), and keeps a human in the loop through a shared
Human Inbox.

## Highlights

- **Zero-key quickstart.** `cp .env.example .env && docker compose --profile
  local up -d` brings up Postgres + pgvector, Supabase-compatible auth and REST
  (GoTrue, PostgREST, Kong), the FastAPI API, the Next.js dashboard, and local
  Ollama, faster-whisper and Kokoro containers. No cloud account and no API
  keys. Prefer your own provider? Drop the profile: `docker compose up -d` and
  set `LLM_*` / `STT_*` / `TTS_*` in `.env`.
- **Voice notes, with an honest fallback.** Inbound WhatsApp voice notes run
  STT → agent turn → TTS and return as a voice note when TTS is configured,
  with a text fallback if audio send fails. When STT is not configured, the
  audio is routed to the Human Inbox (`unsupported_media`) instead of being
  guessed at. Transcripts are used for the turn and are not persisted or
  displayed in the inbox in this release.
- **Bring your own Meta app.** A three-tab wizard at `/setup` (Prepare,
  Credentials, Verify) collects the App ID, WABA ID, Phone Number ID, webhook
  verify token and System User token. Tokens are encrypted at rest with
  Fernet and never returned by the API. **Verify connection** subscribes the
  app to the WABA and reads the phone number and webhook status back through
  the Graph API. No Meta Tech Provider approval required.
- **Shared Human Inbox.** WhatsApp and built-in web chat conversations,
  handoff reasons, one-click **Take over** / **Return to AI**, consent
  records (Settings → WhatsApp AI consent and the Inbox consent dialog) and
  linked requests.
- **Offline AI profile.** `docker compose --profile local up -d` adds Ollama,
  faster-whisper and Kokoro (`llama3.2` is pulled on first start).
- **Plugin contract.** The core ships a typed `PluginManifest`, an HTTP client
  with HMAC-SHA256 signing over `timestamp.raw_body` (±300 s clock skew), an
  SSRF guard and a `capture_only` fail-safe. Wiring a plugin into an agent
  loop is a deliberate integration step in this release; no third-party plugin
  is registered by default.
- **Deploy where it fits.** Docker Compose locally, a Coolify Compose stack
  for a full self-hosted deployment, a Render Blueprint, and Railway
  config-as-code (no hosted Railway template is published yet).

## What is in the box

| Capability | What ships |
| --- | --- |
| Shared inbox | WhatsApp binding, built-in web chat (console + embeddable widget), shared Human Inbox, handoff, consent records |
| Voice notes | WhatsApp STT → agent turn → TTS pipeline with a typed degraded path to the Human Inbox; no transcript persistence |
| Meta onboarding | Three-tab self-hosted *bring your own* Meta app wizard, Fernet token encryption, Verify connection checks |
| Agent configuration | Versioned prompts, pgvector knowledge base, flows/automations, tools, operator-set usage limits |
| Providers | OpenAI-compatible LLM, faster-whisper STT, Kokoro TTS, neutral provider seam (realtime adapters exist; live calls are not implemented) |
| Plugin contract | Manifest-driven HTTP plugin contract, signed client, SSRF guard, `capture_only` fallback (wiring is an integration step) |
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
  does not include a turn-trace or consent-evidence drawer yet. Consent notice
  and status are available in Settings → WhatsApp AI consent and the Inbox
  consent dialog.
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
```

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
  one-click takeover and consent records. The built-in web chat works without
  a Meta account.
- Inbound voice notes run STT → agent turn → TTS and return as a voice note
  when TTS is configured, with a text fallback. If STT is not configured, the
  audio is routed to the Human Inbox instead of being guessed at. Transcripts
  are used for the turn and are not stored or displayed in the inbox in this
  release.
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
  Wiring a plugin into the agent loop is a deliberate integration step; no
  third-party plugin is wired by default.
- Deploy guides/templates for Compose, Coolify, Render (Blueprint) and Railway
  (config-as-code; no hosted Railway template yet).

Honest limitations: the Compose stack is single-node and automation scheduling
is in-process, so run one API replica; the offline models are CPU-oriented and
slow on first load; transcripts are not persisted in the inbox; and the demo
credentials in .env.example are public values that must be rotated for real
deployments.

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
  if audio send fails. If STT/TTS is not configured, audio is routed to the
  Human Inbox instead of being dropped. Transcripts are not stored or shown in
  the inbox in this release.
- Self-hosted Supabase-compatible auth/REST (Postgres 15 + pgvector, GoTrue,
  PostgREST, Kong) in the same Compose project.
- A guided bring-your-own Meta app wizard (App ID, WABA ID, Phone Number ID,
  System User token encrypted with Fernet); Verify connection subscribes the
  app to the WABA and reads the phone number back from Meta.
- An offline profile: Ollama + faster-whisper + Kokoro, all local.
- A plugin contract (typed manifest, HMAC-SHA256 signing, SSRF guard,
  capture_only fail-safe); wiring a plugin into the agent loop is an
  integration step in this release.

Quickstart:

    git clone https://github.com/voice-now/voicenow.git
    cd voicenow
    cp .env.example .env
    docker compose --profile local up -d

Core stack is roughly 5 GB of disk; the offline model profile needs more RAM
and disk. Everything binds to 127.0.0.1 by default. The example credentials are
public demo values; rotate the matched auth key set before exposing it to a
network you do not own.

There are deploy guides for Coolify, Render (Blueprint) and Railway
(config-as-code) in docs/deploy.

Limitations I am aware of: single-node stack, one API replica recommended
because automation scheduling is in-process, WhatsApp is the only active
third-party channel, live calls are not implemented, and transcripts are not
persisted in the inbox. Feedback on Compose ergonomics and the backup story is
very welcome.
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
flows) is the same stack you would run with a cloud provider. The agent does
not import vendor SDKs; the provider seam is a small adapter interface, so
swapping in another local server is an env change.

If a speech provider is missing, the system does not hallucinate a transcript:
the audio message goes to the Human Inbox as an `unsupported_media` handoff.
Voice-note transcripts are not persisted or shown in the inbox in this release.
On CPU, the first Ollama turn can take a few minutes while the model loads.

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
  ...}` so the conversation can continue and a human sees the request.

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

Yang sudah ada di rilis v1.0.0:

- Inbox bersama untuk WhatsApp dan web chat bawaan (web chat bisa dicoba tanpa
  akun Meta).
- Voice note WhatsApp diproses STT → agen → TTS, lalu dibalas dengan voice
  note bila TTS aktif (ada fallback teks). Bila STT belum dikonfigurasi, audio
  diteruskan ke Human Inbox, bukan ditebak. Transkrip belum disimpan atau
  ditampilkan di inbox pada rilis ini.
- Wizard "bring your own Meta app" di /setup (Prepare, Credentials, Verify):
  App ID, WABA ID, Phone Number ID, verify token dan System User token;
  token dienkripsi dengan Fernet. Verify connection mengecek langganan WABA dan
  membaca profil nomor lewat Graph API.
- Profil offline: Ollama + faster-whisper + Kokoro berjalan lokal.
- Kontrak plugin HTTP dengan manifest bertipe, tanda tangan HMAC-SHA256, guard
  SSRF dan fallback capture_only. Menyambungkan plugin ke agent loop masih
  langkah integrasi di rilis ini.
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
  voice note bila layanan suara dikonfigurasi. Bila layanan suara belum ada,
  audio masuk ke inbox untuk ditangani staf.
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

Voice Now v1.0.0 is Apache-2.0 and runs with Docker Compose:

- Bring your own Meta app: a three-tab wizard at /setup (Prepare, Credentials,
  Verify) for the App ID, WABA ID, Phone Number ID and System User token. Token
  is encrypted at rest with Fernet; Verify connection subscribes the app to the
  WABA and reads the phone number back from Meta. No Meta Tech Provider
  approval.
- Voice notes: STT → agent turn → TTS, with a text fallback if audio send
  fails; if STT isn't configured, audio goes to the Human Inbox. Transcripts
  are not persisted or shown in the inbox in this release.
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

We are at v1.0.0, so please be honest: tell us what breaks, what is missing,
and what you would need before running it for real customers. Known limits:
single-node Compose, one API replica recommended, CPU local models are slow on
first load, and demo credentials in .env.example must be rotated. I will be
here all day to answer questions.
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
  Human Inbox when speech is not configured. Transcripts are not persisted in
  the inbox in this release.
- A Human Inbox for handoff, with consent records and handoff reasons stored in
  Postgres.
- A plugin contract for the rest of the stack: booking, CRM, calendar, internal
  APIs. Each plugin is your own HTTP service, described by a small manifest and
  signed with HMAC-SHA256 over `timestamp.raw_body`. The core ships the
  manifest model, client and registry; wiring the tool calls into an agent loop
  is an integration step in this release.

That last part is the useful bit for automation builders: you can put an n8n
webhook (or a small FastAPI service) behind the contract, keep your client
logic in your own repo, and avoid forking the agent core. Failures return a
`capture_only` fallback when a tool call is wired, so the conversation can
continue and a human sees the request.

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

- Apache-2.0, self-hosted, model-agnostic, no vendor SDKs in the core.
- WhatsApp is the only active third-party channel; the built-in web chat also
  works without a Meta account.
- Voice notes: STT → agent turn → TTS, with a text fallback and typed
  degradation to the Human Inbox (`unsupported_media`) when STT is missing.
  Transcripts are used for the turn and are not stored or displayed in the inbox.
- Guided three-tab bring-your-own Meta app wizard (Prepare, Credentials,
  Verify); tokens encrypted with Fernet; Verify connection checks the WABA
  subscription, phone number and webhook values.
- Plugin contract: typed manifest, HMAC-SHA256, SSRF guard, `capture_only`
  fallback. Wiring a plugin into the agent loop is an integration step; no
  third-party plugin is wired by default.
- Deployment: Docker Compose locally, Coolify stack/guide, Render Blueprint,
  Railway config-as-code (no hosted Railway template yet).
- Offline profile with Ollama, faster-whisper and Kokoro; CPU-oriented, first
  Ollama turn can take minutes.
- Demo credentials in `.env.example` are public and must be rotated for real
  deployments.

Do **not** say:

- That transcripts or turn traces are stored/displayed in the inbox, or that a
  ticket drawer contains consent evidence or a full turn trace.
- That Messenger, Instagram, TikTok or live voice calls work: they are not
  active yet.
- That booking/sales plugins are wired out of the box.
- That Railway or Coolify have a one-click hosted template: Railway ships
  config-as-code, Coolify ships a Compose template/guide, Render has a Blueprint.
- "Better than <competitor>" or any comparison or statistic (including "half
  of messages are voice notes") you did not measure.
- "Production-ready at any scale", "unlimited messages/agents", or uptime/SLA
  claims.
- "Fully offline by default" — offline requires the `--profile local` models.
- "No setup required" — the quickstart needs Docker, and WhatsApp needs a Meta
  app and public HTTPS endpoint.
- Anything about customers, revenue, stars or benchmarks that is not verifiable
  on launch day.

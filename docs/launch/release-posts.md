# Release posts — Voice Now v1.0.0

Ready-to-edit English drafts. Replace every placeholder before publishing:

| Placeholder | Replace with |
| --- | --- |
| `<repo-url>` | `https://github.com/voice-now/voicenow` |
| `<demo-url>` | Hosted demo, if any |
| `<video-url>` | Demo video URL |
| `<docs-url>` | `https://github.com/voice-now/voicenow/tree/main/docs` |
| `<release-date>` | Launch date |

**Voice rules:** write like a maintainer, not a marketer. State what works,
name the limitations, and never invent benchmarks, customer counts or
comparisons you cannot support.

---

## 1. GitHub Release — v1.0.0

**Title:** Voice Now v1.0.0 — self-hosted omnichannel AI + voice agents

**Body:**

```markdown
Voice Now v1.0.0 is the first stable release: an Apache-2.0, self-hosted,
model-agnostic omnichannel AI agent platform. It answers customers on
WhatsApp, Messenger, Instagram and TikTok, handles voice notes end-to-end
(speech-to-text → agent turn → text-to-speech), and keeps a human in the loop
through a shared inbox.

## Highlights

- **One-command quickstart.** `cp .env.example .env && docker compose up -d`
  brings up Postgres + pgvector, Supabase-compatible auth and REST, Kong, the
  API and the dashboard. No cloud account, no API keys.
- **Voice notes, not voice-note guesses.** Audio is transcribed, answered by the
  agent, and answered back with TTS. When STT/TTS is not configured, audio is
  routed to the Human Inbox instead of being silently dropped.
- **Bring your own Meta app.** A guided wizard collects the App ID, WABA ID,
  Phone Number ID and System User token. Tokens are encrypted at rest with
  Fernet. No Meta Tech Provider approval required.
- **Offline AI profile.** `docker compose --profile local up -d` adds Ollama,
  faster-whisper and Kokoro on your own machine.
- **Plugins, not blobs.** Booking and sales integrations are HTTP plugins with a
  typed manifest and HMAC-SHA256 signing, SSRF protection, timeouts and a
  `capture_only` fail-safe.
- **Deploy anywhere.** Docker Compose locally, Coolify for a full self-hosted
  stack, or one-click templates for Render and Railway.

## What is in the box

| Capability | What ships |
| --- | --- |
| Omnichannel inbox | WhatsApp / Messenger / Instagram / TikTok bindings, shared Human Inbox, handoff, consent evidence |
| Voice notes | STT → agent → TTS pipeline with a typed degraded path |
| Meta onboarding | Self-hosted bring-your-own Meta app wizard |
| Agent configuration | Versioned prompts, pgvector knowledge base, flows, tools, operator-set usage limits |
| Providers | OpenAI-compatible LLM, faster-whisper STT, Kokoro TTS, neutral provider seam |
| Plugins | Manifest-driven HTTP plugins, HMAC signing, SSRF guard, fail-safe |
| Deployment | Compose, Coolify, Render, Railway |

## Quickstart

```bash
git clone <repo-url>.git
cd voicenow
cp .env.example .env
docker compose up -d
```

Open http://127.0.0.1:3001, create an account, and follow `/setup`.

## Docs

- Self-hosting overview: `docs/deploy/README.md`
- Coolify: `docs/deploy/coolify.md`
- Render: `docs/deploy/render.md`
- Railway: `docs/deploy/railway.md`
- Plugins: `docs/plugins.md`
- Providers: `docs/providers.md`

## Known limitations

- The self-hosted Compose stack runs single-node. Automation scheduling is
  in-process, so run one API replica.
- The demo credentials in `.env.example` are public by design. Rotate the matched
  auth key set before exposing a deployment to real traffic.
- Messenger, Instagram and TikTok channel paths are implemented, but WhatsApp is
  the most exercised path in this release.
- The offline profile is CPU-oriented; speech quality and latency depend on your
  hardware.

## License

Apache-2.0. Contributions are welcome — see `CONTRIBUTING.md`.

**Full changelog:** <repo-url>/compare/v0.1.0...v1.0.0
```

---

## 2. Hacker News — Show HN

**Title (68 chars):**

```
Show HN: Voice Now – self-hosted WhatsApp agents that hear voice notes
```

**URL:** `<repo-url>`

**Maker comment (post immediately):**

```
Hi HN — I maintain Voice Now, an open-source (Apache-2.0) omnichannel agent
platform that runs on your own machine.

The motivating problem: a lot of small businesses now get customer support
through WhatsApp, and a growing share of those messages are voice notes.
Helpdesk tools either skip audio, charge per seat, or send everything to a
cloud model. We wanted the boring, self-hosted version of that: your database,
your models, your Meta app.

What it actually does today:

- WhatsApp / Messenger / Instagram / TikTok channel bindings with a shared
  human inbox.
- A voice note goes STT → agent turn → TTS, with the transcript and trace
  stored. If STT is not configured, the audio is routed to a human instead of
  being guessed at.
- A guided "bring your own Meta app" wizard: System User token, WABA ID, phone
  number ID, webhook verification. No Meta Tech Provider review.
- Plugins are HTTP services with a typed manifest and HMAC-SHA256 signing over
  timestamp.raw_body, plus an SSRF guard and a capture_only fallback.
- Docker Compose quickstart with a self-hosted Supabase-compatible stack
  (Postgres + pgvector, GoTrue, PostgREST, Kong). `--profile local` adds
  Ollama, faster-whisper and Kokoro for a fully offline setup.

The repo is Apache-2.0 and the quickstart needs no external account:
`cp .env.example .env && docker compose up -d`. There are also templates for
Coolify, Render and Railway if you want a public HTTPS deployment.

Honest limitations: this is a v1.0 of a large surface area. The Compose stack is
single-node, the WhatsApp path is more battle-tested than the other channels,
and the speech stack is CPU-friendly rather than fast. I would especially value
feedback on the plugin contract and on the Meta wizard flow.

Docs and deploy guides are in the repo. Happy to answer anything.
```

**Reply templates:**

- _Question about scaling:_ explain single API replica, Postgres as the shared
  state, and that horizontal scaling is on the roadmap.
- _Question about data retention:_ point to `docs/setup/privacy-and-data.md`.
  Nothing is deleted automatically in this build; deletion is an operator
  command, and the page names the parts that still need manual SQL.
- _Question about voice latency:_ explain that STT/TTS are HTTP adapters, so
  latency is dominated by the provider; local CPU models are slower.

---

## 3. Reddit

Post **one tailored post per subreddit**, spaced at least two hours apart.
Read each subreddit's self-promotion rules first and disclose that you are the
maintainer in the first sentence.

### r/selfhosted

**Title:**

```
Voice Now: open-source, self-hosted omnichannel AI agent platform with a WhatsApp inbox (Apache-2.0)
```

**Body:**

```
I maintain Voice Now, a self-hosted alternative to per-seat helpdesk/AI-agent
products. It is Apache-2.0 and runs as a Docker Compose stack.

What you get:

- A shared Human Inbox for WhatsApp, Messenger, Instagram and TikTok.
- A voice-note pipeline: STT → agent turn → TTS, with transcripts and turn
  traces stored. If STT/TTS is not configured, audio goes to a human instead of
  being dropped.
- Self-hosted Supabase-compatible auth/REST (Postgres 15 + pgvector, GoTrue,
  PostgREST, Kong) in the same Compose project.
- A guided "bring your own Meta app" wizard, so no Meta Tech Provider approval
  is needed.
- Plugins as separate HTTP services with HMAC signing and SSRF protection.
- An offline profile: Ollama + faster-whisper + Kokoro, all local.

Quickstart:

    git clone <repo-url>
    cd voicenow
    cp .env.example .env
    docker compose up -d

Core stack is roughly 5 GB of disk; the offline model profile needs more RAM
and disk. Everything binds to 127.0.0.1 by default. The example credentials are
public demo values; rotate them before exposing it to a network you do not own.

There are deploy guides for Coolify, Render and Railway in docs/deploy.

Limitations I am aware of: single-node stack, one API replica recommended
because automation scheduling is in-process, and WhatsApp is the most tested
channel. Feedback on the Compose ergonomics and backup story is very welcome.
```

### r/LocalLLaMA

**Title:**

```
Open-source WhatsApp agent that runs voice notes through local STT → LLM → TTS (Apache-2.0)
```

**Body:**

```
Sharing a project we have been building: Voice Now, a self-hosted agent
platform that treats voice notes as a first-class message type.

The pipeline is deliberately plain HTTP and OpenAI-compatible:

- STT: any `/v1/audio/transcriptions` endpoint (bundled profile uses
  faster-whisper)
- LLM: any `/v1/chat/completions` endpoint (bundled profile uses Ollama)
- TTS: any `/v1/audio/speech` endpoint (bundled profile uses Kokoro)

So the local stack is one profile, and it points the API at its own services
(no `.env` edits, no API key):

    cp .env.example .env
    docker compose --profile local up -d

The profile pulls `llama3.2` on first start. These are the defaults it wires;
set them in `.env` only to use another provider:

    LLM_BASE_URL=http://ollama:11434/v1
    LLM_API_KEY=ollama
    LLM_MODEL=llama3.2
    STT_BASE_URL=http://stt:8080/v1
    TTS_BASE_URL=http://tts:8880/v1

Everything else (channels, inbox, knowledge base, bookings) is the same stack
you would run with a cloud provider. The agent does not import vendor SDKs; the
provider seam is a small adapter interface, so swapping in another local server
is an env change.

If a speech provider is missing, the system does not hallucinate a transcript:
the audio message is routed to the Human Inbox as an attachment.

Repo (Apache-2.0): <repo-url>
Docs: <docs-url>

I would be interested in hearing which local STT/TTS servers people would want
first-class adapters for, and whether CPU-only Whisper + Kokoro is usable enough
for a small inbox in your experience.
```

### r/AI_Agents

**Title:**

```
An open-source omnichannel agent runtime with a typed plugin contract (not another chat wrapper)
```

**Body:**

```
Most "AI agent" projects stop at a chat loop. We wanted the unglamorous parts:
channel webhooks, a human inbox, tenant isolation, operator-set usage limits, tool contracts, and
a way to plug in a booking or CRM backend without forking the core.

Voice Now is an Apache-2.0, self-hosted runtime for that:

- Channels: WhatsApp / Messenger / Instagram / TikTok, normalized into one
  inbox and one conversation model.
- Agent turn: versioned prompt + knowledge base (pgvector) + tool calls.
- Plugins: each integration is an HTTP service described by a typed manifest
  (`schema_version`, `name`, `tools[]` with `name`, `description`,
  `side_effect`, `timeout_s`, `auth`).
- Every plugin call is signed: HMAC-SHA256 over `timestamp.raw_body`, with a
  300-second clock-skew window. Private/loopback addresses are blocked, and
  failures return `{"ok": false, "fallback": "capture_only", ...}` so the
  conversation continues and a human sees the request.

Why this design: plugin authors keep their own deploy and release cycle, and
the core stays small. It also makes agencies able to ship one integration per
client without patching the agent.

Quickstart is Docker Compose with a self-hosted Supabase-compatible stack, and
there is an offline model profile.

Repo: <repo-url>
Plugin docs: <docs-url>/plugins.md

What I would like feedback on: the tool contract (side_effect + timeout +
HMAC) versus MCP-style tool servers, and whether capture_only is the right
default when a tool fails.
```

---

## 4. Product Hunt

**Launch timing:** 12:01 AM PT, and stay available in the comments all day.

**Tagline (54 chars):**

```
Self-hosted WhatsApp AI agents that hear voice notes
```

**Short description (≤260 chars):**

```
Voice Now is an open-source, self-hosted alternative to per-seat inbox AI.
Connect WhatsApp with your own Meta app, run voice notes through STT → agent →
TTS, and keep a human in the loop. Docker Compose, offline models, Apache-2.0.
```

**Topics:** Artificial Intelligence · Open Source · Customer Communication ·
Developer Tools · Self-Hosted

**First maker comment:**

```
Hi Product Hunt! I maintain Voice Now.

We built it because the tools we tried treated voice notes as an afterthought.
Customers send a 20-second audio message, and the tool either ignores it, sends
it to a cloud model without asking, or charges per agent seat for the privilege.

Voice Now is the self-hosted version we wanted:

- Bring your own Meta app: a wizard for the App ID, WABA ID, phone number and
  System User token. No Meta Tech Provider review. Tokens are encrypted at rest.
- Voice notes end-to-end: transcription, agent reply, and a spoken reply, with
  the transcript and trace in the inbox.
- A human inbox with handoff, so the AI can step aside.
- Plugins for booking/CRM as signed HTTP services, not forked code.
- One-command Docker Compose quickstart with no cloud account required, plus an
  offline profile (Ollama + faster-whisper + Kokoro).

It is Apache-2.0. You can run it locally in about five minutes:

    cp .env.example .env && docker compose up -d

There are one-click deploy guides for Render, Railway and Coolify.

We are at v1.0, so please be kind but honest: tell us what breaks, what is
missing, and what you would need before running it for real customers. I will
be here all day to answer questions.
```

**Screenshot / gallery shot list (1272×760 or 16:10):**

1. **Hero:** dashboard Human Inbox with a voice note, transcript and agent reply.
   Caption: “Voice notes, transcribed and answered — with a human in the loop.”
2. **Quickstart terminal:** `docker compose up -d` and healthy services.
   Caption: “Five-minute self-hosted quickstart. No cloud account.”
3. **Meta wizard:** the four-step card with masked fields.
   Caption: “Bring your own Meta Business portfolio.”
4. **Voice note thread:** inbox close-up with transcript and TTS reply badge.
   Caption: “STT → agent → TTS, all stored.”
5. **Setup guide:** checklist showing provider, channel and automation status.
   Caption: “A setup guide that tells you what is still missing.”
6. **Plugin manifest:** code view of the booking manifest and HMAC header.
   Caption: “Plugins are signed HTTP services, not forked code.”
7. **Deploy options:** three logos/commands (Compose, Render, Railway, Coolify).
   Caption: “Deploy where you want. Apache-2.0.”

**Gallery notes:** no real customer names, phone numbers or tokens; use a
consistent demo tenant; keep captions inside the image safe area.

---

## 5. n8n / Make / AI-agency builder community

**Where:** n8n community forum, Make community, AI-agency Slack/Discord
communities, and relevant weekly self-promo threads.

**Title:**

```
Open-source WhatsApp agent runtime you can wire into n8n/Make as a signed HTTP plugin
```

**Body:**

```
If you build client automations, you have probably hit the same wall: the
client wants WhatsApp + an AI agent + a human inbox, and the per-seat pricing
or data-residency rules kill the project.

Voice Now is an Apache-2.0, self-hosted runtime you can deploy per client:

- WhatsApp (plus Messenger/Instagram/TikTok) inbound, normalized into one
  conversation model.
- Voice notes: STT → agent → TTS, with a typed fallback that routes audio to a
  human when speech is not configured.
- A Human Inbox for handoff, with consent and turn traces stored in Postgres.
- A plugin contract for the rest of the stack: booking, CRM, calendar, internal
  APIs. Each plugin is your own HTTP service, described by a small manifest and
  verified with HMAC-SHA256 over `timestamp.raw_body`.

That last part is the useful bit for automation builders: you can put an n8n
webhook (or a small FastAPI service) behind the plugin contract, keep your
client logic in your own repo, and never fork the agent core. Failures return a
`capture_only` fallback, so the conversation continues and a human sees the
request.

Deploy: Docker Compose locally, Coolify for a client server, or Render/Railway
templates for a managed test environment. Offline models are an opt-in profile.

Repo: <repo-url>
Plugin contract: <docs-url>/plugins.md

Happy to answer questions about the contract, the HMAC verification, or the
Meta onboarding flow.
```

---

## 6. Claim checklist (read before publishing)

Safe to say:

- Apache-2.0, self-hosted, model-agnostic, no vendor SDKs in the core.
- WhatsApp, Messenger, Instagram and TikTok channel bindings.
- Voice notes: STT → agent → TTS, with typed degradation to the Human Inbox.
- Guided bring-your-own Meta app wizard; tokens encrypted with Fernet.
- Plugins: typed manifest, HMAC-SHA256, SSRF guard, capture_only fallback.
- Deploy with Docker Compose, Coolify, Render or Railway.
- Offline profile with Ollama, faster-whisper and Kokoro.
- Demo credentials are public and must be rotated for real deployments.

Do **not** say:

- “Better than <competitor>” or any comparison with numbers you did not measure.
- “Production-ready at any scale”, “unlimited messages/agents”, or uptime/SLA
  claims.
- “Fully offline by default” — offline requires the `--profile local` models.
- “No setup required” — the quickstart needs Docker and a Meta app for WhatsApp.
- Anything about customers, revenue, stars or benchmarks that is not verifiable
  on launch day.

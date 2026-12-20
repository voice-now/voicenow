# Demo video script — Voice Now v1.0.2 (release candidate)

**Primary cut title:** _Voice Now v1.0 — self-hosted WhatsApp agents that hear
voice notes_

**Primary runtime:** 90 seconds (1:30) · **Format:** 16:9 1080p, captions burned
in · **Tone:** calm, technical, no hype

An optional extended cut runs 2:30–3:00; the inserts are at the end of this
file.

Everything below is a recording plan for the **pending `v1.0.2` release
candidate** over published `v1.0.1` (`3e26527`); the `v1.0.0` tag stays at
`2f119ca`. Stick to what the tree actually does:

- **Public state:** the repository is public and tags/GitHub Releases `v1.0.0`
  (`2f119ca`) and `v1.0.1` (`3e26527`) are published. The `v1.0.2` candidate
  in this tree removes the WhatsApp/AI Inbox consent gate and records (with an
  irreversible `0016_drop_consents.sql` upgrade warning) and fixes the
  first-owner signup race; it is unpublished pending owner merge, QA approval
  and Meta E2E. Record only from the final approved commit/tag.
- Built-in web chat and WhatsApp are the active channels. Messenger, Instagram
  and TikTok adapters are present but disabled; live voice calls are not
  implemented.
- Voice notes are transcribed for the agent turn and answered with TTS when
  configured. If STT is unconfigured, audio routes to the Human Inbox
  (`unsupported_media`); a failed STT call hands off (`ai_stt_failed`); a
  missing or failed TTS falls back to a text reply. Transcripts are **not
  persisted or shown in the inbox**, and there is no turn-trace drawer in this
  release.
- `docker compose --profile local up -d` is the zero-key path that starts the
  local LLM, STT and TTS containers. Without `--profile local`
  (`docker compose up -d`), the core stack starts but AI calls need provider
  credentials in `.env`.
- The plugin contract (manifest, signed client, registry) ships in `src/plugins/`
  and `docs/plugins.md`; wiring a plugin into an agent loop is an integration
  step in this release.

Replace `voice-now` with your fork organization if recording from a fork.

---

## Primary 90-second script

### Beats at a glance

| Time | Beat | Screen |
| --- | --- | --- |
| 0:00–0:07 | Problem hook | Unanswered voice note, then terminal cursor |
| 0:07–0:17 | What it is | README architecture diagram + feature strip |
| 0:17–0:37 | Zero-key quickstart | Terminal + health check + `/signup` |
| 0:37–0:54 | Guided Meta wizard | `/setup` → Meta Business portfolio wizard |
| 0:54–1:14 | Voice note round trip | WhatsApp voice note → spoken reply + Human Inbox |
| 1:14–1:23 | Plugin contract + deploy | `docs/plugins.md` manifest, HMAC, deploy guides |
| 1:23–1:30 | Call to action | Repo + Render / Railway / Coolify + Apache-2.0 |

---

### Scene 1 — Problem hook (0:00–0:07)

**Visual:** a phone chat with a voice-note bubble, then a laptop showing an
inbox with no answer. Cut to a terminal cursor. No competitor logos or pricing
claims.

**On-screen text:** `Your customers send voice notes.` → `Can your inbox hear
them?`

**Voiceover:**

> Your customers send voice notes. Can your helpdesk hear them?

**Caption:** _Voice notes deserve a real answer._

---

### Scene 2 — What it is (0:07–0:17)

**Visual:** the README architecture diagram, animated in. Highlight
`WhatsApp → API → Postgres → LLM` and the Human Inbox card. Do not route the
WhatsApp path through Kong: Kong is the Supabase auth/REST gateway.

**On-screen text:** `Apache-2.0` · `Self-hosted` · `WhatsApp + web chat` ·
`Voice notes` · `Human in the loop`

**Voiceover:**

> This is Voice Now: an Apache-2.0, self-hosted agent platform. WhatsApp
> chats, voice notes and a built-in web chat land in one Human Inbox.

**Caption:** _One inbox. WhatsApp, web chat, and voice notes._

---

### Scene 3 — Zero-key quickstart (0:17–0:37)

**Visual:** terminal, large font. Type slowly; cut dead time from image/model
pulls. Pre-pull images and the model before recording.

```bash
git clone https://github.com/voice-now/voicenow.git
cd voicenow
cp .env.example .env
docker compose --profile local up -d

curl -fsS http://127.0.0.1:3000/healthz
docker compose ps
```

Then cut to the browser: open `http://127.0.0.1:3001/signup`, create the first
account, and land on onboarding. On the first run, `ollama-pull` fetches
`llama3.2`; wait for `docker compose logs -f ollama-pull` before recording the
agent turn.

**On-screen text (lower third):** `No cloud account. No API keys. Local demo
credentials included.`

**Voiceover:**

> Start with Docker Compose: clone the repo, copy the environment, and run
> `docker compose --profile local up -d`. It starts Postgres with pgvector,
> Supabase-compatible auth and REST, the API, the dashboard, plus Ollama,
> faster-whisper and Kokoro. No cloud account or API keys. Create the first
> account at `/signup`.

**Caption:** `cp .env.example .env → docker compose --profile local up -d →
/signup`

**Recording notes:** pre-pull images (`docker compose --profile local pull`)
and warm the first turn so the demo is not waiting on a CPU model load. If you
want the leaner stack with your own provider keys, `docker compose up -d` starts
the same core without the local AI containers; do not use that path for the
zero-key demo. The `.env.example` credentials are public demo values and must
be rotated before any real deployment.

---

### Scene 4 — Guided Meta wizard (0:37–0:54)

**Visual:** `/setup` page, **Meta Business portfolio** card. The wizard has
three tabs:

1. **Prepare** — checklist for creating a Business-type Meta app, opening
   **Use cases → Connect with customers through WhatsApp**, copying the App ID
   / App secret, WABA ID and Phone Number ID, and getting a System User token
   with `whatsapp_business_messaging` and `whatsapp_business_management`.
2. **Credentials** — paste App ID, WABA ID, Phone Number ID and Access token
   (masked; encrypted at rest with Fernet) plus the webhook verify token. The
   card shows the callback URL (`<PUBLIC_BASE_URL>/api/meta/webhook`). Click
   **Save credentials**.
3. **Verify** — click **Verify connection**. The backend subscribes the app to
   the WABA (`subscribed_apps`), reads the phone number back from Meta
   (display number, verified name, status, quality and verification details)
   and checks the webhook values, then shows the callback URL and verify token
   to paste into Meta.

**On-screen text:** `Bring your own Meta app` · `No Meta Tech Provider
approval` · `Token encrypted with Fernet`

**Voiceover:**

> At `/setup`, connect your own Meta app: App ID, WABA ID, Phone Number ID and
> System User token. The token is encrypted with Fernet and never returned by
> the API. Verify connection subscribes the app to the WABA and reads the phone
> number back from Meta.

**Caption:** _Your Meta app. Your WABA. Your data._

**Recording notes:** use a demo Meta app; never show a real token or phone
number. Blur any unmasked value that slips in. If recording on localhost, note
that Meta needs a public HTTPS origin; use a demo domain or blur the warning.

---

### Scene 5 — Voice note round trip (0:54–1:14)

**Visual:** split screen. Left: WhatsApp on a phone (or WhatsApp Web) sending a
10–12 second voice note. Right: the dashboard **Human Inbox** thread.

1. Send the voice note from the customer WhatsApp number. WhatsApp shows the
   sent audio bubble.
2. On the backend, STT transcribes it, the agent answers from the knowledge
   base, and TTS synthesizes the reply. The reply arrives in WhatsApp as a
   voice note when TTS is configured; if TTS is unavailable or audio send
   fails, the reply is sent as text.
3. Cut to the dashboard Human Inbox: the conversation is in the queue, the
   agent reply is recorded in the thread, and **Take over** / **Return to AI**
   move ownership between the AI and a teammate. Show the handoff banner and
   the **Handoff** / **Linked request** sections in the conversation details
   pane where available.
4. If time allows, mention the degraded path: with STT unconfigured, the audio
   is routed to the Human Inbox (`unsupported_media`); a failed STT call also
   hands off (`ai_stt_failed`) instead of being guessed at.

Do **not** record or promise a transcript panel, stored transcript or turn
trace: the inbox UI does not render them in this release.
The inbound voice message appears in the thread without transcript text.

**On-screen text:** `STT → agent → TTS` · `Text fallback if TTS/send fails` ·
`Human takeover in one click`

**Voiceover:**

> Then send a voice note. Speech-to-text, the agent turn and text-to-speech
> run in order, and the reply returns as a voice note, with a text fallback.
> Without speech-to-text, the audio goes to the Human Inbox instead of being
> guessed at. Take over in one click.

**Caption:** _Voice in. Voice out. A human whenever you want._

**Recording notes:** send the voice note once before recording so delivery is
instant and the model is warm; cut dead time. Keep phone numbers, contact names
and profile names fictional. Do not paste a real customer's audio.

---

### Scene 6 — Plugin contract and deploy (1:14–1:23)

**Visual:** editor showing `docs/plugins.md` and the booking example manifest.
Highlight the signature header and the fallback JSON.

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

**On-screen text:** `Manifest-driven HTTP plugin contract` ·
`HMAC-SHA256 over timestamp.raw_body` · `±300 s clock skew` · `SSRF-guarded` ·
`capture_only fallback` · `Wiring is an integration step`

**Voiceover:**

> The core ships a plugin contract: typed manifests, HMAC-signed calls, an
> SSRF guard and a `capture_only` fallback. Wiring a plugin is an integration
> step in this release.

**Caption:** _Plugins keep their own release cycle. The agent keeps the
conversation._

**Recording notes:** the manifest above validates against
`PluginManifest` (the tool `parameters` field defaults to `{}`). Do not show
live plugin traffic or claim booking/sales plugins are wired out of the box.
Combine this scene with the end card if the 90-second read runs long.

---

### Scene 7 — Call to action (1:23–1:30)

**Visual:** repository page, then a clean end card.

**End card:**

```
github.com/voice-now/voicenow
Deploy templates: Compose / Render / Railway / Coolify
Apache-2.0 · self-hosted · no vendor lock-in
```

**Voiceover:**

> Deploy with Compose, Render, Railway or Coolify. Voice Now is Apache-2.0.
> Star it, fork it, self-host it.

**Caption:** _Star it, fork it, self-host it._

---

## Full 90-second voiceover script (clean read)

> Your customers send voice notes. Can your helpdesk hear them?
>
> This is Voice Now: an Apache-2.0, self-hosted agent platform. WhatsApp
> chats, voice notes and a built-in web chat land in one Human Inbox.
>
> Start with Docker Compose: clone the repo, copy the environment, and run
> `docker compose --profile local up -d`. It starts Postgres with pgvector,
> Supabase-compatible auth and REST, the API, the dashboard, plus Ollama,
> faster-whisper and Kokoro. No cloud account or API keys. Create the first
> account at `/signup`.
>
> At `/setup`, connect your own Meta app: App ID, WABA ID, Phone Number ID and
> System User token. The token is encrypted with Fernet and never returned by
> the API. Verify connection subscribes the app to the WABA and reads the phone
> number back from Meta.
>
> Then send a voice note. Speech-to-text, the agent turn and text-to-speech
> run in order, and the reply returns as a voice note, with a text fallback.
> Without speech-to-text, the audio goes to the Human Inbox instead of being
> guessed at. Take over in one click.
>
> The core ships a plugin contract: typed manifests, HMAC-signed calls, an
> SSRF guard and a `capture_only` fallback. Wiring a plugin is an integration
> step in this release.
>
> Deploy with Compose, Render, Railway or Coolify. Voice Now is Apache-2.0.
> Star it, fork it, self-host it.

Word count ≈ 216 — at a calm 145–150 words per minute that lands around
1:26–1:29, leaving a beat for screen changes.

---

## Recording checklist (90-second cut)

**Setup**

- [ ] Fresh clone at the release commit, or a fresh machine/VM.
- [ ] `cp .env.example .env`, then pre-pull images and the model; run one warm
      turn before recording so the CPU model is loaded.
- [ ] Seed one tenant, a short FAQ knowledge base and one WhatsApp test binding;
      have one voice note ready to send.
- [ ] Fictional customer name/number only. Rotate or replace all demo values
      that should not appear on camera.
- [ ] Browser at 100% zoom, no extensions, no bookmarks bar, no password-manager
      popups. Terminal 16–18 pt monospace, prompt without usernames or machine
      paths. Notifications off.
- [ ] Record at 1920×1080 or 2560×1440, 30 or 60 fps.

**Recording**

- [ ] Follow the seven beats above; keep the primary cut at 1:30.
- [ ] Record voiceover separately or in one take if comfortable.
- [ ] Burn in captions inside the safe area; no copyrighted music (use a
      licensed/royalty-free bed ducked under the voiceover).
- [ ] Blur any real token, phone number or domain not meant for publication.
- [ ] Do not show or claim transcript persistence, turn traces, disabled
      channels, live calls or live third-party plugins.

**Publishing**

- [ ] Export H.264 MP4, AAC audio, 1080p, plus a 9:16 cutdown (30–45 s) for
      social using scenes 5–6.
- [ ] Upload as unlisted first, review, then publish on launch day.
- [ ] Add chapters at the five beats: problem, quickstart, Meta wizard, voice
      note, plugin contract.
- [ ] Put the repo link in the description and pin a comment with the
      Quickstart command.

---

## Shot list and assets

| # | Shot | Source | Notes |
| --- | --- | --- | --- |
| 1 | Unanswered voice note | phone + inbox mock/record | Fictional contact names. |
| 2 | Architecture diagram | `README.md` | Recreate or screen-capture. |
| 3 | Terminal quickstart | clean shell | `--profile local`; hide history. |
| 4 | Health checks | terminal | `curl` and `docker compose ps`. |
| 5 | Signup + onboarding | `/signup` | Demo business only. |
| 6 | Meta wizard Prepare tab | `/setup` | Checklist only. |
| 7 | Meta wizard Credentials tab | `/setup` | Mask all tokens and IDs. |
| 8 | Meta wizard Verify tab | `/setup` | Show checks passed; no real data. |
| 9 | WhatsApp voice note | test number | 10–12 s of speech. |
| 10 | Spoken reply in WhatsApp | test number | Caption the audio; text fallback noted. |
| 11 | Human Inbox thread + takeover | `/inbox` | Show AI reply and Take over; no transcript claim. |
| 12 | Plugin manifest | `docs/plugins.md` | Highlight HMAC and capture_only. |
| 13 | Deploy end card | graphics | Repo URL + deploy guides. |

**Music:** low-volume neutral electronic bed; duck to −18 dB under voiceover.
**Captions:** 2 lines max, 32–42 characters per line, centered inside the safe
area.
**Export:** H.264, AAC 192 kbps, 1080p; 9:16 cutdown from scenes 5–6.

## Vertical cutdown (30–45 s)

1. Hook: "Your customers send voice notes. Can your helpdesk hear them?" (3 s)
2. Send a voice note and receive a spoken reply (12 s)
3. Human Inbox: AI reply + one-click takeover (8 s)
4. Plugin contract: manifest + HMAC + capture_only fallback (8 s)
5. End card with repo URL and Apache-2.0 (4 s)

---

## Optional extended cut (2:30–3:00)

Use the 90-second script as the spine and add these corrected inserts. Target
runtime 2:45; do not restore the old transcript, turn-trace, four-channel,
four-step-wizard, or competitor-pricing claims.

| Insert after | Added runtime | Content |
| --- | --- | --- |
| Scene 2 | +20 s | README feature strip: shared inbox, voice notes, Meta onboarding, configurable agent, plugins, deployment. Show the architecture path from Meta webhook → API → Postgres → LLM. |
| Scene 3 | +20 s | Show `.env.example` provider variables and the built-in web chat console (`/console`) / embeddable widget (`/webchat-demo.html`). Mention `--profile local` is CPU-friendly; first Ollama turn can take minutes; `LLM_READ_TIMEOUT_S` / turn budgets are configurable. |
| Scene 4 | +15 s | Walk the Prepare checklist bullets in order (Meta app, Use cases → Connect with customers through WhatsApp, WhatsApp Manager IDs, System User token) and explain why `subscribed_apps` matters. |
| Scene 5 | +20 s | Explain the typed degradation path: unconfigured STT → Human Inbox (`unsupported_media`), failed STT → `ai_stt_failed`, unavailable TTS → text reply; show the Settings → Privacy & security AI Inbox reply-scope card rather than claiming a ticket drawer. |
| Scene 6 | +15 s | Show the reference manifests and SSRF rules in `docs/plugins.md`; explain that the client never raises for upstream failures and returns `capture_only` for the integration to capture. Repeat that wiring the manifest into an agent loop is an integration step in this release. |
| Scene 7 | +10 s | Show Render Blueprint, Railway config-as-code and Coolify guide docs; remind viewers that the offline profile is optional and local demo credentials must be rotated. |

Extended voiceover inserts (≈120 words):

> Voice notes are transcribed for the turn, answered by the agent, and spoken
> back when text-to-speech is configured. The transcript is not persisted or
> shown in the inbox in this release, and the audio is not recorded.
>
> The built-in web chat works without a Meta account, so you can try the inbox
> and agent loop before connecting WhatsApp. For a fully offline stack, the
> local profile adds Ollama, faster-whisper and Kokoro on your machine; on CPU,
> the first model load can take a few minutes.
>
> On the plugin side, the core ships the contract, the signed HTTP client and
> the registry. Each plugin is its own service with a typed manifest, HMAC
> signing, an SSRF guard and a `capture_only` fail-safe returned to the
> integration. You decide when and how to wire it into your agent loop.

At ~140–150 words per minute, the combined read lands around 2:30–2:50; trim
inserts if it runs past 3:00.

# Demo video script — Voice Now v1.0

**Title:** _Open-Source Respond.io Alternative: Connect WhatsApp + Local AI
Models in 5 Minutes_

**Runtime:** 2:30–3:00 (target 2:45) · **Format:** 16:9 1080p, captions burned in
· **Tone:** calm, technical, no hype

Everything below is a recording plan, not a claim about production traffic.
Replace `<your-org>` with the final GitHub organization before recording.

---

## Beats at a glance

| Time | Beat | Screen |
| --- | --- | --- |
| 0:00–0:15 | Problem hook | Split screen: crowded inbox vs. terminal |
| 0:15–0:40 | What it is | Architecture diagram + feature strip |
| 0:40–1:10 | Five-minute quickstart | Terminal + health checks |
| 1:10–1:45 | Guided Meta wizard | `/setup` wizard, step by step |
| 1:45–2:25 | Voice note round trip | WhatsApp → STT → LLM → TTS → Human Inbox |
| 2:25–2:50 | Plugin architecture | `docs/plugins.md`, HMAC signing, booking manifest |
| 2:50–3:00 | Call to action | Repo + Deploy button + license |

---

## Scene 1 — Problem hook (0:00–0:15)

**Visual:** fast cuts of a shared inbox with unread voice notes, a pricing page
with per-seat numbers, then a terminal cursor. No real customer data.

**On-screen text:** `Your customers send voice notes.` → `Your helpdesk can't
hear them.` → `And your data leaves the building.`

**Voiceover:**

> Customer conversations are moving to WhatsApp. Half of them arrive as voice
> notes. Most helpdesks transcribe them badly, charge per seat, and keep the
> data. What if the whole stack ran on your own machine?

**Caption:** _Voice notes, WhatsApp, and your data — where does it all go?_

---

## Scene 2 — What it is (0:15–0:40)

**Visual:** the README architecture diagram, animated in. Highlight
`WhatsApp → Kong/API → Postgres → LLM`, then the Human Inbox card.

**On-screen text:** `Apache-2.0` · `Self-hosted` · `WhatsApp / Messenger /
Instagram / TikTok` · `Voice notes end-to-end` · `Human in the loop`

**Voiceover:**

> This is Voice Now: an open-source, self-hosted omnichannel AI agent platform,
> licensed Apache-2.0. WhatsApp, Messenger, Instagram and TikTok in one inbox.
> Voice notes go through speech-to-text, the agent, and text-to-speech. And a
> human can take over at any point.

**Caption:** _One inbox. Four channels. Voice notes included._

---

## Scene 3 — Five-minute quickstart (0:40–1:10)

**Visual:** terminal, large font. Type slowly; cut dead time.

```bash
git clone https://github.com/<your-org>/voicenow.git
cd voicenow
cp .env.example .env
docker compose up -d

curl -fsS http://127.0.0.1:3000/healthz
docker compose ps
```

Then cut to the browser: `http://127.0.0.1:3001/signup`, create an account, land
on onboarding.

**On-screen text (lower third):** `No Supabase account. No API keys. Local demo
credentials included.`

**Voiceover:**

> Clone the repo, copy the example environment, and start the stack. It
> brings up Postgres with pgvector, Supabase-compatible auth and REST, the API,
> and this dashboard. No cloud account and no API keys — the demo credentials
> in the repo are enough to boot it. Health checks turn green, and you create
> the first account at `/signup`.

**Caption:** `git clone → docker compose up -d → /signup`

**Recording notes:** pre-pull images so the `up` step is under 20 seconds of
screen time; speed-ramp the pull if needed. Show `docker compose ps` with all
services healthy.

---

## Scene 4 — Guided Meta Business portfolio wizard (1:10–1:45)

**Visual:** `/setup` page. Scroll to the **Connect your Meta Business
portfolio** card. Click through:

1. **Prepare** — the checklist for creating a Meta app, adding WhatsApp, and
   creating a System User with `whatsapp_business_messaging` and
   `whatsapp_business_management`.
2. **Credentials** — paste App ID, WABA ID, Phone Number ID, Webhook Verify
   Token and the System User access token. Show that the token field is masked
   and mention it is encrypted at rest.
3. **Expose the webhook** — the wizard prints
   `https://<your-public-origin>/api/meta/webhook`.
4. **Verify** — the wizard calls the Graph API and shows the phone profile.

**On-screen text:** `Bring your own Meta app` · `No Tech Provider approval` ·
`Token encrypted with Fernet`

**Voiceover:**

> Connecting WhatsApp normally means a partner program and a review queue.
> Voice Now flips that: bring your own Meta app. The wizard walks through the
> System User token, the WABA and phone number IDs, and the webhook. Paste the
> callback URL into Meta, verify, and the wizard checks the phone profile live
> through the Graph API. The access token is encrypted with Fernet and never
> returned by the API.

**Caption:** _Your Meta app. Your WABA. Your data._

**Recording notes:** use a demo Meta app; never show a real token. Blur the last
four characters if the mask leaves them visible.

---

## Scene 5 — Voice note round trip (1:45–2:25)

**Visual:** split screen. Left: WhatsApp on a phone (or the WhatsApp Web test
number) sending a 12-second voice note. Right: the dashboard **Human Inbox**.

1. The voice note arrives as an audio bubble.
2. The inbox shows the transcript: “Hi, can I move my appointment to Friday
   afternoon?”
3. The agent reply appears with the answer from the knowledge base.
4. A voice note reply is generated (TTS) and sent back.
5. Cut to the ticket drawer: handoff to a human, consent evidence, and the
   full turn trace.

**On-screen text:** `STT → agent → TTS` · `Transcript stored` · `Human takeover
in one click`

**Voiceover:**

> Here is the part most helpdesks skip. A customer sends a voice note. The API
> transcribes it, the agent answers using the knowledge base, and the reply
> comes back as text and as a voice note. Every step lands in the Human Inbox:
> transcript, agent trace, and the option to take over. If speech-to-text is
> not configured, the audio is routed to a human instead of being guessed at —
> typed degradation, not silent failure.

**Caption:** _Voice in. Voice out. A human whenever you want._

**Recording notes:** send the voice note before recording so the delivery is
instant; cut the wait. Keep the phone number and profile name fictional.

---

## Scene 6 — Plugin architecture (2:25–2:50)

**Visual:** editor showing `docs/plugins.md` and the booking manifest from the
README. Highlight the signature header and the fallback JSON.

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

**On-screen text:** `HMAC-SHA256 over timestamp.raw_body` · `300 s clock skew`
· `SSRF-guarded` · `capture_only fallback`

**Voiceover:**

> Booking and sales are not baked into the core. They are HTTP plugins with a
> typed manifest and an HMAC-SHA256 signature over the timestamp and raw body.
> Calls are SSRF-guarded, timeouts are enforced, and a failing plugin never
> breaks a conversation: it returns a `capture_only` fallback, so the request
> is captured in the inbox instead. And if you want everything offline, add the
> local profile: Ollama, faster-whisper and Kokoro, all on your machine.

**Caption:** _Plugins keep their own release cycle. The agent keeps the
conversation._

---

## Scene 7 — Call to action (2:50–3:00)

**Visual:** repository page, then a clean end card.

**End card:**

```
github.com/<your-org>/voicenow
Deploy: Render / Railway / Coolify
Apache-2.0 · self-hosted · no vendor lock-in
```

**Voiceover:**

> Voice Now is Apache-2.0. Star the repo, deploy it with one click on Render,
> Railway or Coolify, or run it entirely offline. Links are in the description.

**Caption:** _Star it, fork it, self-host it._

---

## Full voiceover script (for a clean read)

> Customer conversations are moving to WhatsApp. Half of them arrive as voice
> notes. Most helpdesks transcribe them badly, charge per seat, and keep the
> data. What if the whole stack ran on your own machine?
>
> This is Voice Now: an open-source, self-hosted omnichannel AI agent platform,
> licensed Apache-2.0. WhatsApp, Messenger, Instagram and TikTok in one inbox.
> Voice notes go through speech-to-text, the agent, and text-to-speech. And a
> human can take over at any point.
>
> Clone the repo, copy the example environment, and start the stack. It
> brings up Postgres with pgvector, Supabase-compatible auth and REST, the API,
> and this dashboard. No cloud account and no API keys — the demo credentials
> in the repo are enough to boot it. Health checks turn green, and you create
> the first account at `/signup`.
>
> Connecting WhatsApp normally means a partner program and a review queue.
> Voice Now flips that: bring your own Meta app. The wizard walks through the
> System User token, the WABA and phone number IDs, and the webhook. Paste the
> callback URL into Meta, verify, and the wizard checks the phone profile live
> through the Graph API. The access token is encrypted with Fernet and never
> returned by the API.
>
> Here is the part most helpdesks skip. A customer sends a voice note. The API
> transcribes it, the agent answers using the knowledge base, and the reply
> comes back as text and as a voice note. Every step lands in the Human Inbox:
> transcript, agent trace, and the option to take over. If speech-to-text is
> not configured, the audio is routed to a human instead of being guessed at —
> typed degradation, not silent failure.
>
> Booking and sales are not baked into the core. They are HTTP plugins with a
> typed manifest and an HMAC-SHA256 signature over the timestamp and raw body.
> Calls are SSRF-guarded, timeouts are enforced, and a failing plugin never
> breaks a conversation: it returns a `capture_only` fallback, so the request
> is captured in the inbox instead. And if you want everything offline, add the
> local profile: Ollama, faster-whisper and Kokoro, all on your machine.
>
> Voice Now is Apache-2.0. Star the repo, deploy it with one click on Render,
> Railway or Coolify, or run it entirely offline. Links are in the description.

Word count ≈ 355 — at a calm 135–145 words per minute that lands around
2:30–2:40, leaving room for pauses on screen changes.

---

## Shot list and assets

| # | Shot | Source | Notes |
| --- | --- | --- | --- |
| 1 | Inbox with unread voice notes | dashboard `/inbox` | Fictional contact names. |
| 2 | Pricing page b-roll | generic, licensed | Avoid competitor logos. |
| 3 | Architecture diagram | `README.md` | Recreate in Figma or screen-capture. |
| 4 | Terminal quickstart | clean shell | Hide history; large font. |
| 5 | Health checks | terminal | `curl` and `docker compose ps`. |
| 6 | Signup + onboarding | `/signup` | Use a demo business. |
| 7 | Meta wizard four steps | `/setup` | Mask all tokens. |
| 8 | WhatsApp voice note | test number | 10–15 s of speech. |
| 9 | Transcript + agent reply | `/inbox` | Show the turn trace. |
| 10 | Voice note reply | WhatsApp | Caption the audio. |
| 11 | Handoff to human | ticket drawer | One click. |
| 12 | Plugin manifest | `docs/plugins.md` | Highlight HMAC. |
| 13 | Offline profile | terminal | `docker compose --profile local up -d`. |
| 14 | End card | graphics | Repo URL + deploy links. |

**Music:** low-volume, neutral electronic bed; duck to −18 dB under voiceover.
**Captions:** 2 lines max, 32–42 characters per line, centered inside the safe
area.
**Export:** H.264, AAC 192 kbps, 1080p, plus a 9:16 cutdown (30–45 s) using
scenes 5 and 6 for social.

## Vertical cutdown (optional, 30–45 s)

1. Hook: “Your helpdesk can't hear voice notes.” (3 s)
2. Voice note arrives + transcript appears (10 s)
3. Agent reply becomes a voice note (8 s)
4. Human takeover (5 s)
5. End card with repo URL (4 s)

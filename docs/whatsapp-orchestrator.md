# WhatsApp orchestrator

The unified WhatsApp orchestrator (`src/orchestrator/whatsapp.py`) answers
WhatsApp chat and voice notes without a third-party voice-agent platform. Since
Decision 3A, `auto` is the default mode: it handles replies whenever an LLM
provider is configured and falls back cleanly to `src/pipeline/turn.py` when a
tenant profile is unavailable.

## Choosing the reply path

`AGENT_ORCHESTRATOR` selects what answers chat messages:

| Value | Behaviour |
| --- | --- |
| `auto` (default) | Use `src/orchestrator/whatsapp.py` when an LLM provider is configured, with fallback to `src/pipeline/turn.py` if the tenant profile is unavailable |
| `standalone` | Always use `src/orchestrator/whatsapp.py` (fails closed on missing tenant profile) |
| `pipeline` (also for unknown values) | This repository's legacy minimal turn pipeline (`src/pipeline/turn.py`) |
| `elevenlabs` | Alias for `pipeline`, kept so an existing `.env` keeps working |

A replier registered explicitly through `src.meta_voice.register_replier` always
wins. The runtime gates (channel binding, consent, opt-out, staff mode, service
window and usage ledger) are unchanged.

## One turn

1. A voice note is downloaded through the WhatsApp adapter and transcribed with
   the configured STT provider. A typed failure (`unsupported_media`,
   `media_unavailable`, `stt_failed`, `stt_empty`) hands the chat to staff.
2. The tenant profile is loaded from `public.tenants` (`name`, `vertical`,
   `agent_config`). An unreadable profile fails closed (`profile_unavailable`).
3. The published Flow is evaluated:
   - `ask` and `link` are answered deterministically, without an LLM;
   - `capture` records a ticket and hands the chat to staff after the reply;
   - `handoff` tells the customer and hands the chat to staff.
4. Otherwise the LLM answers with at most three tool rounds
   (`search_business_info`, `create_ticket`, `escalate`). Tenant, call key and
   vertical are always pinned by the server; model-supplied values for them are
   discarded. A successful write tool hands the chat to staff after the reply.
5. For an inbound voice note, the reply is synthesized back to an Opus voice
   note when TTS is available and the text contains no link. TTS or audio
   delivery failures fall back to text.

## Turn budget and replay guard

One turn is limited to 20 seconds for text and 40 seconds for a voice note;
going over the limit returns `orchestrator_timeout` and hands the chat to
staff. After staff hand the conversation back to AI, the Flow only replays
messages after the latest mode-change marker, so an already-captured request is
not recorded twice. The model still sees the full history as context.

## Media endpoints

`src/channels/whatsapp_meta.py` gained:

- `download_media()` — `GET /{media_id}` resolves a temporary URL, then the
  bytes are fetched with the same token. The URL must be HTTPS on an allowlisted
  Meta host; the Graph token is never sent anywhere else. Size is capped at
  16 MB and malformed ids are rejected before any request.
- `send_audio()` — validates audio bytes, size and MIME before touching the
  network, uploads multipart to `/{phone_id}/media`, then sends
  `type=audio` with the returned media id. A failed audio send falls back to a
  text reply so the customer always gets an answer.

Supported audio MIME types are `audio/aac`, `audio/amr`, `audio/mpeg`,
`audio/mp4` and `audio/ogg`. **TODO(verify):** neither Graph media endpoint has
been probed on a staging number; treat the payload shapes as unverified.

## Configuration

```text
AGENT_ORCHESTRATOR=standalone
LLM_BASE_URL=...            # required for any reply
STT_BASE_URL=...            # required for inbound voice notes
TTS_BASE_URL=...            # optional; without it replies stay text
```

No new secrets are introduced: the orchestrator uses the same provider,
WhatsApp and tenant configuration as the rest of the core.

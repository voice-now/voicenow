#!/usr/bin/env python3
"""Print a stable JSON lock of what the Meta webhook handler does with fixed payloads.

Usage::

    python scripts/slice5e_webhook_ingest_fixture.py [output.json]

Each case is POSTed through the real route handler (``/api/meta/webhook``) with a
real HMAC over the fixture body, and every effect is recorded instead of
performed: Human Inbox calls, provider (``meta_voice``) calls, adapter sends,
usage-ledger charges, gate decisions and the pending/sync notes. A malformed
signature must be rejected before any of them run.

Transport is faked end to end (routes, inbox, provider, ledger), so the lock
works with no database, no provider key and no network. Two runs — before and
after the split — must print identical JSON.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TENANT_ID = "11111111-1111-1111-1111-111111111111"
WABA_ID = "222222222222222"
PHONE_ID = "333333333333333"
APP_SECRET = "fixture-webhook-app-secret"
SENDER = "6281122233344"
INBOUND_AT = "1767322800"  # 2026-01-02T03:00:00Z, fixed so the lock cannot drift
AUDIO = b"OggS-fixture-inbound-voice-note"


class Recorder:
    """Records every side effect the handler attempts, per case."""

    def __init__(self) -> None:
        self.state: dict = {}

    def reset(self) -> None:
        # Clear in place: the installed fakes close over this exact dict.
        self.state.clear()
        self.state.update({
            "inbox": {
                "record_inbound": [],
                "record_ai_reply": [],
                "handoff": [],
                "mark_receipt": [],
                "ai_allowed": 0,
                "has_ai_reply": 0,
                "last_inbound_at": 0,
            },
            "provider": {"reply_to_message": []},
            "adapter": {"send_text": [], "send_audio": []},
            "ledger": [],
            "gate": [],
            "notes": [],
            "booking": {"booking_reply": [], "receipt": []},
        })

    def snapshot(self) -> dict:
        return json.loads(json.dumps(self.state, sort_keys=True, default=str))


def _media_record(media) -> list[dict]:
    rows = []
    for item in media:
        # ``_store_inbound`` maps MediaRef to a dict before calling the inbox.
        if isinstance(item, dict):
            rows.append({key: item.get(key) for key in ("kind", "mime_type", "provider_id", "caption")})
        else:
            rows.append(
                {
                    "kind": item.kind,
                    "mime_type": item.mime_type,
                    "provider_id": item.provider_id,
                    "caption": item.caption,
                }
            )
    return rows


def _install(recorder: Recorder) -> dict:
    """Install the fakes and return the originals so the caller can restore."""
    from src import booking_inbox, booking_notifications, inbox_wa, meta_events, meta_runtime, meta_voice
    from src.channels import gate
    from src.channels.base import ChannelSendResult
    from src.channels.gate import GateDecision
    from src.contracts.d24 import UsageState
    from src.control_plane import usage_limits as ledger
    from src.providers.base import AgentReply, AudioClip

    state = recorder.state
    usage = UsageState(
        tenant_id=TENANT_ID,
        balance=1500,
        limit_units=1500,
        used_units=0,
        concurrency_active=0,
        concurrency_cap=2,
    )

    def record_inbound(tenant, *, event_id, sender, text, occurred_at=None, media=(), channel="whatsapp"):
        state["inbox"]["record_inbound"].append(
            {
                "tenant": tenant,
                "event_id": event_id,
                "sender": sender,
                "text": text,
                "media": _media_record(media),
                "channel": channel,
            }
        )
        return inbox_wa.InboundRecord(
            stored=True, duplicate=False, motif="stored", mode="ai", generation=0, opted_out=False
        )

    def record_ai_reply(
        tenant,
        *,
        conversation,
        text,
        inbound_event_id,
        provider_message_id,
        status="sent",
        provider_error=None,
        channel="whatsapp",
        booking_offer=None,
    ):
        state["inbox"]["record_ai_reply"].append(
            {
                "tenant": tenant,
                "conversation": conversation,
                "text": text,
                "inbound_event_id": inbound_event_id,
                "provider_message_id": provider_message_id,
                "status": status,
                "provider_error": provider_error,
                "channel": channel,
                "booking_offer": booking_offer,
            }
        )
        return {"id": "inbox-row-fixture"}

    def ai_allowed(tenant, conversation, **kwargs):
        state["inbox"]["ai_allowed"] += 1
        return {"allowed": True, "reason": "ok", "window_open": True}

    def has_ai_reply(tenant, event_id, **kwargs):
        state["inbox"]["has_ai_reply"] += 1
        return False

    def last_inbound_at(tenant, conversation, **kwargs):
        state["inbox"]["last_inbound_at"] += 1
        return datetime(2026, 1, 2, 3, 0, 0, tzinfo=timezone.utc)

    def handoff(tenant, conversation, reason, **kwargs):
        state["inbox"]["handoff"].append(
            {"tenant": tenant, "conversation": conversation, "reason": reason}
        )

    def mark_receipt(tenant, provider_id, status):
        state["inbox"]["mark_receipt"].append(
            {"tenant": tenant, "provider_id": provider_id, "status": status}
        )
        return 1

    async def reply_to_message(tenant, event):
        audio_only = bool(event.media) and not event.has_text
        state["provider"]["reply_to_message"].append(
            {
                "tenant": tenant,
                "event_id": event.event_id,
                "kind": event.kind,
                "channel": event.channel,
                "text": event.text,
                "has_text": event.has_text,
                "media_kinds": [item.kind for item in event.media],
            }
        )
        if audio_only:
            return AgentReply(
                True,
                text="Halo, ini balasan suara.",
                conversation_id="conv-fixture",
                audio=AudioClip(data=AUDIO, mime="audio/ogg; codecs=opus"),
            )
        return AgentReply(True, text="Halo, ada yang bisa dibantu?", conversation_id="conv-fixture")

    class FakeAdapter:
        def __init__(self, kind: str) -> None:
            self.kind = kind

        async def send_text(self, binding, to, text, *, last_inbound_at=None, idempotency_key=None):
            state["adapter"]["send_text"].append(
                {
                    "binding": dict(binding),
                    "to": to,
                    "text": text,
                    "last_inbound_at": _iso(last_inbound_at),
                    "idempotency_key": idempotency_key,
                }
            )
            return ChannelSendResult.sent("wamid.FIXTURE.OUT")

        async def send_audio(
            self,
            binding,
            to,
            audio,
            *,
            mime_type="audio/ogg",
            voice_note=True,
            last_inbound_at=None,
            idempotency_key=None,
        ):
            state["adapter"]["send_audio"].append(
                {
                    "binding": dict(binding),
                    "to": to,
                    "audio_size": len(audio),
                    "audio_sha256": hashlib.sha256(bytes(audio)).hexdigest(),
                    "mime_type": mime_type,
                    "voice_note": voice_note,
                    "last_inbound_at": _iso(last_inbound_at),
                    "idempotency_key": idempotency_key,
                }
            )
            return ChannelSendResult.sent("wamid.FIXTURE.AUDIO")

    adapter = FakeAdapter("whatsapp")

    def preflight(tenant, call_id, **kwargs):
        state["gate"].append({"tenant": tenant, "call_id": call_id, "channel": kwargs.get("channel")})
        return GateDecision(True, "ok", usage, channel=kwargs.get("channel") or "whatsapp", alerts=())

    def record_chat_reply(tenant, reply_ref, *, metadata=None, occurred_at=None):
        state["ledger"].append({"tenant": tenant, "reply_ref": reply_ref, "metadata": metadata})
        return {"units": 1}

    def note_sync(tenant, *, kind, key, payload):
        state["notes"].append({"tenant": tenant, "kind": kind, "key": key, "payload": payload})

    def booking_reply_fake(tenant, conversation, event):
        state["booking"]["booking_reply"].append(
            {"tenant": tenant, "conversation": conversation, "event_id": event.event_id}
        )
        return None

    def receipt(tenant, provider_id, callback, status):
        state["booking"]["receipt"].append(
            {"tenant": tenant, "provider_id": provider_id, "callback": callback, "status": status}
        )

    patch = {
        (inbox_wa, "record_inbound"): record_inbound,
        (inbox_wa, "record_ai_reply"): record_ai_reply,
        (inbox_wa, "ai_allowed"): ai_allowed,
        (inbox_wa, "has_ai_reply"): has_ai_reply,
        (inbox_wa, "last_inbound_at"): last_inbound_at,
        (inbox_wa, "handoff"): handoff,
        (inbox_wa, "mark_receipt"): mark_receipt,
        (meta_voice, "reply_to_message"): reply_to_message,
        (meta_runtime, "_binding"): lambda tenant, *args: {
            "tenant_id": TENANT_ID,
            "phone_number_id": PHONE_ID,
            "waba_id": WABA_ID,
            "access_token": "fixture-token",
            "mode": "standard",
        },
        (meta_runtime, "get_adapter"): lambda kind: adapter,
        (meta_runtime, "_chat_access_denial"): lambda tenant, channel="whatsapp": None,
        (meta_runtime, "_stt_available"): lambda: True,
        (gate, "preflight"): preflight,
        (ledger, "record_chat_reply"): record_chat_reply,
        (meta_events, "_tenant_for"): lambda waba, phone: TENANT_ID,
        (meta_events, "_note_sync"): note_sync,
        (meta_events, "query"): lambda sql: TENANT_ID,
        (booking_notifications, "receipt"): receipt,
        (booking_inbox, "booking_reply"): booking_reply_fake,
    }
    originals = {}
    for (module, name), replacement in patch.items():
        originals[(module, name)] = getattr(module, name)
        setattr(module, name, replacement)
    return originals


def _restore(originals: dict) -> None:
    for (module, name), value in originals.items():
        setattr(module, name, value)


def _iso(value):
    return value.isoformat() if isinstance(value, datetime) else value


def _envelope(field: str, value: dict) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": WABA_ID, "changes": [{"field": field, "value": value}]}],
    }


def _metadata() -> dict:
    return {"display_phone_number": "+62 812 0000 1111", "phone_number_id": PHONE_ID}


def _cases() -> list[tuple[str, dict, str | None]]:
    inbound = {
        "messaging_product": "whatsapp",
        "metadata": _metadata(),
        "contacts": [{"profile": {"name": "Fixture Customer"}, "wa_id": SENDER}],
        "messages": [
            {
                "from": SENDER,
                "id": "wamid.FIXTURE.IN.TEXT",
                "timestamp": INBOUND_AT,
                "type": "text",
                "text": {"body": "Halo, saya mau pesan"},
            }
        ],
    }
    media = {
        "messaging_product": "whatsapp",
        "metadata": _metadata(),
        "contacts": [{"profile": {"name": "Fixture Customer"}, "wa_id": SENDER}],
        "messages": [
            {
                "from": SENDER,
                "id": "wamid.FIXTURE.IN.AUDIO",
                "timestamp": INBOUND_AT,
                "type": "audio",
                "audio": {"id": "987654321098765", "mime_type": "audio/ogg; codecs=opus"},
            }
        ],
    }
    status = {
        "messaging_product": "whatsapp",
        "metadata": _metadata(),
        "statuses": [
            {
                "id": "wamid.FIXTURE.OUT.TEXT",
                "recipient_id": SENDER,
                "status": "delivered",
                "timestamp": INBOUND_AT,
                "biz_opaque_callback_data": "fixture-callback",
            }
        ],
    }
    declined_history = {
        "messaging_product": "whatsapp",
        "metadata": _metadata(),
        "history": [
            {
                "metadata": _metadata(),
                "errors": [{"code": 2593109, "message": "customer declined history"}],
            }
        ],
    }
    account_update = {
        "messaging_product": "whatsapp",
        "metadata": _metadata(),
        "waba_id": WABA_ID,
        "event": "PARTNER_REMOVED",
    }
    return [
        ("inbound_text", _envelope("messages", inbound), "valid"),
        ("inbound_media", _envelope("messages", media), "valid"),
        ("status_update", _envelope("messages", status), "valid"),
        ("malformed_signature", _envelope("messages", inbound), "invalid"),
        ("history_declined", _envelope("history", declined_history), "valid"),
        ("account_update", _envelope("account_update", account_update), "valid"),
    ]


def _sign(body: bytes) -> str:
    return "sha256=" + hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()


def build() -> dict:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import src.unified_server_meta_routes as routes

    os.environ["META_APP_SECRET"] = APP_SECRET
    os.environ["META_WEBHOOK_VERIFY_TOKEN"] = "fixture-env-verify-token"
    os.environ["PUBLIC_BASE_URL"] = "https://voice.fixture.invalid"

    recorder = Recorder()
    recorder.reset()
    originals = _install(recorder)
    original_tenant_lookup = routes.meta_channel.tenant_for_phone_number_id
    routes.meta_channel.tenant_for_phone_number_id = lambda phone: TENANT_ID
    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    cases = []
    try:
        for name, payload, signature in _cases():
            recorder.reset()
            body = json.dumps(payload, ensure_ascii=True).encode()
            headers = {
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign(body) if signature == "valid" else "sha256=" + "0" * 64,
            }
            response = client.post("/api/meta/webhook", content=body, headers=headers)
            try:
                response_body = response.json()
            except ValueError:
                response_body = {"text": response.text}
            cases.append(
                {
                    "case": name,
                    "signature": signature,
                    "status": response.status_code,
                    "body": response_body,
                    "effects": recorder.snapshot(),
                }
            )
    finally:
        routes.meta_channel.tenant_for_phone_number_id = original_tenant_lookup
        _restore(originals)
    return {
        "route": "POST /api/meta/webhook",
        "inbound_at": INBOUND_AT,
        "cases": cases,
    }


def main(argv: list[str]) -> int:
    payload = build()
    text = json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True)
    if len(argv) > 1:
        Path(argv[1]).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

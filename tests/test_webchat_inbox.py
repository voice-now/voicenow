"""Web chat uses the same Human Inbox storage and staff takeover path."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from src import inbox_wa, meta_runtime, webchat
from src.channels.base import ChannelSendResult

TENANT = "11111111-1111-1111-1111-111111111111"
CONVERSATION = "test-site:" + "c" * 20


@pytest.fixture(autouse=True)
def _config(monkeypatch):
    monkeypatch.setenv("WEBCHAT_SITE_KEY", "test-site")
    monkeypatch.setenv("WEBCHAT_ALLOWED_ORIGINS", "https://shop.example")
    webchat.BROKER.reset()
    yield
    webchat.BROKER.reset()


def test_record_inbound_stores_the_webchat_channel(monkeypatch):
    captured: dict[str, str] = {}

    def fake_json(sql, default):
        captured["sql"] = sql
        return {"mode": "ai", "generation": 0, "opted_out": False, "stored": True}

    monkeypatch.setattr(inbox_wa, "_json", fake_json)
    record = inbox_wa.record_inbound(
        TENANT,
        event_id="test-site:msg-1",
        sender=CONVERSATION,
        text="hello",
        channel="webchat",
    )
    assert record.stored is True
    # The channel literal is bound through the hex literal helper.
    assert "webchat".encode().hex() in captured["sql"]
    assert "customer" in captured["sql"]


def _thread(monkeypatch, *, hours_ago: float = 48.0, **overrides):
    base = {
        "conversation_id": CONVERSATION,
        "mode": "ai",
        "generation": 1,
        "ai_disabled": False,
        "opted_out": False,
        "last_inbound_at": (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat(),
    }
    base.update(overrides)
    monkeypatch.setattr(inbox_wa, "thread", lambda tenant, conversation, **kwargs: base)


def test_webchat_has_no_provider_service_window(monkeypatch):
    _thread(monkeypatch, hours_ago=48)
    web = inbox_wa.ai_allowed(TENANT, CONVERSATION, channel="webchat")
    whatsapp = inbox_wa.ai_allowed(TENANT, CONVERSATION, channel="whatsapp")
    assert web["allowed"] is True and web["window_open"] is True
    # WhatsApp keeps its 24-hour rule; the same old thread is closed there.
    assert whatsapp["allowed"] is False and whatsapp["reason"] == "window_closed"


def test_staff_reply_on_webchat_goes_through_the_webchat_adapter(monkeypatch):
    _thread(monkeypatch, hours_ago=1)
    sent: list[dict] = []
    recorded: list[dict] = []
    monkeypatch.setattr(inbox_wa, "_existing_outbound", lambda *a, **k: None)
    monkeypatch.setattr(
        inbox_wa,
        "record_outbound",
        lambda tenant, **kwargs: recorded.append(kwargs) or {"id": "msg-1", "created_at": None},
    )
    monkeypatch.setattr(
        webchat, "binding_for_tenant", lambda tenant: {"tenant_id": tenant, "external_id": "test-site"}
    )

    import src.channels.webchat as webchat_adapter

    async def fake_send(binding, to, text, *, last_inbound_at=None, idempotency_key=None):
        sent.append({"binding": dict(binding), "to": to, "text": text, "key": idempotency_key})
        return ChannelSendResult.sent("web-7")

    monkeypatch.setattr(webchat_adapter, "send_text", fake_send)
    result = asyncio.run(
        inbox_wa.send_staff_reply(
            TENANT,
            CONVERSATION,
            "Hi, this is the team.",
            actor_id="owner-1",
            idempotency_key="staff-1",
            channel="webchat",
        )
    )
    assert result["ok"] is True and result["status"] == "sent"
    assert sent[0]["binding"]["sender"] == "human"
    assert sent[0]["to"] == CONVERSATION
    assert recorded[0]["channel"] == "webchat"
    assert recorded[0]["sender"] == "staff"


def test_webchat_readiness_uses_the_site_config(monkeypatch):
    monkeypatch.setattr(webchat, "channel_ready", lambda tenant: (True, "ready"))
    assert inbox_wa.readiness(TENANT, channel="webchat") == (True, "ready")

    monkeypatch.setattr(webchat, "channel_ready", lambda tenant: (False, "channel_unbound"))
    assert inbox_wa.readiness(TENANT, channel="webchat") == (False, "channel_unbound")


def test_meta_runtime_conversation_is_site_scoped_for_webchat():
    assert meta_runtime.conversation_for(CONVERSATION, channel="webchat") == CONVERSATION
    # WhatsApp keeps its legacy mapping.
    assert meta_runtime.conversation_for("+62 811-2223-3344") == "6281122233344"
    assert meta_runtime.conversation_for("opaque") == "meta:opaque"


def test_meta_runtime_binding_comes_from_the_site(monkeypatch):
    monkeypatch.setattr(
        webchat, "binding_for_tenant", lambda tenant: {"tenant_id": tenant, "external_id": "test-site"}
    )
    binding = meta_runtime._binding(TENANT, "webchat")  # noqa: SLF001 - contract under test
    assert binding["external_id"] == "test-site"
    assert meta_runtime._binding_issue(binding, "test-site") is None  # noqa: SLF001
    assert meta_runtime._binding_issue(binding, "other-site") == "channel_changed"  # noqa: SLF001


def test_blocked_delivery_publishes_and_persists(monkeypatch):
    recorded: list[dict] = []
    monkeypatch.setattr(
        inbox_wa,
        "record_outbound",
        lambda tenant, **kwargs: recorded.append(kwargs) or {"id": "msg-1", "created_at": None},
    )
    webchat.deliver_blocked(TENANT, CONVERSATION, "test-site:msg-1", "ai_paused_usage_limit")
    buffered = list(webchat.BROKER._buffers[CONVERSATION])  # noqa: SLF001 - test read
    assert buffered[0]["text"] == webchat.NEUTRAL_REPLY
    assert buffered[0]["status"] == "blocked"
    assert recorded[0]["status"] == "blocked"
    assert recorded[0]["provider_error"] == "ai_paused_usage_limit"
    assert recorded[0]["channel"] == "webchat"

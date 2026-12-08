"""Web chat adapter: origin verification, event shape, SSE delivery."""

from __future__ import annotations

import asyncio
import json

import pytest

from src.channels import registry, webchat as adapter_mod
from src.channels.webchat import ADAPTER, WebchatAdapter

TENANT = "11111111-1111-1111-1111-111111111111"
ORIGIN = "https://shop.example"
SESSION = "a" * 20
MESSAGE_ID = "msg-00000001"


@pytest.fixture(autouse=True)
def _config(monkeypatch):
    monkeypatch.setenv("WEBCHAT_SITE_KEY", "test-site")
    monkeypatch.setenv("WEBCHAT_ALLOWED_ORIGINS", ORIGIN)
    from src import webchat

    webchat.BROKER.reset()
    webchat.reset_rate_limits()
    yield
    webchat.BROKER.reset()


def _payload(**overrides):
    payload = {
        "site_key": "test-site",
        "session_id": SESSION,
        "message_id": MESSAGE_ID,
        "text": "Do you have a table for two?",
    }
    payload.update(overrides)
    return payload


def test_adapter_is_active_and_in_the_catalog():
    rows = {row["kind"]: row for row in registry.channel_catalog()}
    assert rows["webchat"]["active"] is True
    assert rows["webchat"]["voice"] is False
    assert registry.get_adapter("webchat").kind == "webchat"


def test_parse_produces_the_shared_inbound_event_shape():
    parsed = ADAPTER.parse(_payload(), tenant_id=TENANT)
    assert parsed.events
    event = parsed.events[0]
    assert event.channel == "webchat"
    assert event.kind == "message"
    assert event.tenant_id == TENANT
    assert event.event_id == "test-site:" + MESSAGE_ID  # site-scoped idempotency key
    assert event.sender == "test-site:" + SESSION
    assert event.recipient == "test-site"
    assert event.text == "Do you have a table for two?"
    assert event.provider_thread_id == event.sender


def test_parse_caps_text_and_rejects_empty_or_malformed_sessions():
    parsed = ADAPTER.parse(_payload(text="x" * 5000), tenant_id=TENANT)
    assert len(parsed.events[0].text or "") == adapter_mod.MAX_TEXT_CHARS

    assert not ADAPTER.parse(_payload(text="   "), tenant_id=TENANT).events
    assert not ADAPTER.parse(_payload(session_id="short"), tenant_id=TENANT).events
    assert not ADAPTER.parse(_payload(message_id="x"), tenant_id=TENANT).events
    assert not ADAPTER.parse(_payload(site_key="bad key!"), tenant_id=TENANT).events


def test_parse_accepts_an_optional_attachment():
    parsed = ADAPTER.parse(
        _payload(
            text=None,
            attachment={"kind": "image", "mime_type": "image/png", "caption": "the menu"},
        ),
        tenant_id=TENANT,
    )
    event = parsed.events[0]
    assert event.text == "the menu"
    assert event.media[0].kind == "image"
    assert event.media[0].mime_type == "image/png"


def test_verify_signature_fails_closed():
    raw = json.dumps(_payload()).encode()
    assert ADAPTER.verify_signature({"Origin": ORIGIN}, raw) is True
    assert ADAPTER.verify_signature({"origin": ORIGIN}, raw) is True
    assert ADAPTER.verify_signature({"Origin": "https://evil.example"}, raw) is False
    assert ADAPTER.verify_signature({}, raw) is False
    assert ADAPTER.verify_signature({"Origin": ORIGIN}, b"not json") is False
    assert ADAPTER.verify_signature({"Origin": ORIGIN}, b"") is False
    unknown = json.dumps(_payload(site_key="other-site")).encode()
    assert ADAPTER.verify_signature({"Origin": ORIGIN}, unknown) is False


def test_verify_signature_accepts_a_referer_for_same_origin_gets():
    raw = json.dumps(_payload()).encode()
    assert ADAPTER.verify_signature(
        {"Referer": ORIGIN + "/pricing?x=1"}, raw
    ) is True


def test_multiple_sites_come_from_the_json_config(monkeypatch):
    from src import webchat

    monkeypatch.setenv(
        "WEBCHAT_SITES",
        json.dumps(
            {
                "site-a": {"allowed_origins": ["https://a.example"], "tenant_id": TENANT},
                "site-b": {"allowed_origins": ["https://b.example"], "display_name": "B"},
            }
        ),
    )
    rows = webchat.sites()
    assert set(rows) == {"site-a", "site-b"}
    assert rows["site-a"].tenant_id == TENANT
    assert webchat.origin_allowed(rows["site-b"], "https://b.example") is True
    assert webchat.origin_allowed(rows["site-b"], "https://a.example") is False
    assert webchat.tenant_for_site(rows["site-a"]) == TENANT


def test_malformed_sites_json_falls_back_to_the_default_site(monkeypatch):
    from src import webchat

    monkeypatch.setenv("WEBCHAT_SITES", "{not json")
    rows = webchat.sites()
    assert "test-site" in rows


def test_send_text_publishes_to_the_visitor_stream():
    conversation = "test-site:" + SESSION
    result = asyncio.run(
        ADAPTER.send_text({"tenant_id": TENANT, "external_id": "test-site"}, conversation, "Hello!")
    )
    assert result.ok is True
    assert result.provider_message_id and result.provider_message_id.startswith("web-")
    buffered = list(webchat_broker_buffer(conversation))
    assert buffered[0]["text"] == "Hello!"
    assert buffered[0]["sender"] == "ai"


def test_send_text_marks_a_staff_reply_as_human():
    conversation = "test-site:" + SESSION
    asyncio.run(
        ADAPTER.send_text(
            {"tenant_id": TENANT, "external_id": "test-site", "sender": "human"},
            conversation,
            "Hi, this is the team.",
        )
    )
    assert list(webchat_broker_buffer(conversation))[0]["sender"] == "human"


def test_send_text_rejects_empty_bodies():
    result = asyncio.run(ADAPTER.send_text({"tenant_id": TENANT}, "test-site:" + SESSION, "  "))
    assert result.ok is False
    assert result.error_code == "empty_text"


def webchat_broker_buffer(conversation: str):
    from src import webchat

    return list(webchat.BROKER._buffers.get(conversation, ()))  # noqa: SLF001 - test read


def test_adapter_never_imports_a_vendor(monkeypatch):
    # The seam rule: adapters may only depend on src.channels.base + contracts.
    source = __import__("pathlib").Path(adapter_mod.__file__).read_text(encoding="utf-8")
    assert "graph.facebook.com" not in source
    assert "elevenlabs" not in source.lower()
    assert WebchatAdapter.kind == "webchat"

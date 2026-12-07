"""Adapter WhatsApp Meta: verifikasi tanda tangan, parse webhook, dan kirim teks.

Semua uji tanpa jaringan dan tanpa DB: `_post_json` di-patch.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
from datetime import datetime, timedelta, timezone

import pytest

from src.channels import whatsapp_meta as wa

TENANT = "11111111-1111-1111-1111-111111111111"
PHONE = "1234567890"


@pytest.fixture()
def secret(monkeypatch):
    monkeypatch.setenv("META_APP_SECRET", "s3cret-value")
    return "s3cret-value"


def _sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _payload(*changes: dict) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": "998877", "changes": list(changes)}],
    }


def _message(value_extra: dict | None = None) -> dict:
    value = {
        "metadata": {"phone_number_id": PHONE},
        "contacts": [{"wa_id": "628111", "profile": {"name": "Budi"}}],
        "messages": [
            {
                "id": "wamid.A",
                "from": "628111",
                "timestamp": "1700000000",
                "type": "text",
                "text": {"body": "halo, mau tanya"},
            }
        ],
    }
    if value_extra:
        value.update(value_extra)
    return {"field": "messages", "value": value}


# ---------------------------------------------------------------------------
# Tanda tangan
# ---------------------------------------------------------------------------


def test_signature_accepts_exact_raw_body(secret):
    body = b'{"object":"whatsapp_business_account"}'
    assert wa.verify_webhook({"X-Hub-Signature-256": _sign(secret, body)}, body) is True


def test_signature_rejects_tampered_or_missing(secret):
    body = b'{"object":"whatsapp_business_account"}'
    signature = _sign(secret, body)
    assert wa.verify_webhook({"X-Hub-Signature-256": signature}, body + b" ") is False
    assert wa.verify_webhook({"X-Hub-Signature-256": "sha256=deadbeef"}, body) is False
    assert wa.verify_webhook({}, body) is False
    assert wa.verify_webhook({"X-Hub-Signature-256": signature}, "bukan-bytes") is False  # type: ignore[arg-type]


def test_signature_fails_closed_without_secret(monkeypatch):
    monkeypatch.delenv("META_APP_SECRET", raising=False)
    body = b"{}"
    assert wa.verify_webhook({"X-Hub-Signature-256": _sign("s3cret-value", body)}, body) is False


# ---------------------------------------------------------------------------
# Parse
# ---------------------------------------------------------------------------


def test_parse_text_message_status_and_contacts():
    payload = _payload(
        _message(
            {
                "statuses": [
                    {
                        "id": "wamid.A",
                        "recipient_id": "628111",
                        "status": "delivered",
                        "timestamp": "1700000001",
                    }
                ]
            }
        )
    )
    parsed = wa.parse_webhook(payload, tenant_id=TENANT)
    kinds = [(e.kind, e.event_id) for e in parsed.events]
    assert ("message", "wamid.A") in kinds
    assert ("status", "wamid.A:delivered") in kinds
    message = next(e for e in parsed.events if e.kind == "message")
    assert message.text == "halo, mau tanya"
    assert message.sender == "628111"
    assert message.recipient == PHONE
    assert message.tenant_id == TENANT
    assert message.provider_thread_id == "628111"
    assert message.occurred_at.tzinfo is not None
    assert parsed.contacts[0].name == "Budi"
    assert parsed.pending == ()


def test_parse_media_message_uses_media_ref():
    payload = _payload(
        {
            "field": "messages",
            "value": {
                "metadata": {"phone_number_id": PHONE},
                "messages": [
                    {
                        "id": "wamid.M",
                        "from": "628222",
                        "timestamp": "1700000100",
                        "type": "image",
                        "image": {"id": "media-1", "mime_type": "image/jpeg", "caption": "struk"},
                    }
                ],
            },
        }
    )
    parsed = wa.parse_webhook(payload, tenant_id=TENANT)
    event = parsed.events[0]
    assert event.media[0].kind == "image"
    assert event.media[0].provider_id == "media-1"
    assert event.media[0].caption == "struk"
    assert event.text == "struk"


def test_parse_coexistence_fields_are_pending_not_events():
    payload = _payload(
        {
            "field": "history",
            "value": {"metadata": {"phone_number_id": PHONE}, "history": [{"id": "h1"}]},
        },
        {
            "field": "smb_app_state_sync",
            "value": {"metadata": {"phone_number_id": PHONE}, "state_sync": [{"contact": {}}]},
        },
        {
            "field": "smb_message_echoes",
            "value": {"metadata": {"phone_number_id": PHONE}, "message_echoes": [{"id": "e1"}]},
        },
    )
    parsed = wa.parse_webhook(payload, tenant_id=TENANT)
    assert parsed.events == ()
    assert {p.field for p in parsed.pending} == {
        "history",
        "smb_app_state_sync",
        "smb_message_echoes",
    }
    for pending in parsed.pending:
        assert pending.reason == "tech_provider_review"
        assert "1929002" in pending.detail


def test_parse_declined_history_marks_reason():
    payload = _payload(
        {
            "field": "history",
            "value": {
                "metadata": {"phone_number_id": PHONE},
                "errors": [{"code": 2593109, "title": "declined"}],
                "history": [],
            },
        }
    )
    parsed = wa.parse_webhook(payload, tenant_id=TENANT)
    assert parsed.pending[0].field == "history"
    assert "2593109" in parsed.pending[0].detail


def test_parse_calls_marks_unverified_shape_and_skips_business_initiated():
    payload = _payload(
        {
            "field": "calls",
            "value": {
                "metadata": {"phone_number_id": PHONE},
                "calls": [
                    {
                        "id": "call-1",
                        "from": "628333",
                        "event": "connect",
                        "timestamp": "1700000200",
                        "session": {"sdp_type": "offer", "sdp": "v=0"},
                    },
                    {
                        "id": "call-2",
                        "from": "628333",
                        "event": "connect",
                        "direction": "BUSINESS_INITIATED",
                        "timestamp": "1700000200",
                    },
                    {"id": "call-3", "from": "628333", "event": "terminate", "timestamp": "1700000300"},
                ],
            },
        }
    )
    parsed = wa.parse_webhook(payload, tenant_id=TENANT)
    started = [e for e in parsed.events if e.kind == "call_started"]
    ended = [e for e in parsed.events if e.kind == "call_ended"]
    assert len(started) == 1 and started[0].raw["unverified_shape"] is True
    assert started[0].raw["call_id"] == "call-1" and "sdp" not in started[0].raw
    assert len(ended) == 1


def test_coexistence_cannot_use_graph_call_controls(monkeypatch):
    monkeypatch.setenv("META_CALLING_ENABLED", "1")
    adapter = wa.WhatsAppMetaAdapter()
    monkeypatch.setattr(adapter, "_send", lambda *a, **kw: pytest.fail("unexpected Graph call"))
    result = asyncio.run(adapter.answer_call({**_binding(), "mode": "coexistence"}, "call-1", sdp_answer="v=0"))
    assert not result.ok and result.error_code == "calling_requires_standard"


def test_text_delivery_checks_vault_identity_against_requested_number(monkeypatch):
    from src import meta_channel

    adapter = wa.WhatsAppMetaAdapter()
    monkeypatch.setattr(meta_channel, "channel_credentials", lambda _: ("111", "999", "another-token"))
    monkeypatch.setattr(adapter, "_send", lambda *a, **kw: pytest.fail("unexpected Graph send"))
    result = asyncio.run(adapter.send_text(
        {"tenant_id": TENANT, "waba_id": "111", "phone_number_id": PHONE},
        "12025550120", "fixture", last_inbound_at=datetime.now(timezone.utc),
    ))
    assert not result.ok and result.status == "not_enabled"


def test_parse_account_update_and_unknown_shapes_do_not_crash():
    payload = _payload(
        {
            "field": "account_update",
            "value": {"event": "PARTNER_REMOVED", "waba_id": "998877"},
        },
        {"field": "field_baru", "value": {}},
        "bukan-dict",
        {"field": "messages", "value": {"metadata": {}}},
    )
    parsed = wa.parse_webhook(payload, tenant_id=TENANT)
    assert parsed.events[0].kind == "unknown"
    assert parsed.events[0].text == "PARTNER_REMOVED"
    assert "field:field_baru" in parsed.unsupported


def test_parse_rejects_foreign_object_envelope():
    parsed = wa.parse_webhook({"object": "page"}, tenant_id=TENANT)
    assert parsed.events == ()
    assert parsed.unsupported == ("object:page",)


# ---------------------------------------------------------------------------
# Kirim
# ---------------------------------------------------------------------------


def _binding(token: str | None = "token-abc") -> dict:
    binding = {"tenant_id": TENANT, "phone_number_id": PHONE}
    if token is not None:
        binding["access_token"] = token
    return binding


def _recent(hours: float = 1.0) -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=hours)


def _run(coro):
    return asyncio.run(coro)


def test_send_text_posts_to_graph_with_window_open(monkeypatch):
    calls: list[dict] = []

    def fake_post(url, token, payload, timeout=7.0):
        calls.append({"url": url, "token": token, "payload": dict(payload)})
        return 200, {"messages": [{"id": "wamid.OUT"}]}

    monkeypatch.setattr(wa, "_post_json", fake_post)
    monkeypatch.setenv("META_GRAPH_VERSION", "v27.0")
    result = _run(
        wa.send_text(
            _binding(),
            "+62 811-222-333",
            "halo",
            last_inbound_at=_recent(),
            idempotency_key="evt-1",
        )
    )
    assert result.ok and result.provider_message_id == "wamid.OUT"
    assert calls[0]["url"].endswith(f"/v27.0/{PHONE}/messages")
    assert calls[0]["payload"]["to"] == "62811222333"
    assert calls[0]["payload"]["type"] == "text"
    assert calls[0]["payload"]["biz_opaque_callback_data"]


def test_send_text_outside_window_returns_template_required_without_network(monkeypatch):
    def explode(*args, **kwargs):  # pragma: no cover - tidak boleh dipanggil
        raise AssertionError("Graph tidak boleh dipanggil di luar jendela 24 jam")

    monkeypatch.setattr(wa, "_post_json", explode)
    result = _run(
        wa.send_text(_binding(), "62811222333", "halo", last_inbound_at=_recent(25))
    )
    assert result.status == "template_required"
    assert result.ok is False
    assert "template" in result.detail


def test_send_text_without_last_inbound_is_template_required(monkeypatch):
    monkeypatch.setattr(wa, "_post_json", lambda *a, **k: (200, {"messages": [{"id": "x"}]}))
    result = _run(wa.send_text(_binding(), "62811222333", "halo"))
    assert result.status == "template_required"


def test_send_text_maps_window_error_from_graph(monkeypatch):
    monkeypatch.setattr(
        wa,
        "_post_json",
        lambda *a, **k: (400, {"error": {"code": 131047, "message": "Re-engagement"}}),
    )
    result = _run(wa.send_text(_binding(), "62811222333", "halo", last_inbound_at=_recent()))
    assert result.status == "template_required"
    assert result.error_code == "131047"


def test_send_text_maps_server_error_retryable(monkeypatch):
    monkeypatch.setattr(wa, "_post_json", lambda *a, **k: (503, {}))
    result = _run(wa.send_text(_binding(), "62811222333", "halo", last_inbound_at=_recent()))
    assert result.status == "failed" and result.retryable is True


def test_send_text_never_leaks_token(monkeypatch):
    def fake_post(url, token, payload, timeout=7.0):
        return 401, {"error": {"code": 190, "message": "Invalid OAuth access token"}}

    monkeypatch.setattr(wa, "_post_json", fake_post)
    result = _run(wa.send_text(_binding("super-secret-token"), "62811222333", "halo", last_inbound_at=_recent()))
    assert "super-secret-token" not in result.detail
    assert "super-secret-token" not in repr(result)


def test_send_text_rejects_invalid_recipient():
    result = _run(wa.send_text(_binding(), "abc", "halo", last_inbound_at=_recent()))
    assert result.error_code == "invalid_recipient"


def test_send_text_without_credentials_is_not_enabled():
    result = _run(wa.send_text({"tenant_id": TENANT}, "62811222333", "halo", last_inbound_at=_recent()))
    assert result.status == "not_enabled"


def test_calling_fails_closed_until_enabled(monkeypatch):
    monkeypatch.delenv("META_CALLING_ENABLED", raising=False)
    adapter = wa.adapter()
    result = _run(adapter.answer_call(_binding(), "call-1", sdp_answer="v=0"))
    assert result.ok is False
    assert result.error_code == "calling_not_enabled"
    assert "TIER_2000" in result.detail


def test_capabilities_follow_frozen_catalog():
    capability = wa.adapter().capabilities()
    assert capability.kind == "whatsapp"
    assert capability.active is True
    assert capability.coexistence is True

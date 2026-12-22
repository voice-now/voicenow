"""Failed Meta status webhooks: safe provider_error extraction and persistence."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from src.channels import whatsapp_meta as wa
from src.contracts.d24 import ChannelInboundEvent
from src.provider_errors import (
    MAX_PROVIDER_ERROR_CHARS,
    provider_error_summary,
    sanitize_provider_error,
)

TENANT = "11111111-1111-1111-1111-111111111111"
PHONE = "1234567890"
LOCKED_ERROR = {
    "code": 131031,
    "title": "Business Account locked",
    "message": "Business Account locked",
    "error_data": {"details": "Business account has been locked."},
}


def _payload(*statuses: dict) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "998877",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {"phone_number_id": PHONE},
                            "statuses": list(statuses),
                        },
                    }
                ],
            }
        ],
    }


def _status_event(raw: dict, text: str | None = None) -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id=f"{raw['provider_id']}:{raw.get('status', 'delivered')}",
        kind="status",
        sender=PHONE,
        recipient="628111222333",
        occurred_at=datetime.now(timezone.utc),
        text=text if text is not None else raw.get("status"),
        raw=raw,
    )


def test_parse_failed_status_extracts_and_persists_provider_error(monkeypatch):
    from src import inbox_wa, meta_runtime

    payload = _payload(
        {
            "id": "wamid.OUT",
            "recipient_id": "628111222333",
            "status": "failed",
            "timestamp": "1700000001",
            "errors": [LOCKED_ERROR],
        }
    )
    parsed = wa.parse_webhook(payload, tenant_id=TENANT)
    event = next(item for item in parsed.events if item.kind == "status")
    assert event.raw["provider_error"] == "131031: Business Account locked"
    assert "errors" not in event.raw

    captured: list[tuple] = []

    def receipt(tenant, pid, status, provider_error=None):
        captured.append((tenant, pid, status, provider_error))
        return 1

    monkeypatch.setattr("src.booking_notifications.configured", lambda tenant: False)
    monkeypatch.setattr(inbox_wa, "mark_receipt", receipt)
    outcome = asyncio.run(meta_runtime.process_event(TENANT, event))
    assert outcome.action == "receipt" and outcome.reason == "matched"
    assert captured == [(TENANT, "wamid.OUT", "failed", "131031: Business Account locked")]


def test_failed_status_without_errors_keeps_provider_error_empty(monkeypatch):
    from src import inbox_wa, meta_runtime

    payload = _payload(
        {
            "id": "wamid.OUT",
            "recipient_id": "628111222333",
            "status": "failed",
            "timestamp": "1700000001",
        }
    )
    event = next(
        item for item in wa.parse_webhook(payload, tenant_id=TENANT).events if item.kind == "status"
    )
    assert "provider_error" not in event.raw
    captured: list[dict] = []

    def receipt(tenant, pid, status, **kwargs):
        captured.append({"tenant": tenant, "pid": pid, "status": status, **kwargs})
        return 1

    monkeypatch.setattr("src.booking_notifications.configured", lambda tenant: False)
    monkeypatch.setattr(inbox_wa, "mark_receipt", receipt)
    asyncio.run(meta_runtime.process_event(TENANT, event))
    assert captured == [
        {"tenant": TENANT, "pid": "wamid.OUT", "status": "failed"}
    ]
    assert "provider_error" not in captured[0]


def test_status_error_summary_falls_back_to_message_then_error_data_details():
    message_only = {"code": 131026, "message": "Message undeliverable"}
    assert provider_error_summary([message_only]) == "131026: Message undeliverable"
    details_only = {
        "code": 131031,
        "error_data": {"details": "Business account has been locked."},
    }
    assert (
        provider_error_summary([details_only])
        == "131031: Business account has been locked."
    )
    assert provider_error_summary([]) is None
    assert provider_error_summary(None) is None
    assert provider_error_summary([{"code": 131031}]) == "131031"


def test_status_error_summary_sanitizes_control_chars_secrets_and_length():
    raw = (
        "131031: Bad\n\x00title verify_token=plainSecret "
        "Bearer eyJ.very.secret access_token=anotherSecret "
        + "x" * 400
    )
    clean = sanitize_provider_error(raw)
    assert clean is not None
    assert "\n" not in clean and "\x00" not in clean
    assert "plainSecret" not in clean
    assert "very.secret" not in clean
    assert "anotherSecret" not in clean
    assert len(clean) <= MAX_PROVIDER_ERROR_CHARS

    summary = provider_error_summary(
        [
            {
                "code": 131031,
                "title": "Locked \n\x07 verify_token=secretValue " + "y" * 400,
            }
        ]
    )
    assert summary is not None
    assert len(summary) <= MAX_PROVIDER_ERROR_CHARS
    assert "secretValue" not in summary
    assert "\n" not in summary and "\x07" not in summary
    assert summary.startswith("131031: Locked")


@pytest.mark.parametrize("prefix", ["EAA", "EAG", "EAZ"])
@pytest.mark.parametrize("length", [23, 115, 223])
def test_status_error_summary_redacts_all_ea_uppercase_meta_tokens(prefix, length):
    token = prefix + "a" * (length - len(prefix))
    clean = sanitize_provider_error(f"131000: rejected token {token} by Graph")
    assert clean is not None
    assert token not in clean
    assert "[redacted]" in clean
    assert "rejected token [redacted] by Graph" in clean


def test_meta_token_regex_length_floor_is_23_characters():
    assert sanitize_provider_error("EAG" + "a" * 19) == "EAG" + "a" * 19  # 22 chars
    assert sanitize_provider_error("EAG" + "a" * 20) == "[redacted]"  # 23 chars


def test_status_error_summary_leaves_all_caps_english_words_intact():
    words = (
        "EARTHQUAKES EAGERNESSES EASTERNMOST EARLY_RETURN EARLY_START "
        "EARTHSHAKING EARTH EAGER EASY"
    )
    clean = sanitize_provider_error(
        f"131000: {words} were not redacted"
    )
    assert clean == f"131000: {words} were not redacted"


def test_delivered_and_read_statuses_do_not_set_provider_error(monkeypatch):
    from src import inbox_wa, meta_runtime

    captured: list[dict] = []

    def receipt(tenant, pid, status, **kwargs):
        captured.append({"status": status, **kwargs})
        return 1

    monkeypatch.setattr("src.booking_notifications.configured", lambda tenant: False)
    monkeypatch.setattr(inbox_wa, "mark_receipt", receipt)
    for state in ("delivered", "read"):
        event = _status_event({"provider_id": "wamid.OUT", "status": state})
        outcome = asyncio.run(meta_runtime.process_event(TENANT, event))
        assert outcome.reason == "matched"
    assert captured == [{"status": "delivered"}, {"status": "read"}]


def test_mark_receipt_sql_persists_failed_error_and_leaves_success_statuses_clean(monkeypatch):
    from src import inbox_wa

    statements: list[str] = []
    monkeypatch.setattr(inbox_wa, "_query", lambda sql: statements.append(sql) or "1")

    assert (
        inbox_wa.mark_receipt(
            TENANT, "wamid.OUT", "failed", provider_error="131031: Business Account locked"
        )
        == 1
    )
    failed_sql = statements[-1]
    assert "failed".encode().hex() in failed_sql
    assert "131031: Business Account locked".encode().hex() in failed_sql
    assert "provider_error=" in failed_sql

    assert inbox_wa.mark_receipt(TENANT, "wamid.OUT", "delivered") == 1
    assert "delivered".encode().hex() in statements[-1]
    assert "provider_error=" not in statements[-1]

    assert inbox_wa.mark_receipt(TENANT, "wamid.OUT", "read") == 1
    assert "read".encode().hex() in statements[-1]
    assert "provider_error=" not in statements[-1]


@pytest.fixture()
def patched(monkeypatch):
    from src import inbox_wa
    from src import unified_server_inbox_routes as routes

    monkeypatch.setattr(routes, "_tenant_scope", lambda request: TENANT)
    monkeypatch.setattr(routes, "_tenant", lambda request: TENANT)
    monkeypatch.setattr(routes, "_owner", lambda request: "owner-1")
    monkeypatch.setattr(routes, "_inbox_ready", lambda tenant, channel="whatsapp": None)
    monkeypatch.setattr(inbox_wa, "staff_directory", lambda tenant: {})
    monkeypatch.setattr(
        inbox_wa, "thread_any", lambda tenant, conversation: {"channel": "whatsapp", "generation": 3}
    )
    monkeypatch.setattr(inbox_wa, "linked_ticket", lambda tenant, conversation: None)
    return True


def test_messages_route_exposes_provider_error(patched, monkeypatch):
    from src import inbox_wa, unified_server_inbox_routes as routes

    monkeypatch.setattr(
        inbox_wa,
        "list_messages",
        lambda tenant, conversation, limit=200, **kwargs: {
            "items": [
                {
                    "id": "out-1",
                    "direction": "outbound",
                    "sender": "ai",
                    "body": "halo",
                    "status": "failed",
                    "provider_message_id": "wamid.OUT",
                    "provider_error": "131031: Business Account locked",
                    "created_at": "2026-11-28T00:01:00+00:00",
                },
                {
                    "id": "in-1",
                    "direction": "inbound",
                    "sender": "customer",
                    "body": "hai",
                    "status": "received",
                    "provider_message_id": "wamid.IN",
                    "provider_error": None,
                    "created_at": "2026-11-28T00:00:00+00:00",
                },
            ]
        },
    )
    result = routes.messages(None, conversation_id="628111")
    by_direction = {row["direction"]: row for row in result["items"]}
    assert by_direction["outgoing"]["dispatch_status"] == "failed"
    assert (
        by_direction["outgoing"]["provider_error"] == "131031: Business Account locked"
    )
    assert by_direction["incoming"]["provider_error"] is None

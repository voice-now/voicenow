"""Optional Booking receipt updates must not log noise on standard OSS installs."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from src import booking_notifications, inbox_wa, meta_runtime
from src.contracts.d24 import ChannelInboundEvent

TENANT = "11111111-1111-1111-1111-111111111111"


def _event() -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id="wamid.OUT:delivered",
        kind="status",
        sender="1234567890",
        recipient="628111222333",
        occurred_at=datetime.now(timezone.utc),
        text="delivered",
        raw={"provider_id": "wamid.OUT", "status": "delivered"},
    )


def _clear_booking_env(monkeypatch) -> None:
    for name in (
        "PLUGINS_ENABLED",
        "BOOKING_INTERNAL_API_KEY",
        "BOOKING_API_URL",
        "BOOKING_TOOL_KEY",
        "PLUGIN_BOOKING_URL",
        "PLUGIN_BOOKING_SECRET",
    ):
        monkeypatch.delenv(name, raising=False)


def test_standard_oss_skips_booking_receipt_without_warning(monkeypatch, caplog):
    _clear_booking_env(monkeypatch)
    monkeypatch.setattr("src.booking_conversation.agent_enabled", lambda tenant: False)
    monkeypatch.setattr("src.booking_notifications.receipt", lambda *a, **k: (_ for _ in ()).throw(AssertionError("receipt must be skipped")))
    monkeypatch.setattr(inbox_wa, "mark_receipt", lambda *a, **k: 1)

    caplog.set_level(logging.DEBUG, logger="src.meta_runtime_parts.contracts")
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event()))
    assert outcome.action == "receipt" and outcome.reason == "matched"
    assert "Booking receipt unavailable" not in caplog.text


def test_standard_oss_missing_agent_store_also_skips_without_warning(monkeypatch, caplog):
    _clear_booking_env(monkeypatch)
    from src.control_plane import db

    def unavailable(tenant):
        raise db.DatabaseError("database query failed")

    monkeypatch.setattr("src.booking_conversation.agent_enabled", unavailable)
    monkeypatch.setattr("src.booking_notifications.receipt", lambda *a, **k: (_ for _ in ()).throw(AssertionError("receipt must be skipped")))
    monkeypatch.setattr(inbox_wa, "mark_receipt", lambda *a, **k: 1)

    caplog.set_level(logging.DEBUG, logger="src.meta_runtime_parts.contracts")
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event()))
    assert outcome.action == "receipt"
    assert "Booking receipt unavailable" not in caplog.text


def test_enabled_booking_receipt_failure_still_warns(monkeypatch, caplog):
    _clear_booking_env(monkeypatch)
    monkeypatch.setenv("BOOKING_INTERNAL_API_KEY", "notify-key")
    from src.control_plane import db

    called: list[tuple] = []

    def broken_receipt(tenant, provider_id, callback, state):
        called.append((tenant, provider_id, callback, state))
        raise db.DatabaseError("database query failed")

    monkeypatch.setattr("src.booking_notifications.receipt", broken_receipt)
    monkeypatch.setattr(inbox_wa, "mark_receipt", lambda *a, **k: 1)

    caplog.set_level(logging.WARNING, logger="src.meta_runtime_parts.contracts")
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event()))
    assert outcome.action == "receipt"
    assert called == [(TENANT, "wamid.OUT", "", "delivered")]
    assert "Booking receipt unavailable (DatabaseError)" in caplog.text


def test_configured_detects_plugin_and_published_booking_agent(monkeypatch):
    _clear_booking_env(monkeypatch)
    monkeypatch.setattr("src.booking_conversation.agent_enabled", lambda tenant: False)
    monkeypatch.setattr(
        "src.plugins.registry.get_plugin_registry",
        lambda: type("Registry", (), {"is_enabled": lambda self, name: name == "booking"})(),
    )
    assert booking_notifications.configured(TENANT) is True

    monkeypatch.setattr(
        "src.plugins.registry.get_plugin_registry",
        lambda: type("Registry", (), {"is_enabled": lambda self, name: False})(),
    )
    assert booking_notifications.configured(TENANT) is False
    monkeypatch.setattr("src.booking_conversation.agent_enabled", lambda tenant: True)
    assert booking_notifications.configured(TENANT) is True

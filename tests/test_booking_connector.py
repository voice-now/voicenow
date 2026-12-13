"""Unit & contract tests for Voice Now Booking Engine connector, entitlement, speech policy, & Meta dispatch."""

from __future__ import annotations

import hashlib
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from src import booking_connector, speech_policy
from src.control_plane import booking_entitlement


def test_booking_entitlement_fail_closed_and_active():
    with patch("src.control_plane.db.psql_service", side_effect=RuntimeError("db down")):
        assert booking_entitlement.booking_entitled(tenant_id="11111111-1111-4111-8111-111111111111") is False

    with patch("src.control_plane.db.psql_service", return_value='{"entitled": true, "addon_status": "pilot_override"}'):
        assert booking_entitlement.booking_entitled(tenant_id="11111111-1111-4111-8111-111111111111") is True


def test_booking_connector_gates_and_fail_safe_fallback(monkeypatch):
    tid = "11111111-1111-4111-8111-111111111111"
    monkeypatch.setenv("BOOKING_API_URL", "http://127.0.0.1:3101")
    monkeypatch.setenv("BOOKING_INTERNAL_API_KEY", "secret-key")

    # 1. Not entitled -> immediate capture_only fallback
    res = booking_connector.check_availability(
        tenant_id=tid, date="2026-12-01", time="19:00", party_size=2, entitled=False
    )
    assert res["fallback"] == "capture_only"

    # 2. Missing party_size rejected before calling API
    res = booking_connector.check_availability(
        tenant_id=tid, date="2026-12-01", time="19:00", party_size=None, entitled=True
    )
    assert res["ok"] is False and res["error"] == "party_size_required"

    # 3. Confirm gate enforced
    res = booking_connector.create_booking(
        tenant_id=tid,
        confirmed_by_guest=False,
        date="2026-12-01",
        time="19:00",
        party_size=2,
        guest_name="Budi",
        entitled=True,
    )
    assert res["ok"] is False and res["error"] == "confirm_gate_required"

    # 4. Upstream timeout -> capture_only fallback
    with patch("httpx.post", side_effect=httpx.ReadTimeout("timeout")):
        res = booking_connector.create_booking(
            tenant_id=tid,
            confirmed_by_guest=True,
            date="2026-12-01",
            time="19:00",
            party_size=2,
            guest_name="Budi",
            entitled=True,
        )
        assert res["fallback"] == "capture_only"


def test_speech_policy_booking_engine_honest_instructions():
    confirmed_msg = speech_policy.booking_engine_instruction("confirmed", "VN-123456", 15)
    assert "terkonfirmasi" in confirmed_msg
    assert "VN-123456" in confirmed_msg
    assert "15 menit" in confirmed_msg

    pending_msg = speech_policy.booking_engine_instruction("not_confirmed", "VN-654321", 15)
    assert "menunggu konfirmasi tim" in pending_msg
    assert "terkonfirmasi" not in pending_msg


def test_control_booking_notify_meta_vs_non_meta(monkeypatch):
    from src.unified_server import app

    monkeypatch.setenv("BOOKING_INTERNAL_API_KEY", "test-notify-key")
    client = TestClient(app)
    monkeypatch.setattr("src.inbox_wa.thread", lambda *args: None)
    monkeypatch.setattr("src.booking_notifications.claim",lambda *args:True)
    monkeypatch.setattr("src.booking_notifications.finish",lambda t,k,s,p:{"status":s,"delivered":False})
    tid = "11111111-1111-4111-8111-111111111111"
    payload = {
        "to_phone_e164": "+628123456789",
        "kind": "reminder",
        "reservation_id": "res-1",
        "reference_code": "VN-111222",
        "fallback_text": "Pengingat reservasi pukul 19:00.",
    }

    # Wrong key -> 401
    r_unauth = client.post(
        "/control/v1/booking-notify",
        json=payload,
        headers={"Authorization": "Bearer wrong", "X-Tenant-Id": tid},
    )
    assert r_unauth.status_code == 401

    # Non-Meta tenant -> delivered: false (never uses unofficial bridge)
    with patch("src.meta_channel.public_status", return_value={"connected": False, "writer": "qr"}):
        r_non_meta = client.post(
            "/control/v1/booking-notify",
            json=payload,
            headers={"Authorization": "Bearer test-notify-key", "X-Tenant-Id": tid},
        )
        assert r_non_meta.status_code == 200
        assert r_non_meta.json() == {"status": "manual_action_required", "delivered": False, "reason": "meta_channel_not_connected"}

    # Meta official tenant -> delivered: true
    with patch("src.meta_channel.public_status", return_value={"connected": True, "writer": "official"}), \
         patch("src.booking_notifications.claim", return_value=True), \
         patch("src.booking_notifications.finish", side_effect=lambda t,k,state,p: {
             "status":state,"delivered":False,"channel":"meta_official","provider_message_id":p}), \
         patch("src.meta_actions.send", return_value={"status": "accepted", "provider_id": "wamid.999"}):
        r_meta = client.post(
            "/control/v1/booking-notify",
            json=payload,
            headers={"Authorization": "Bearer test-notify-key", "X-Tenant-Id": tid},
        )
        assert r_meta.status_code == 200
        assert r_meta.json() == {
            "status": "accepted",
            "delivered": False,
            "channel": "meta_official",
            "provider_message_id": "wamid.999",
        }



def test_notification_claim_reads_only_the_returned_tuple(monkeypatch):
    from src import booking_notifications

    available = True
    seen: list[tuple[str, tuple | None]] = []

    def clean_service_output(statement, params=None):
        nonlocal available
        seen.append((statement, params))
        # The psycopg transport already strips transaction/command tags: only the
        # tuple payload is returned, and DML without RETURNING is an empty string.
        value = "1" if available and "RETURNING" in statement.upper() else ""
        available = False
        return value

    monkeypatch.setattr("src.control_plane.db.psql_service", clean_service_output)
    tenant = "11111111-1111-4111-8111-111111111111"
    assert booking_notifications.claim(tenant, "qa-notification") is True
    assert booking_notifications.claim(tenant, "qa-notification") is False
    # The claim is parameterized: values travel as bind params, never as SQL text.
    statement, params = seen[0]
    assert "%s" in statement
    assert tenant not in statement and "qa-notification" not in statement
    assert params == (
        tenant,
        "qa-notification",
        hashlib.sha256(b"qa-notification").hexdigest(),
    )


def test_booking_notification_updates_are_parameterized(monkeypatch):
    from src import booking_notifications

    seen: list[tuple[str, tuple | None]] = []

    def fake_service(statement, params=None):
        seen.append((statement, params))
        return ""

    monkeypatch.setattr("src.control_plane.db.psql_service", fake_service)
    tenant = "11111111-1111-4111-8111-111111111111"

    booking_notifications.finish(tenant, "reminder:res-1:2026-12-01T19:00", "delivered", "wamid.1")
    booking_notifications.receipt(tenant, "wamid.1", "callback-key", "sent")

    finish_sql, finish_params = seen[0]
    assert "%s" in finish_sql and "convert_from" not in finish_sql
    assert "delivered" not in finish_sql and "wamid.1" not in finish_sql
    assert finish_params == ("delivered", "wamid.1", tenant, "reminder:res-1:2026-12-01T19:00")

    receipt_sql, receipt_params = seen[2]
    assert "%s" in receipt_sql and "convert_from" not in receipt_sql
    assert "wamid.1" not in receipt_sql and "callback-key" not in receipt_sql
    assert receipt_params == (
        "wamid.1",
        "accepted",
        "accepted",
        "accepted",
        tenant,
        "wamid.1",
        "callback-key",
    )

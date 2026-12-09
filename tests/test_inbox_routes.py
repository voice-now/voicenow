"""Human Inbox routes (stateless) — kontrak HTTP luar tanpa container/QR.

Route dipanggil langsung dengan `_tenant_scope`/`_owner`/`_inbox_ready` di-patch
sehingga tidak ada JWT, DB, atau jaringan yang dibutuhkan.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src import unified_server_inbox_routes as routes

TENANT = "11111111-1111-1111-1111-111111111111"


@pytest.fixture()
def patched(monkeypatch):
    from src import inbox_wa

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


def test_conversations_maps_thread_rows(patched, monkeypatch):
    from src import inbox_wa

    monkeypatch.setattr(
        inbox_wa,
        "list_threads",
        lambda tenant, limit=100, **kwargs: {
            "items": [
                {
                    "conversation_id": "628111222333",
                    "mode": "human",
                    "generation": 4,
                    "ai_disabled": False,
                    "opted_out": False,
                    "handoff_reason": "ai_paused_usage_limit",
                    "last_message": "halo",
                    "last_message_at": "2026-11-28T00:00:00+00:00",
                    "last_sender": "customer",
                }
            ],
            "complete": True,
        },
    )
    result = routes.conversations(None)
    item = result["items"][0]
    assert item["conversation_id"] == "628111222333"
    assert item["title"] == "628111222333"
    assert item["key_kind"] == "number"
    assert item["handoff"]["reason"] == "ai_paused_usage_limit"
    assert item["channel"] == "whatsapp"
    assert item["state"] == "needs_human"
    assert item["handoff_category"] == "usage_limit"
    assert item["assignee"] is None
    assert result["complete"] is True


def test_messages_maps_direction_and_sender(patched, monkeypatch):
    from src import inbox_wa

    monkeypatch.setattr(
        inbox_wa,
        "list_messages",
        lambda tenant, conversation, limit=200, **kwargs: {
            "items": [
                {
                    "id": "in-1",
                    "direction": "inbound",
                    "sender": "customer",
                    "body": "halo",
                    "status": "received",
                    "provider_message_id": "wamid.A",
                    "created_at": "2026-11-28T00:00:00+00:00",
                },
                {
                    "id": "out-1",
                    "direction": "outbound",
                    "sender": "staff",
                    "body": "baik",
                    "status": "delivered",
                    "provider_message_id": "wamid.B",
                    "created_at": "2026-11-28T00:01:00+00:00",
                },
            ]
        },
    )
    result = routes.messages(None, conversation_id="628111")
    by_direction = {row["direction"]: row for row in result["items"]}
    assert by_direction["incoming"]["sender"] == "customer"
    assert by_direction["incoming"]["message_id"] == "in:in-1"
    assert by_direction["outgoing"]["sender"] == "human"
    assert by_direction["outgoing"]["dispatch_status"] == "delivered"
    assert by_direction["outgoing"]["provider_receipt"] == "delivered"
    assert result["related_requests"] == []


def test_change_mode_fences_generation(patched, monkeypatch):
    from src import inbox_wa

    monkeypatch.setattr(inbox_wa, "thread", lambda tenant, conversation, **kwargs: {"generation": 3})
    with pytest.raises(HTTPException) as exc:
        routes.change_mode(None, routes.ModeChange(conversation_id="628111", mode="human", expected_generation=2))
    assert exc.value.status_code == 409

    calls: list[dict] = []
    monkeypatch.setattr(
        inbox_wa,
        "set_mode",
        lambda tenant, conversation, mode, **kwargs: calls.append({"mode": mode, **kwargs})
        or {"mode": mode, "generation": 4},
    )
    out = routes.change_mode(
        None,
        routes.ModeChange(conversation_id="628111", mode="human", expected_generation=3, channel="whatsapp"),
    )
    assert out["mode"] == "human"
    assert calls[0]["actor_id"] == "owner-1"
    assert calls[0]["reason"] == "staff_takeover"


def test_change_mode_rejects_unknown_conversation(patched, monkeypatch):
    from src import inbox_wa

    monkeypatch.setattr(inbox_wa, "thread", lambda tenant, conversation, **kwargs: None)
    monkeypatch.setattr(inbox_wa, "thread_any", lambda tenant, conversation: None)
    with pytest.raises(HTTPException) as exc:
        routes.change_mode(
            None,
            routes.ModeChange(
                conversation_id="628111", mode="ai", expected_generation=0, channel="whatsapp"
            ),
        )
    assert exc.value.status_code == 404


def test_staff_reply_success_and_window_closed(patched, monkeypatch):
    from src import inbox_wa

    async def sent(tenant, conversation, text, *, actor_id, idempotency_key=None, **kwargs):
        return {"ok": True, "status": "sent", "message_id": "m1", "duplicate": False}

    monkeypatch.setattr(inbox_wa, "send_staff_reply", sent)
    result = asyncio.run(
        routes.staff_reply(
            None, routes.StaffReply(conversation_id="628111", text="halo", channel="whatsapp")
        )
    )
    assert result["status"] == "sent"

    async def window_closed(tenant, conversation, text, *, actor_id, idempotency_key=None, **kwargs):
        return {"ok": False, "status": "template_required", "message_id": "m2"}

    monkeypatch.setattr(inbox_wa, "send_staff_reply", window_closed)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            routes.staff_reply(
                None, routes.StaffReply(conversation_id="628111", text="halo", channel="whatsapp")
            )
        )
    assert exc.value.status_code == 409
    assert exc.value.detail == "official_window_closed"


def test_staff_reply_opted_out_is_409(patched, monkeypatch):
    from src import inbox_wa

    async def blocked(tenant, conversation, text, *, actor_id, idempotency_key=None, **kwargs):
        return {"ok": False, "status": "blocked", "message_id": "m3"}

    monkeypatch.setattr(inbox_wa, "send_staff_reply", blocked)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            routes.staff_reply(
                None, routes.StaffReply(conversation_id="628111", text="halo", channel="whatsapp")
            )
        )
    assert exc.value.status_code == 409
    assert exc.value.detail == "opted_out"


def test_ai_switch_toggles_flag(patched, monkeypatch):
    from src import inbox_wa

    monkeypatch.setattr(
        inbox_wa,
        "set_ai_disabled",
        lambda tenant, conversation, disabled, **kwargs: {"conversation_id": conversation, "ai_disabled": disabled},
    )
    out = routes.ai_switch(
        None, routes.AiSwitch(conversation_id="628111", disabled=True, channel="whatsapp")
    )
    assert out == {"conversation_id": "628111", "ai_disabled": True}


def test_capabilities_reports_official_mode(patched, monkeypatch):
    from src import inbox_wa

    monkeypatch.setattr(inbox_wa, "readiness", lambda tenant, **kwargs: (True, "ready"))
    out = routes.capabilities(None)
    assert out["ready"] is True
    assert out["identity_mode"] == "official"
    assert out["can_reconcile"] is False
    assert out["calling"]["proven"] is False
    kinds = {row["kind"]: row for row in out["channels"]}
    assert kinds["whatsapp"]["active"] is True
    assert kinds["messenger"]["active"] is False


def test_reconcile_endpoint_is_gone(patched):
    with pytest.raises(HTTPException) as exc:
        routes.reconcile(None, routes.Reconciliation(conversation_id="628111", message_id="x", outcome="sent"))
    assert exc.value.status_code == 410


def test_pending_unknown_is_empty_for_official_only(patched):
    out = routes.pending_unknown(None)
    assert out == {"items": [], "summary": {"unknown": 0}, "reason": "official_only"}


def test_runtime_health_shape_for_ops_routes():
    health = routes._runtime_health(("whatsapp",))
    assert health["listener_status"] == "official"
    assert "whatsapp_status" in health


def test_binding_routes_are_removed():
    paths = {route.path for route in routes.router.routes}
    assert "/api/inbox/binding" not in paths
    assert "/api/inbox/binding/start" not in paths
    assert "/api/inbox/reply" in paths
    assert "/api/inbox/mode" in paths
    assert "/api/inbox/state" in paths
    assert "/api/inbox/assign" in paths
    assert "/api/inbox/channels" in paths


# ---------------------------------------------------------------------------
# Channel-agnostic reads
# ---------------------------------------------------------------------------


def test_conversations_list_every_channel_without_a_channel_argument(patched, monkeypatch):
    from src import inbox_wa

    seen: list[str | None] = []

    def rows(tenant, limit=100, channel=None, **kwargs):
        seen.append(channel)
        return {
            "items": [
                {
                    "conversation_id": "site-local:" + "c" * 20,
                    "channel": "webchat",
                    "mode": "ai",
                    "state": "ai_handling",
                    "generation": 1,
                    "ai_disabled": False,
                    "opted_out": False,
                    "handoff_reason": None,
                    "last_message": "hello",
                    "last_message_at": "2026-12-01T00:00:00+00:00",
                    "last_sender": "customer",
                },
                {
                    "conversation_id": "628111222333",
                    "channel": "whatsapp",
                    "mode": "human",
                    "state": "needs_human",
                    "generation": 2,
                    "ai_disabled": False,
                    "opted_out": False,
                    "handoff_reason": "human_requested",
                    "last_message": "human please",
                    "last_message_at": "2026-12-01T00:01:00+00:00",
                    "last_sender": "customer",
                },
            ],
            "complete": True,
        }

    monkeypatch.setattr(inbox_wa, "list_threads", rows)
    result = routes.conversations(None)
    assert seen == [None]
    assert [item["channel"] for item in result["items"]] == ["webchat", "whatsapp"]
    assert [item["state"] for item in result["items"]] == ["ai_handling", "needs_human"]
    assert result["items"][0]["title"].startswith("Web visitor ")
    assert result["items"][1]["handoff_category"] == "customer_asked"


def test_messages_resolve_the_channel_from_the_thread(patched, monkeypatch):
    from src import inbox_wa

    seen: list[str] = []
    monkeypatch.setattr(
        inbox_wa,
        "thread_any",
        lambda tenant, conversation: {"channel": "webchat", "generation": 1},
    )
    monkeypatch.setattr(
        inbox_wa,
        "list_messages",
        lambda tenant, conversation, limit=200, channel=None: seen.append(channel) or {"items": []},
    )
    result = routes.messages(None, conversation_id="site-local:" + "c" * 20)
    assert seen == ["webchat"]
    assert result["channel"] == "webchat"


def test_webchat_only_install_is_not_channel_unbound(patched, monkeypatch):
    from src import inbox_wa
    from src.control_plane import ai_inbox_consent, inbox_entitlement

    monkeypatch.setattr(inbox_wa, "readiness_any", lambda tenant: (True, "ready", ("webchat",)))
    monkeypatch.setattr(
        inbox_wa,
        "channel_statuses",
        lambda tenant: [
            {"channel": "webchat", "label": "Web chat", "ready": True, "reason": "ready"},
            {"channel": "whatsapp", "label": "WhatsApp", "ready": False, "reason": "channel_unbound"},
        ],
    )
    monkeypatch.setattr(inbox_entitlement, "entitlement", lambda **kwargs: {"entitled": True})
    monkeypatch.setattr(ai_inbox_consent, "snapshot", lambda **kwargs: (False, None))
    request = SimpleNamespace(state=SimpleNamespace(team_actor=None))
    out = routes.inbox_status(request)
    assert out["channel_reason"] == "ready"
    assert out["reason"] == "ready"
    assert out["channel_ready"] is True
    assert out["activation_allowed"] is True
    assert out["reason"] != "channel_unbound"


# ---------------------------------------------------------------------------
# State machine + assignment endpoints
# ---------------------------------------------------------------------------


def test_change_state_is_fenced_and_records_the_session_actor(patched, monkeypatch):
    from src import inbox_wa

    captured: list[dict] = []
    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda tenant, conversation, **kwargs: {"channel": "webchat", "generation": 3},
    )
    monkeypatch.setattr(
        inbox_wa,
        "set_state",
        lambda tenant, conversation, state, **kwargs: captured.append({"state": state, **kwargs})
        or {
            "conversation_id": conversation,
            "channel": "webchat",
            "state": state,
            "mode": "human",
            "generation": 4,
            "assignee_id": "11111111-1111-4111-8111-111111111111",
        },
    )
    request = SimpleNamespace(state=SimpleNamespace())
    out = routes.change_state(
        request,
        routes.StateChange(
            conversation_id="site-local:" + "c" * 20,
            state="human",
            channel="webchat",
            expected_generation=3,
        ),
    )
    assert out["state"] == "human"
    assert captured[0]["actor_id"] == "owner-1"
    assert captured[0]["expected_generation"] == 3


def test_change_state_rejects_a_stale_generation(patched, monkeypatch):
    from src import inbox_wa

    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda tenant, conversation, **kwargs: {"channel": "webchat", "generation": 7},
    )
    with pytest.raises(HTTPException) as exc:
        routes.change_state(
            SimpleNamespace(state=SimpleNamespace()),
            routes.StateChange(
                conversation_id="site-local:" + "c" * 20,
                state="human",
                channel="webchat",
                expected_generation=6,
            ),
        )
    assert exc.value.status_code == 409


def test_assign_defaults_to_the_signed_in_staff_member(patched, monkeypatch):
    from src import inbox_wa

    staff_id = "22222222-2222-4222-8222-222222222222"
    monkeypatch.setattr(
        inbox_wa,
        "staff_directory",
        lambda tenant: {staff_id: {"id": staff_id, "name": "Ada Lovelace", "initials": "AL"}},
    )
    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda tenant, conversation, **kwargs: {"channel": "webchat", "generation": 3},
    )
    captured: list[dict] = []
    monkeypatch.setattr(
        inbox_wa,
        "assign",
        lambda tenant, conversation, staff, **kwargs: captured.append({"staff": staff, **kwargs})
        or {
            "conversation_id": conversation,
            "channel": "webchat",
            "state": "human",
            "mode": "human",
            "generation": 4,
            "assignee_id": staff,
        },
    )
    monkeypatch.setattr(routes, "_owner", lambda request: staff_id)
    request = SimpleNamespace(state=SimpleNamespace())
    out = routes.assign_conversation(
        request,
        routes.Assignment(conversation_id="site-local:" + "c" * 20, channel="webchat"),
    )
    assert out["assignee"]["name"] == "Ada Lovelace"
    assert out["assignee"]["initials"] == "AL"
    assert captured[0]["staff"] == staff_id


def test_assignment_refuses_an_inactive_member(patched, monkeypatch):
    from src import inbox_wa

    monkeypatch.setattr(inbox_wa, "staff_directory", lambda tenant: {})
    with pytest.raises(HTTPException) as exc:
        routes.assign_conversation(
            SimpleNamespace(state=SimpleNamespace()),
            routes.Assignment(
                conversation_id="site-local:" + "c" * 20,
                channel="webchat",
                staff_id="33333333-3333-4333-8333-333333333333",
            ),
        )
    assert exc.value.status_code == 403

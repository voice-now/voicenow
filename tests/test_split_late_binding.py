"""Late binding across the item-39 inbox split, pinned at the package boundary.

``src/inbox_wa.py`` is now a facade over ``src/inbox_wa_*.py``. Existing tests
monkeypatch names on the package (``inbox_wa._json``, ``inbox_wa.thread``, ...);
every call site inside a split module therefore resolves those names through
``src.inbox_wa`` at call time. If a call site were bound directly to its
defining module instead, patching the package would silently stop working.

These tests pass on the pre-split single module too: they pin the semantics the
split has to preserve rather than new behaviour.
"""
from __future__ import annotations

import asyncio

import pytest

from src import inbox_wa

TENANT = "11111111-1111-1111-1111-111111111111"


def test_json_patch_reaches_record_inbound(monkeypatch):
    captured: dict[str, str] = {}

    def fake_json(sql, default):
        captured["sql"] = sql
        return {"mode": "ai", "generation": 1, "opted_out": False, "stored": True}

    monkeypatch.setattr(inbox_wa, "_json", fake_json)
    record = inbox_wa.record_inbound(TENANT, event_id="evt-1", sender="628111", text="halo")
    assert record.stored is True
    assert "public.inbox_messages" in captured["sql"]


def test_json_patch_reaches_reads_and_transitions(monkeypatch):
    captured: list[str] = []

    def fake_json(sql, default):
        captured.append(sql)
        return []

    monkeypatch.setattr(inbox_wa, "_json", fake_json)
    inbox_wa.list_threads(TENANT, channel=None)
    inbox_wa.pending_threads(TENANT)
    assert len(captured) == 2


def test_query_patch_reaches_mark_receipt(monkeypatch):
    captured: dict[str, str] = {}

    def fake_query(sql: str) -> str:
        captured["sql"] = sql
        return "2"

    monkeypatch.setattr(inbox_wa, "_query", fake_query)
    assert inbox_wa.mark_receipt(TENANT, "wamid.OUT", "delivered") == 2
    assert "wamid.OUT".encode().hex() in captured["sql"]


def test_thread_patch_reaches_ai_allowed(monkeypatch):
    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda *a, **k: {"mode": "human", "generation": 1, "opted_out": False},
    )
    assert inbox_wa.ai_allowed(TENANT, "628111")["reason"] == "human_mode"


def test_thread_patch_reaches_set_state(monkeypatch):
    consulted: list[tuple] = []

    def fake_thread(*args, **kwargs):
        consulted.append(args)
        return None

    monkeypatch.setattr(inbox_wa, "thread", fake_thread)
    with pytest.raises(inbox_wa.InboxError, match="thread not found"):
        inbox_wa.set_mode(TENANT, "628111", "human")
    assert consulted  # set_state resolved the thread through the package


def test_set_state_patch_reaches_handoff(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(
        inbox_wa,
        "set_state",
        lambda tenant, conversation, state, **kwargs: calls.append({"state": state, **kwargs})
        or {"state": state},
    )
    inbox_wa.handoff(TENANT, "628111", "ai_paused_usage_limit")
    assert calls[0]["state"] == "needs_human"


def test_record_outbound_patch_reaches_set_state_and_ai_reply(monkeypatch):
    recorded: list[dict] = []
    monkeypatch.setattr(
        inbox_wa,
        "record_outbound",
        lambda tenant, **kwargs: recorded.append(kwargs) or {"id": "m1", "created_at": None},
    )
    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda *a, **k: {
            "conversation_id": "628111",
            "channel": "whatsapp",
            "mode": "ai",
            "state": "ai_handling",
            "generation": 1,
            "opted_out": False,
            "handoff_reason": None,
            "assignee_id": None,
        },
    )
    monkeypatch.setattr(
        inbox_wa,
        "_json",
        lambda sql, default: {"mode": "human", "state": "human", "generation": 2},
    )
    inbox_wa.set_mode(TENANT, "628111", "human", actor_id="owner-1", reason="staff_takeover")
    inbox_wa.record_ai_reply(
        TENANT, conversation="628111", text="halo", inbound_event_id="evt-9", provider_message_id=None
    )
    assert recorded[0]["sender"] == "system" and recorded[0]["status"] == "blocked"
    assert recorded[1]["idempotency_key"] == "ai:evt-9"


def test_existing_outbound_patch_reaches_send_staff_reply(monkeypatch):
    monkeypatch.setattr(
        inbox_wa,
        "_existing_outbound",
        lambda *a, **k: {"id": "msg-9", "status": "sent", "provider_message_id": "wamid.OUT"},
    )
    result = asyncio.run(
        inbox_wa.send_staff_reply(TENANT, "628111", "halo", actor_id="owner-1", idempotency_key="k1")
    )
    assert result["duplicate"] is True and result["message_id"] == "msg-9"


def test_readiness_patch_reaches_readiness_any(monkeypatch):
    monkeypatch.setattr(
        inbox_wa,
        "readiness",
        lambda tenant, *, channel="whatsapp": (channel == "webchat", "ready"),
    )
    ready, reason, channels = inbox_wa.readiness_any(TENANT)
    assert ready is True and reason == "ready" and channels == ("webchat",)

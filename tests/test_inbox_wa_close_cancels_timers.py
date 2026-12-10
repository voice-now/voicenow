"""Run-2c4 S1: the official close path cancels the conversation's timers.

``inbox_wa_transitions.set_state`` is the production seam every ownership
change goes through. When the target state is terminal (closed, human,
needs_human) it must call the same ``cancel_conversation`` helper the other
end-of-conversation seams use - tenant-scoped, so another business that reuses
the same conversation id keeps its timer. A transition back to ``ai_handling``
must leave the timers alone, and the helper is idempotent.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from src import inbox_wa
from src import inbox_wa_transitions
from src.flow.graph import timers
from src.inbox_lifecycle import (
    STATE_AI_HANDLING,
    STATE_CLOSED,
    STATE_HUMAN,
    STATE_NEEDS_HUMAN,
)

NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)

TENANT = "11111111-1111-4111-8111-111111111111"
OTHER_TENANT = "22222222-2222-4222-8222-222222222222"
ACTOR = "33333333-3333-4333-8333-333333333333"
CONVERSATION = "conv-close"


def store(tmp_path, monkeypatch) -> sqlite3.Connection:
    path = tmp_path / "flow_timers.sqlite"
    monkeypatch.setenv(timers.STORE_ENV_VAR, str(path))
    return timers.connect(path)


def schedule(conn: sqlite3.Connection, tenant_id: str = TENANT) -> None:
    timers.schedule(
        conn,
        tenant_id=tenant_id,
        conversation_id=CONVERSATION,
        node_id="pause",
        reason="wait",
        due_at=NOW + timedelta(minutes=15),
        payload={"kind": "wait", "target": "after"},
    )


def pending(conn: sqlite3.Connection) -> list[dict]:
    return timers.due(conn, NOW + timedelta(days=1))


def fake_thread(*, state: str, mode: str, handoff_reason: str | None = None):
    def thread(tenant_id: str, conversation: str, **_: object) -> dict:
        return {
            "conversation_id": conversation,
            "channel": "whatsapp",
            "mode": mode,
            "state": state,
            "generation": 1,
            "opted_out": False,
            "handoff_reason": handoff_reason,
            "assignee_id": None,
            "closed_at": None,
        }

    return thread


def patch_inbox(monkeypatch, *, state: str, mode: str, target: str) -> None:
    """Use the real transition machine with a canned thread row."""
    thread = fake_thread(state=state, mode=mode)
    monkeypatch.setattr(inbox_wa, "thread", thread)
    monkeypatch.setattr(inbox_wa, "thread_any", thread)
    monkeypatch.setattr(
        inbox_wa,
        "_json",
        lambda sql, default: {
            "conversation_id": CONVERSATION,
            "channel": "whatsapp",
            "mode": "ai" if target == STATE_AI_HANDLING else "human",
            "state": target,
            "generation": 2,
            "opted_out": False,
            "handoff_reason": None,
            "assignee_id": None,
            "closed_at": None,
        },
    )
    monkeypatch.setattr(inbox_wa, "record_outbound", lambda *a, **k: {"id": "m1"})


@pytest.mark.parametrize(
    "target",
    [STATE_CLOSED, STATE_HUMAN, STATE_NEEDS_HUMAN],
    ids=["closed", "human", "needs_human"],
)
def test_every_terminal_state_cancels_the_pending_timers(
    tmp_path, monkeypatch, target
):
    conn = store(tmp_path, monkeypatch)
    schedule(conn)
    # The same customer-facing id in another business is a different key.
    schedule(conn, tenant_id=OTHER_TENANT)
    assert len(pending(conn)) == 2

    patch_inbox(monkeypatch, state=STATE_AI_HANDLING, mode="ai", target=target)
    row = inbox_wa_transitions.set_state(
        TENANT,
        CONVERSATION,
        target,
        actor_id=ACTOR,
        reason="customer asked for a person" if target == STATE_NEEDS_HUMAN else None,
    )

    assert row["state"] == target
    remaining = pending(conn)
    assert [timer["tenant_id"] for timer in remaining] == [OTHER_TENANT]


def test_a_transition_back_to_the_ai_keeps_the_timers(tmp_path, monkeypatch):
    conn = store(tmp_path, monkeypatch)
    schedule(conn)

    patch_inbox(
        monkeypatch, state=STATE_NEEDS_HUMAN, mode="human", target=STATE_AI_HANDLING
    )
    inbox_wa_transitions.set_state(TENANT, CONVERSATION, STATE_AI_HANDLING)

    assert len(pending(conn)) == 1


def test_a_terminal_transition_without_timers_is_a_no_op(tmp_path, monkeypatch):
    store(tmp_path, monkeypatch)
    patch_inbox(monkeypatch, state=STATE_AI_HANDLING, mode="ai", target=STATE_CLOSED)

    row = inbox_wa_transitions.set_state(TENANT, CONVERSATION, STATE_CLOSED)

    assert row["state"] == STATE_CLOSED


def test_the_cancel_helper_is_idempotent(tmp_path, monkeypatch):
    conn = store(tmp_path, monkeypatch)
    schedule(conn)

    assert timers.cancel_conversation(CONVERSATION, tenant_id=TENANT) == 1
    assert timers.cancel_conversation(CONVERSATION, tenant_id=TENANT) == 0
    assert pending(conn) == []


def test_the_legacy_cancel_still_drops_the_conversation_everywhere(
    tmp_path, monkeypatch
):
    conn = store(tmp_path, monkeypatch)
    schedule(conn)
    schedule(conn, tenant_id=OTHER_TENANT)

    assert timers.cancel_conversation(CONVERSATION) == 2
    assert pending(conn) == []

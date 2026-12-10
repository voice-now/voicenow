"""Run-2c3: every end-of-conversation path clears the pending timers.

One helper (``timers.cancel_conversation``) is called from the three seams a
conversation can end at: the Human Inbox ownership switch, the handoff ``close``
decision and the graph's ``end`` node. Each test schedules a pending timer and
asserts the seam removed it; a fourth test pins the unknown-conversation no-op.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from langgraph.checkpoint.memory import MemorySaver

from src.flow.graph import compile_graph, timers
from src.flow.graph.handoff import resume_handoff as resume_handoff_fn
from src.flow.graph import handoff as handoff_module
from src.inbox_state import SCHEMA as INBOX_SCHEMA
from src.inbox_state import set_mode

NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)

CONVERSATION = "conv-end"


def store(tmp_path, monkeypatch) -> sqlite3.Connection:
    path = tmp_path / "flow_timers.sqlite"
    monkeypatch.setenv(timers.STORE_ENV_VAR, str(path))
    return timers.connect(path)


def schedule(
    conn: sqlite3.Connection,
    conversation_id: str = CONVERSATION,
    tenant_id: str = "",
) -> None:
    timers.schedule(
        conn,
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        node_id="pause",
        reason="wait",
        due_at=NOW + timedelta(minutes=15),
        payload={"kind": "wait", "target": "after"},
    )


def pending(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return timers.due(conn, NOW + timedelta(days=1))


# ------------------------------------------------------- human inbox close ---


def test_the_human_inbox_takeover_clears_the_pending_timers(tmp_path, monkeypatch):
    conn = store(tmp_path, monkeypatch)
    # Run 2c4 made the timer key tenant-scoped; the fixture tenant owns it.
    schedule(conn, tenant_id="tenant-1")
    assert len(pending(conn)) == 1

    inbox = sqlite3.connect(tmp_path / "inbox.sqlite")
    inbox.row_factory = sqlite3.Row
    inbox.executescript(INBOX_SCHEMA)
    inbox.execute(
        "INSERT INTO inbox_conversations(tenant_id, conversation_id, mode)"
        " VALUES ('tenant-1', ?, 'ai')",
        (CONVERSATION,),
    )
    inbox.commit()

    seen: list[str] = []
    real = timers.cancel_conversation
    monkeypatch.setattr(
        timers,
        "cancel_conversation",
        lambda conversation_id, *args, **kwargs: (
            seen.append(conversation_id) or real(conversation_id, *args, **kwargs)
        ),
    )
    row = set_mode(inbox, "tenant-1", CONVERSATION, "human")
    assert row["mode"] == "human"
    assert seen == [CONVERSATION]
    assert pending(conn) == []
    inbox.close()


def test_handing_the_thread_back_to_the_ai_keeps_the_timers(tmp_path, monkeypatch):
    conn = store(tmp_path, monkeypatch)
    schedule(conn)
    inbox = sqlite3.connect(tmp_path / "inbox.sqlite")
    inbox.row_factory = sqlite3.Row
    inbox.executescript(INBOX_SCHEMA)
    inbox.execute(
        "INSERT INTO inbox_conversations(tenant_id, conversation_id, mode)"
        " VALUES ('tenant-1', ?, 'human')",
        (CONVERSATION,),
    )
    inbox.commit()

    set_mode(inbox, "tenant-1", CONVERSATION, "ai")
    assert len(pending(conn)) == 1
    inbox.close()


# ------------------------------------------------------- handoff: close -----


def handoff_flow() -> dict[str, Any]:
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e_start"]},
            "hand": {
                "type": "handoff",
                "reason": "caller asks for a human",
                "edge_order": ["e_hand_after", "e_hand_end"],
            },
            "after": {
                "type": "say",
                "message": {"mode": "literal", "text": "Tim melanjutkan."},
                "edge_order": ["e_after_end"],
            },
            "end_after": {"type": "end", "outcome": "success"},
            "end_close": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": "start_node",
                "target": "hand",
                "forward_condition": {"type": "unconditional"},
            },
            "e_hand_after": {
                "source": "hand",
                "target": "after",
                "forward_condition": {
                    "type": "expression",
                    "expr": {"$var": "keep_talking"},
                },
            },
            "e_hand_end": {
                "source": "hand",
                "target": "end_close",
                "forward_condition": {"type": "unconditional"},
            },
            "e_after_end": {
                "source": "after",
                "target": "end_after",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def test_the_handoff_close_decision_clears_the_pending_timers(tmp_path, monkeypatch):
    conn = store(tmp_path, monkeypatch)
    schedule(conn)
    seen: list[str] = []
    real = timers.cancel_conversation
    monkeypatch.setattr(
        handoff_module,
        "cancel_conversation",
        lambda conversation_id: (
            seen.append(conversation_id) or real(conversation_id)
        ),
    )

    graph = compile_graph(
        handoff_flow(), llm=lambda messages, text: True, checkpointer=MemorySaver()
    )
    config = {"configurable": {"thread_id": CONVERSATION}}
    graph.invoke(
        {"messages": [], "node_id": "", "variables": {}, "conversation_id": CONVERSATION},
        config,
        durability="sync",
    )
    resume_handoff_fn(graph, config, {"decision": "close", "note": "spam"})
    assert seen == [CONVERSATION]
    assert pending(conn) == []


# ------------------------------------------------------------- end node -----


def end_flow() -> dict[str, Any]:
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e_start"]},
            "bye": {
                "type": "say",
                "message": {"mode": "literal", "text": "Sampai jumpa."},
                "edge_order": ["e_end"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": "start_node",
                "target": "bye",
                "forward_condition": {"type": "unconditional"},
            },
            "e_end": {
                "source": "bye",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def test_the_end_node_clears_the_pending_timers(tmp_path, monkeypatch):
    conn = store(tmp_path, monkeypatch)
    schedule(conn)
    graph = compile_graph(end_flow(), llm=lambda messages, text: True)
    final = graph.invoke(
        {
            "messages": [],
            "node_id": "",
            "variables": {},
            "conversation_id": CONVERSATION,
        }
    )
    assert final["node_id"] == "end_node"
    assert pending(conn) == []


def test_ending_another_conversation_keeps_this_conversations_timers(tmp_path, monkeypatch):
    conn = store(tmp_path, monkeypatch)
    schedule(conn, conversation_id="someone-else")
    graph = compile_graph(end_flow(), llm=lambda messages, text: True)
    graph.invoke(
        {
            "messages": [],
            "node_id": "",
            "variables": {},
            "conversation_id": CONVERSATION,
        }
    )
    assert len(pending(conn)) == 1


# ------------------------------------------------------------- no-op -------


def test_a_cancel_for_an_unknown_conversation_is_a_no_op(tmp_path, monkeypatch):
    conn = store(tmp_path, monkeypatch)
    schedule(conn)
    assert timers.cancel_conversation("nobody") == 0
    assert len(pending(conn)) == 1


def test_a_cancel_without_a_timer_store_is_a_no_op(tmp_path, monkeypatch):
    path = tmp_path / "missing.sqlite"
    monkeypatch.setenv(timers.STORE_ENV_VAR, str(path))
    assert timers.cancel_conversation(CONVERSATION) == 0
    assert not path.exists()
    assert timers.cancel_conversation("") == 0


def test_a_cancel_drops_only_pending_rows(tmp_path, monkeypatch):
    conn = store(tmp_path, monkeypatch)
    timer = timers.schedule(
        conn,
        conversation_id=CONVERSATION,
        node_id="pause",
        reason="wait",
        due_at=NOW - timedelta(minutes=1),
        payload={"kind": "wait", "target": "after"},
    )
    assert timers.claim(conn, timer["id"], NOW) is not None
    # The fired row is history, not a pending timer.
    assert timers.cancel_conversation(CONVERSATION) == 0

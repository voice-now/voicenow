"""Run-2c5: closing a thread finalizes a paused handoff checkpoint.

A conversation that handed off to a human pauses the graph at its ``handoff``
node. Staff taking over keeps the AI silent (no graph decision), but closing the
thread is terminal: the checkpoint must not stay interrupted forever. The
official close path (``inbox_wa_transitions.set_state`` -> ``closed``) resumes
the pending handoff with ``close``, idempotently and only when a handoff is
actually waiting.
"""
from __future__ import annotations

import json
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from src import inbox_wa
from src import inbox_wa_transitions
from src.flow.graph import compile_graph
from src.flow.graph import close as close_module
from src.flow.graph.close import close_pending_handoff
from src.flow.graph.identity import thread_config, thread_id
from src.flow.graph.session import _deterministic_llm, run_graph_turn
from src.inbox_lifecycle import (
    STATE_AI_HANDLING,
    STATE_CLOSED,
    STATE_HUMAN,
    STATE_NEEDS_HUMAN,
)

TENANT = "11111111-1111-4111-8111-111111111111"
OTHER_TENANT = "22222222-2222-4222-8222-222222222222"
ACTOR = "33333333-3333-4333-8333-333333333333"
CONVERSATION = "628111222333"


def handoff_graph() -> dict[str, Any]:
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e1"]},
            "hand": {
                "type": "handoff",
                "reason": "caller asks for a human",
                "edge_order": ["e2"],
            },
            "after": {
                "type": "say",
                "message": {"mode": "literal", "text": "Tim akan membantu."},
                "edge_order": ["e3"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": "start_node",
                "target": "hand",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "hand",
                "target": "after",
                "forward_condition": {"type": "unconditional"},
            },
            "e3": {
                "source": "after",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def wait_graph() -> dict[str, Any]:
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e1"]},
            "pause": {
                "type": "wait",
                "on_timeout": {
                    "after": {"amount": 15, "unit": "minute"},
                    "target": "timeout",
                },
                "edge_order": ["e2"],
            },
            "after": {
                "type": "say",
                "message": {"mode": "literal", "text": "Lanjut."},
                "edge_order": ["e3"],
            },
            "timeout": {
                "type": "say",
                "message": {"mode": "literal", "text": "Kadaluarsa."},
                "edge_order": ["e4"],
            },
            "end_after": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": "start_node",
                "target": "pause",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "pause",
                "target": "after",
                "forward_condition": {"type": "unconditional"},
            },
            "e3": {
                "source": "after",
                "target": "end_after",
                "forward_condition": {"type": "unconditional"},
            },
            "e4": {
                "source": "timeout",
                "target": "end_after",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def record_for(flow: dict[str, Any], *, tenant_id: str = TENANT) -> dict[str, Any]:
    return {
        "tenant_id": tenant_id,
        "conversation_id": CONVERSATION,
        "channel": "whatsapp",
        "agent_config": {"flow_graph": flow},
    }


def canned(record: dict[str, Any]):
    return lambda sql: json.dumps(record)


def stopped_handoff() -> tuple[InMemorySaver, dict[str, Any]]:
    saver = InMemorySaver()
    state = run_graph_turn(
        handoff_graph(),
        [{"role": "user", "content": "saya mau bicara dengan orang"}],
        tenant_id=TENANT,
        conversation_id=CONVERSATION,
        checkpointer=saver,
    )
    assert state["__interrupt__"]
    return saver, state


def graph_state(saver: InMemorySaver, tenant_id: str = TENANT):
    graph = compile_graph(
        handoff_graph(), llm=_deterministic_llm, checkpointer=saver
    )
    return graph, graph.get_state(thread_config(tenant_id, CONVERSATION))


def test_closing_a_conversation_finalizes_the_pending_handoff():
    saver, _state = stopped_handoff()
    _, before = graph_state(saver)
    assert before.tasks

    report = close_pending_handoff(
        CONVERSATION, checkpointer=saver, query=canned(record_for(handoff_graph()))
    )

    assert report == {
        "tenant_id": TENANT,
        "conversation_id": CONVERSATION,
        "decision": "close",
        "node_id": "end_node",
        "outcome": "success",
    }
    _, after = graph_state(saver)
    assert after.tasks == ()
    assert after.next == ()
    assert after.values["outcome"] == "success"
    assert after.values["handoff_decision"]["decision"] == "close"


def test_closing_twice_is_a_no_op():
    saver, _state = stopped_handoff()
    query = canned(record_for(handoff_graph()))
    assert close_pending_handoff(CONVERSATION, checkpointer=saver, query=query)

    checkpoints_before = len(list(saver.list(thread_config(TENANT, CONVERSATION))))
    assert close_pending_handoff(CONVERSATION, checkpointer=saver, query=query) is None
    assert len(list(saver.list(thread_config(TENANT, CONVERSATION)))) == checkpoints_before


def test_a_paused_wait_is_not_a_handoff_decision():
    saver = InMemorySaver()
    run_graph_turn(
        wait_graph(),
        [{"role": "user", "content": "halo"}],
        tenant_id=TENANT,
        conversation_id=CONVERSATION,
        checkpointer=saver,
        timer=lambda request: None,
    )
    assert (
        close_pending_handoff(
            CONVERSATION, checkpointer=saver, query=canned(record_for(wait_graph()))
        )
        is None
    )

    _, snapshot = graph_state(saver)
    assert snapshot.values["node_id"] == "pause"


def test_an_unknown_conversation_or_a_tenant_without_a_graph_is_a_no_op():
    saver = InMemorySaver()
    assert (
        close_pending_handoff(
            CONVERSATION, checkpointer=saver, query=lambda sql: "null"
        )
        is None
    )
    record = {
        "tenant_id": TENANT,
        "conversation_id": CONVERSATION,
        "agent_config": {},
    }
    assert (
        close_pending_handoff(
            CONVERSATION, checkpointer=saver, query=canned(record)
        )
        is None
    )


def test_the_identity_comes_from_the_stored_record_not_the_caller():
    saver, _state = stopped_handoff()
    # The caller only knows the conversation id; the record supplies the tenant
    # that owns the checkpoint thread.
    report = close_pending_handoff(
        CONVERSATION, checkpointer=saver, query=canned(record_for(handoff_graph()))
    )
    assert report["tenant_id"] == TENANT
    assert thread_id(report["tenant_id"], report["conversation_id"]) == (
        f"{TENANT}:{CONVERSATION}"
    )
    # Another tenant's thread with the same conversation id was never touched.
    other_graph = compile_graph(
        handoff_graph(), llm=_deterministic_llm, checkpointer=saver
    )
    other = other_graph.get_state(thread_config(OTHER_TENANT, CONVERSATION))
    assert other.values == {}


# ------------------------------------------------- official close path ---


def fake_thread(*, state: str, mode: str) -> dict[str, Any]:
    return {
        "conversation_id": CONVERSATION,
        "channel": "whatsapp",
        "mode": mode,
        "state": state,
        "generation": 1,
        "opted_out": False,
        "handoff_reason": None,
        "assignee_id": None,
        "closed_at": None,
    }


def patch_inbox(monkeypatch, *, state: str, target: str) -> None:
    thread = fake_thread(state=state, mode="ai")
    monkeypatch.setattr(inbox_wa, "thread", lambda *a, **k: thread)
    monkeypatch.setattr(inbox_wa, "thread_any", lambda *a, **k: thread)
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


def test_the_official_close_path_finalizes_the_graph(monkeypatch):
    seen: list[tuple[str, dict[str, Any]]] = []

    def fake_close(conversation, **kwargs):
        seen.append((conversation, kwargs))
        return {"decision": "close"}

    monkeypatch.setattr(close_module, "close_pending_handoff", fake_close)
    patch_inbox(monkeypatch, state=STATE_AI_HANDLING, target=STATE_CLOSED)

    row = inbox_wa_transitions.set_state(
        TENANT, CONVERSATION, STATE_CLOSED, actor_id=ACTOR
    )

    assert row["state"] == STATE_CLOSED
    assert seen == [(CONVERSATION, {"tenant_id": TENANT})]


@pytest.mark.parametrize(
    "target", [STATE_HUMAN, STATE_NEEDS_HUMAN], ids=["human", "needs_human"]
)
def test_a_takeover_or_a_fresh_handoff_does_not_finalize_the_graph(monkeypatch, target):
    seen: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(
        close_module,
        "close_pending_handoff",
        lambda conversation, **kwargs: seen.append((conversation, kwargs)),
    )
    patch_inbox(monkeypatch, state=STATE_AI_HANDLING, target=target)

    inbox_wa_transitions.set_state(TENANT, CONVERSATION, target, actor_id=ACTOR)

    assert seen == []


def test_a_broken_finalizer_never_undoes_the_state_change(monkeypatch):
    def explode(conversation, **kwargs):
        raise RuntimeError("graph store down")

    monkeypatch.setattr(close_module, "close_pending_handoff", explode)
    patch_inbox(monkeypatch, state=STATE_AI_HANDLING, target=STATE_CLOSED)

    row = inbox_wa_transitions.set_state(
        TENANT, CONVERSATION, STATE_CLOSED, actor_id=ACTOR
    )

    assert row["state"] == STATE_CLOSED

"""Run-2b handoff: interrupt, resume, close routing and idempotency."""
from __future__ import annotations

import sqlite3
from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

from src.flow.graph import (
    HandoffDecisionError,
    HandoffError,
    GraphError,
    compile_graph,
    pending_handoff,
    resume_handoff,
    validate_graph,
)


def handoff_flow() -> dict[str, Any]:
    """Handoff with a direct success end and an accept path to another end."""
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e_start"]},
            "greet": {
                "type": "say",
                "message": {"mode": "literal", "text": "Halo {nama}"},
                "edge_order": ["e_greet_hand"],
            },
            "hand": {
                "type": "handoff",
                "reason": "caller asks for a human",
                "summary_expr": {"$var": "issue_summary"},
                "edge_order": ["e_hand_after", "e_hand_direct"],
            },
            "after": {
                "type": "say",
                "message": {"mode": "literal", "text": "Tim melanjutkan."},
                "edge_order": ["e_after_end"],
            },
            "end_after": {"type": "end", "outcome": "success"},
            "end_direct": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": "start_node",
                "target": "greet",
                "forward_condition": {"type": "unconditional"},
            },
            "e_greet_hand": {
                "source": "greet",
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
            "e_hand_direct": {
                "source": "hand",
                "target": "end_direct",
                "forward_condition": {"type": "unconditional"},
            },
            "e_after_end": {
                "source": "after",
                "target": "end_after",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def compile_with(flow: dict[str, Any], checkpointer: Any = None) -> Any:
    return compile_graph(flow, llm=lambda messages, text: True, checkpointer=checkpointer)


def test_handoff_requires_a_reason_and_a_valid_summary_expression():
    flow = handoff_flow()
    flow["nodes"]["hand"]["reason"] = ""
    assert any("handoff requires a non-empty 'reason'" in e for e in validate_graph(flow))

    flow = handoff_flow()
    flow["nodes"]["hand"]["summary_expr"] = {"call": []}
    assert any("handoff summary_expr" in e for e in validate_graph(flow))


def test_say_wait_for_user_response_must_be_a_boolean():
    flow = handoff_flow()
    flow["nodes"]["greet"]["wait_for_user_response"] = "yes"
    assert any("wait_for_user_response must be a boolean" in e for e in validate_graph(flow))


def test_handoff_interrupts_and_records_reason_summary_and_node():
    graph = compile_with(handoff_flow(), MemorySaver())
    config = {"configurable": {"thread_id": "h-interrupt"}}
    values = {"messages": [], "variables": {"nama": "Budi", "issue_summary": "meja"}}

    stopped = graph.invoke(values, config, durability="sync")
    assert stopped["__interrupt__"]
    assert pending_handoff(graph, config) == {
        "reason": "caller asks for a human",
        "summary": "meja",
        "node_id": "hand",
    }
    # The request is already in the stopped checkpoint, before the accept path.
    assert stopped["node_id"] == "hand"
    assert stopped["handoff"] == {
        "reason": "caller asks for a human",
        "summary": "meja",
        "node_id": "hand",
    }
    assert [m["content"] for m in stopped["messages"]] == ["Halo Budi"]


def test_accept_continues_along_the_outgoing_edges_and_records_the_note():
    graph = compile_with(handoff_flow(), MemorySaver())
    config = {"configurable": {"thread_id": "h-accept"}}
    graph.invoke(
        {
            "messages": [],
            "variables": {
                "nama": "Budi",
                "issue_summary": "meja",
                "keep_talking": True,
            },
        },
        config,
        durability="sync",
    )
    final = resume_handoff(graph, config, {"decision": "accept", "note": "saya bantu"})
    assert final["node_id"] == "end_after"
    assert final["handoff_decision"] == {
        "node_id": "hand",
        "decision": "accept",
        "note": "saya bantu",
    }
    assert final["handoffs"]["hand"]["decision"] == "accept"
    assert final["variables"]["handoff_note"] == "saya bantu"
    assert [m["content"] for m in final["messages"]] == [
        "Halo Budi",
        "Tim melanjutkan.",
    ]


def test_close_routes_to_the_nearest_success_end_and_skips_the_accept_path():
    graph = compile_with(handoff_flow(), MemorySaver())
    config = {"configurable": {"thread_id": "h-close"}}
    graph.invoke(
        {
            "messages": [],
            "variables": {"nama": "Budi", "issue_summary": "spam", "keep_talking": True},
        },
        config,
        durability="sync",
    )
    final = resume_handoff(graph, config, {"decision": "close", "note": "spam"})
    assert final["node_id"] == "end_direct"
    assert final["outcome"] == "success"
    assert final["variables"]["handoff_note"] == "spam"
    assert "Tim melanjutkan." not in [m["content"] for m in final["messages"]]


def test_resuming_twice_with_the_same_decision_is_a_no_op():
    graph = compile_with(handoff_flow(), MemorySaver())
    config = {"configurable": {"thread_id": "h-idempotent"}}
    graph.invoke(
        {"messages": [], "variables": {"nama": "Budi", "keep_talking": True}},
        config,
        durability="sync",
    )
    first = resume_handoff(graph, config, {"decision": "accept", "note": "ok"})
    second = resume_handoff(graph, config, {"decision": "accept", "note": "ok"})
    assert second == first
    assert len(second["messages"]) == 2


def test_a_second_resume_with_a_different_decision_is_rejected_plainly():
    graph = compile_with(handoff_flow(), MemorySaver())
    config = {"configurable": {"thread_id": "h-conflict"}}
    graph.invoke(
        {"messages": [], "variables": {"nama": "Budi", "keep_talking": True}},
        config,
        durability="sync",
    )
    resume_handoff(graph, config, {"decision": "accept", "note": "ok"})
    with pytest.raises(HandoffDecisionError) as excinfo:
        resume_handoff(graph, config, {"decision": "close", "note": "late"})
    message = str(excinfo.value)
    assert "already resumed" in message
    assert "cannot be changed" in message
    assert "accept" in message and "close" in message


def test_resume_without_a_pending_handoff_and_with_a_bad_decision():
    graph = compile_with(handoff_flow(), MemorySaver())
    config = {"configurable": {"thread_id": "h-nothing"}}
    with pytest.raises(HandoffError, match="not waiting"):
        resume_handoff(graph, config, {"decision": "accept"})

    graph.invoke(
        {"messages": [], "variables": {"nama": "Budi", "keep_talking": True}},
        config,
        durability="sync",
    )
    with pytest.raises(HandoffError, match='"accept" or "close"'):
        resume_handoff(graph, config, {"decision": "maybe"})


def test_handoff_survives_reopening_the_sqlite_checkpoint(tmp_path):
    db = tmp_path / "handoff.sqlite"
    flow = handoff_flow()
    config = {"configurable": {"thread_id": "h-restart"}}
    values = {
        "messages": [],
        "variables": {"nama": "Budi", "issue_summary": "meja", "keep_talking": True},
    }

    first = sqlite3.connect(db, check_same_thread=False)
    try:
        saver = SqliteSaver(first)
        saver.setup()
        graph = compile_with(flow, saver)
        graph.invoke(values, config, durability="sync")
        assert pending_handoff(graph, config)["node_id"] == "hand"
    finally:
        first.close()

    second = sqlite3.connect(db, check_same_thread=False)
    try:
        saver = SqliteSaver(second)
        saver.setup()
        graph = compile_with(flow, saver)
        assert pending_handoff(graph, config)["node_id"] == "hand"
        final = resume_handoff(graph, config, {"decision": "accept", "note": "ok"})
        assert final["node_id"] == "end_after"
        assert final["handoff_decision"]["decision"] == "accept"
    finally:
        second.close()


def test_compiling_an_invalid_handoff_reports_the_reason():
    flow = handoff_flow()
    flow["nodes"]["hand"]["reason"] = ""
    with pytest.raises(GraphError) as excinfo:
        compile_with(flow)
    assert any("handoff requires a non-empty 'reason'" in e for e in excinfo.value.errors)

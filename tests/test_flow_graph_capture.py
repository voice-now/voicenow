"""Run-2c1 capture: a node reads answers with the legacy extractor.

The point of these tests is that the adapter does not grow its own date, time
or number parser. Every expectation is computed by calling
``src.flow.runtime.extract_values`` - the same object the legacy runtime uses -
and the identity test makes a future fork impossible.
"""
from __future__ import annotations

from typing import Any

import pytest

from src.flow import runtime as legacy_runtime
from src.flow.graph import START_NODE_ID, compile_graph
from src.flow.graph import compile as graph_compile

NODE_ID = "ask"


def capture_flow(node: dict[str, Any], key: str = "booking_date") -> dict[str, Any]:
    """start -> <node with capture> -> answered/unanswered ends."""
    answered = {"neq": [{"$var": key}, None]}
    return {
        "version": 2,
        "nodes": {
            START_NODE_ID: {"type": "start", "edge_order": ["e_start"]},
            NODE_ID: {**node, "edge_order": ["e_yes", "e_no"]},
            "answered_end": {"type": "end", "outcome": "success"},
            "unanswered_end": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": START_NODE_ID,
                "target": NODE_ID,
                "forward_condition": {"type": "unconditional"},
            },
            "e_yes": {
                "source": NODE_ID,
                "target": "answered_end",
                "forward_condition": {"type": "expression", "expr": answered},
            },
            "e_no": {
                "source": NODE_ID,
                "target": "unanswered_end",
                "forward_condition": {
                    "type": "expression",
                    "expr": {"not": [answered]},
                },
            },
        },
    }


def run_capture(
    node: dict[str, Any],
    text: str | None,
    *,
    variables: dict[str, Any] | None = None,
    key: str = "booking_date",
) -> dict[str, Any]:
    graph = compile_graph(
        capture_flow(node, key), llm=lambda messages, prompt: "", notifier=None
    )
    messages = [] if text is None else [{"role": "user", "content": text}]
    return graph.invoke(
        {
            "messages": messages,
            "node_id": "",
            "variables": dict(variables or {}),
        }
    )


def expected(field: dict[str, Any], text: str, key: str) -> dict[str, str]:
    """What the legacy runtime would read, using the legacy field spelling."""
    legacy_field = dict(field)
    legacy_field["type"] = legacy_field.pop("kind", legacy_field.get("type", "text"))
    return legacy_runtime.extract_values(
        {"fields": [legacy_field]}, text, [key]
    )


def test_capture_uses_the_legacy_extractor_object():
    # A re-implementation in the graph package would make these different.
    assert graph_compile.extract_values is legacy_runtime.extract_values


@pytest.mark.parametrize(
    ("field", "text", "key"),
    [
        ({"key": "booking_date", "kind": "date", "ask": "Which date?"}, "besok", "booking_date"),
        ({"key": "booking_time", "kind": "time", "ask": "What time?"}, "jam 7 malam", "booking_time"),
        (
            {"key": "pax", "kind": "number", "unit": "orang", "ask": "How many?"},
            "empat orang",
            "pax",
        ),
        ({"key": "note", "kind": "text", "ask": "Any note?"}, "Rina", "note"),
        (
            {
                "key": "pick",
                "kind": "choice",
                "options": ["Tetap datang", "Batal"],
                "ask": "Attend or cancel?",
            },
            "Batal",
            "pick",
        ),
        ({"key": "attend", "kind": "yesno", "ask": "Still coming?"}, "iya", "attend"),
    ],
)
def test_capture_matches_the_legacy_extractor_for_every_kind(
    field: dict[str, Any], text: str, key: str
) -> None:
    node = {"type": "prompt_agent", "capture": [field]}
    final = run_capture(node, text, key=key)
    wanted = expected(field, text, key).get(key)
    values = final["variables"]
    if wanted is None:
        assert key not in values
    else:
        assert values[key] == wanted


def test_the_answered_edge_fires_in_the_same_turn():
    node = {
        "type": "prompt_agent",
        "additional_prompt": "Ask for the booking date.",
        "capture": [{"key": "booking_date", "kind": "date", "ask": "Which date?"}],
    }
    final = run_capture(node, "besok")
    assert final["variables"]["booking_date"] == "besok"
    assert final["node_id"] == "answered_end"


def test_an_unanswered_turn_leaves_the_key_absent_not_null():
    node = {
        "type": "prompt_agent",
        "capture": [{"key": "booking_date", "kind": "date", "ask": "Which date?"}],
    }
    final = run_capture(node, "saya belum tahu")
    assert "booking_date" not in final["variables"]
    assert final["variables"].get("booking_date") is None
    assert final["node_id"] == "unanswered_end"


def test_capture_does_not_overwrite_an_existing_value_with_garbage():
    node = {
        "type": "prompt_agent",
        "capture": [{"key": "booking_date", "kind": "date", "ask": "Which date?"}],
    }
    final = run_capture(node, "saya belum tahu", variables={"booking_date": "kemarin"})
    assert final["variables"]["booking_date"] == "kemarin"


def test_a_turn_without_a_user_message_captures_nothing():
    node = {
        "type": "prompt_agent",
        "capture": [{"key": "booking_date", "kind": "date", "ask": "Which date?"}],
    }
    final = run_capture(node, None)
    assert "booking_date" not in final["variables"]
    assert final["node_id"] == "unanswered_end"


def test_say_can_capture_before_it_renders_its_template():
    node = {
        "type": "say",
        "message": {"mode": "literal", "text": "Tanggal: {booking_date}"},
        "capture": [{"key": "booking_date", "kind": "date", "ask": "Which date?"}],
    }
    final = run_capture(node, "besok")
    assert final["variables"]["booking_date"] == "besok"
    assert [
        message
        for message in final["messages"]
        if message.get("role") == "assistant"
    ] == [{"role": "assistant", "content": "Tanggal: besok"}]
    assert final["node_id"] == "answered_end"


def test_the_latest_user_message_is_the_incoming_answer():
    node = {
        "type": "prompt_agent",
        "capture": [{"key": "booking_date", "kind": "date", "ask": "Which date?"}],
    }
    graph = compile_graph(
        capture_flow(node), llm=lambda messages, prompt: "", notifier=None
    )
    final = graph.invoke(
        {
            "messages": [
                {"role": "user", "content": "halo"},
                {"role": "assistant", "content": "Which date?"},
                {"role": "user", "content": "besok"},
            ],
            "node_id": "",
            "variables": {},
        }
    )
    assert final["variables"]["booking_date"] == "besok"

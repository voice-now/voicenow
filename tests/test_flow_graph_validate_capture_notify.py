"""Run-2c1 validator rules for capture and the say channel."""
from __future__ import annotations

import json
from pathlib import Path

from src.flow.graph import START_NODE_ID, validate_graph

ROOT = Path(__file__).resolve().parents[1]


def base_flow() -> dict:
    """start -> say -> prompt_agent -> end, with one of each field under test."""
    return {
        "version": 2,
        "nodes": {
            START_NODE_ID: {"type": "start", "edge_order": ["e1"]},
            "greet": {
                "type": "say",
                "message": {"mode": "literal", "text": "Halo"},
                "edge_order": ["e2"],
            },
            "agent": {
                "type": "prompt_agent",
                "additional_prompt": "Ask for the booking date.",
                "edge_order": ["e3"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": START_NODE_ID,
                "target": "greet",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "greet",
                "target": "agent",
                "forward_condition": {"type": "unconditional"},
            },
            "e3": {
                "source": "agent",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


CAPTURE = [{"key": "booking_date", "kind": "date", "ask": "Which date?"}]


def test_capture_on_say_and_prompt_agent_is_valid():
    flow = base_flow()
    flow["nodes"]["greet"]["capture"] = list(CAPTURE)
    flow["nodes"]["agent"]["capture"] = list(CAPTURE)
    assert validate_graph(flow) == []


def test_capture_on_an_unsupported_node_type_names_the_type():
    for node_id, node_type in (
        (START_NODE_ID, "start"),
        ("end_node", "end"),
    ):
        flow = base_flow()
        flow["nodes"][node_id]["capture"] = list(CAPTURE)
        messages = validate_graph(flow)
        assert any(
            "capture is not supported on node type" in message
            and f"'{node_type}'" in message
            for message in messages
        ), (node_id, messages)


def test_channel_accepts_customer_and_team_only():
    for channel in ("customer", "team"):
        flow = base_flow()
        flow["nodes"]["greet"]["channel"] = channel
        assert validate_graph(flow) == []

    flow = base_flow()
    flow["nodes"]["greet"]["channel"] = "sms"
    messages = validate_graph(flow)
    assert any(
        "channel must be one of customer, team" in message and "'sms'" in message
        for message in messages
    ), messages


def test_capture_rejects_an_unknown_kind():
    flow = base_flow()
    flow["nodes"]["agent"]["capture"] = [{"key": "booking_date", "kind": "planet"}]
    messages = validate_graph(flow)
    assert any("kind must be one of" in message and "planet" in message for message in messages)


def test_capture_requires_a_key():
    flow = base_flow()
    flow["nodes"]["agent"]["capture"] = [{"kind": "date"}]
    messages = validate_graph(flow)
    assert any("requires a non-empty 'key'" in message for message in messages)


def test_shared_graph_schema_declares_capture_and_the_channel_enum():
    document = json.loads(
        (ROOT / "shared" / "agent-flow.graph.schema.json").read_text(encoding="utf-8")
    )
    say = document["$defs"]["sayNode"]["properties"]
    prompt = document["$defs"]["promptAgentNode"]["properties"]
    capture_field = document["$defs"]["captureField"]

    assert say["channel"]["enum"] == ["customer", "team"]
    assert "capture" in say and "capture" in prompt
    assert capture_field["required"] == ["key", "kind"]
    assert "date" in capture_field["properties"]["kind"]["enum"]

"""Run-1 graph validator: one test per semantic rule in the spec."""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from src.flow.graph import NODE_TYPES, START_NODE_ID, validate_graph

ROOT = Path(__file__).resolve().parents[1]


def base_flow() -> dict:
    """A minimal valid graph: start -> say -> prompt_agent -> end."""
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
                "additional_prompt": "Jawab pertanyaan jam buka.",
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
                "forward_condition": {"type": "llm", "sentence": "Perlu agen?"},
            },
            "e3": {
                "source": "agent",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def errors_for(flow: dict) -> list[str]:
    return validate_graph(flow)


def test_shared_graph_schema_is_version_2_and_matches_the_validator():
    doc = json.loads(
        (ROOT / "shared" / "agent-flow.graph.schema.json").read_text(encoding="utf-8")
    )
    assert doc["title"] == "Alur agen (graf) versi 2"
    assert doc["properties"]["version"]["const"] == 2
    node_types = {
        doc["$defs"][variant["$ref"].rsplit("/", 1)[-1]]["properties"]["type"]["const"]
        for variant in doc["$defs"]["node"]["oneOf"]
    }
    assert node_types == set(NODE_TYPES)
    conditions = {
        doc["$defs"][variant["$ref"].rsplit("/", 1)[-1]]["properties"]["type"]["const"]
        for variant in doc["$defs"]["condition"]["oneOf"]
    }
    assert conditions == {"unconditional", "llm", "expression"}
    # Every node type may carry the editor's optional position, defined once.
    for variant in doc["$defs"]["node"]["oneOf"]:
        definition = doc["$defs"][variant["$ref"].rsplit("/", 1)[-1]]
        assert definition["properties"]["position"] == {"$ref": "#/$defs/position"}
    position = doc["$defs"]["position"]
    assert position["required"] == ["x", "y"]
    assert position["additionalProperties"] is False
    assert position["properties"]["x"]["type"] == "number"
    assert position["properties"]["y"]["type"] == "number"
    # The legacy version-1 document stays untouched.
    legacy = json.loads(
        (ROOT / "shared" / "agent-flow.schema.json").read_text(encoding="utf-8")
    )
    assert legacy["properties"]["version"]["enum"] == [1]


def test_valid_flow_has_no_errors():
    assert errors_for(base_flow()) == []


def test_position_is_accepted_and_absent_means_automatic_layout():
    flow = base_flow()
    assert errors_for(flow) == [], "existing documents without positions keep working"

    flow["nodes"]["start_node"]["position"] = {"x": 0, "y": 0}
    flow["nodes"]["greet"]["position"] = {"x": 240, "y": 208}
    flow["nodes"]["end_node"]["position"] = {"x": 480, "y": 416}
    assert errors_for(flow) == []


def test_position_rejects_wrong_shapes_with_the_node_id():
    cases = [
        ("not-an-object", "position must be an object with x and y"),
        ({"x": 12}, "position.y must be a finite number"),
        ({"y": 12}, "position.x must be a finite number"),
        ({"x": "12", "y": 0}, "position.x must be a finite number"),
        ({"x": True, "y": 0}, "position.x must be a finite number"),
        ({"x": 1, "y": 2, "z": 3}, "position has unknown key(s) 'z'"),
        ({"x": float("nan"), "y": 0}, "position.x must be a finite number"),
        ({"x": float("inf"), "y": 0}, "position.x must be a finite number"),
    ]
    for position, expected in cases:
        flow = base_flow()
        flow["nodes"]["greet"]["position"] = position
        messages = errors_for(flow)
        assert any(
            "'greet'" in message and expected in message for message in messages
        ), (position, messages)


def test_position_round_trips_byte_identically():
    flow = base_flow()
    for index, node_id in enumerate(["start_node", "greet", "agent", "end_node"]):
        flow["nodes"][node_id]["position"] = {"x": index * 240, "y": index * 208}
    raw = json.dumps(flow, indent=2, ensure_ascii=False)

    loaded = json.loads(raw)
    assert validate_graph(loaded) == []
    assert json.dumps(loaded, indent=2, ensure_ascii=False) == raw


def test_version_must_be_2():
    flow = base_flow()
    flow["version"] = 1
    assert any("must be 2" in e for e in errors_for(flow))


def test_exactly_one_start_node_named_start_node():
    no_start = base_flow()
    no_start["nodes"][START_NODE_ID]["type"] = "say"
    no_start["nodes"][START_NODE_ID]["message"] = {"mode": "literal", "text": "x"}
    assert any("exactly one start node" in e for e in errors_for(no_start))

    two_starts = base_flow()
    two_starts["nodes"]["start_dua"] = {"type": "start"}
    assert any("exactly one start node" in e for e in errors_for(two_starts))

    renamed = base_flow()
    renamed["nodes"]["mulai"] = renamed["nodes"].pop(START_NODE_ID)
    for edge in renamed["edges"].values():
        if edge["source"] == START_NODE_ID:
            edge["source"] = "mulai"
    assert any("must be named 'start_node'" in e for e in errors_for(renamed))


def test_at_least_one_end_node_is_required():
    flow = base_flow()
    del flow["nodes"]["end_node"]
    flow["nodes"]["agent"]["edge_order"] = []
    del flow["edges"]["e3"]
    assert any("at least one end node" in e for e in errors_for(flow))


def test_edges_must_reference_existing_nodes():
    flow = base_flow()
    flow["edges"]["e3"]["target"] = "missing"
    messages = errors_for(flow)
    assert any("target 'missing' is not a node" in e for e in messages)

    flow = base_flow()
    flow["edges"]["e3"]["source"] = "missing"
    assert any("source 'missing' is not a node" in e for e in errors_for(flow))

    flow = base_flow()
    flow["edges"]["e3"]["target"] = 5
    assert any("target must be a non-empty string" in e for e in errors_for(flow))


def test_one_edge_per_node_pair_and_no_self_edges():
    duplicate = base_flow()
    duplicate["edges"]["e4"] = {
        "source": "greet",
        "target": "agent",
        "forward_condition": {"type": "unconditional"},
    }
    duplicate["nodes"]["greet"]["edge_order"] = ["e2", "e4"]
    assert any("duplicate edge" in e for e in errors_for(duplicate))

    reverse = base_flow()
    reverse["edges"]["e4"] = {
        "source": "agent",
        "target": "greet",
        "forward_condition": {"type": "unconditional"},
    }
    reverse["nodes"]["agent"]["edge_order"] = ["e3", "e4"]
    assert errors_for(reverse) == []

    self_edge = base_flow()
    self_edge["edges"]["e2"]["target"] = "greet"
    assert any("self edges are not allowed" in e for e in errors_for(self_edge))


def test_edge_order_lists_exactly_the_outgoing_edges():
    missing = base_flow()
    missing["nodes"]["greet"]["edge_order"] = []
    assert any("edge_order is missing outgoing edge" in e for e in errors_for(missing))

    extra = base_flow()
    extra["nodes"]["greet"]["edge_order"] = ["e2", "e1"]
    assert any("not outgoing from this node" in e for e in errors_for(extra))

    repeated = deepcopy(base_flow())
    repeated["nodes"]["greet"]["edge_order"] = ["e2", "e2"]
    assert any("edge_order repeats" in e for e in errors_for(repeated))


def test_conditions_accept_expression_and_reject_unknown_or_incomplete_ones():
    assert errors_for(base_flow()) == []
    expression = base_flow()
    expression["edges"]["e2"]["forward_condition"] = {
        "type": "expression",
        "expr": {"eq": [{"$var": "tier"}, "gold"]},
    }
    assert errors_for(expression) == []

    no_expr = base_flow()
    no_expr["edges"]["e2"]["forward_condition"] = {"type": "expression"}
    assert any("requires an 'expr'" in e for e in errors_for(no_expr))

    unknown = base_flow()
    unknown["edges"]["e2"]["forward_condition"] = {"type": "magic"}
    assert any("unknown condition type 'magic'" in e for e in errors_for(unknown))

    no_sentence = base_flow()
    no_sentence["edges"]["e2"]["forward_condition"] = {"type": "llm"}
    assert any("requires a sentence" in e for e in errors_for(no_sentence))


def test_unknown_node_type_is_rejected_with_its_name():
    flow = base_flow()
    flow["nodes"]["agent"]["type"] = "teleport"
    messages = errors_for(flow)
    assert any("unknown node type 'teleport'" in e for e in messages), messages


def test_say_prompt_mode_parses_but_waits_for_run_2():
    flow = base_flow()
    flow["nodes"]["greet"]["message"] = {"mode": "prompt", "text": "Halo?"}
    messages = errors_for(flow)
    assert any("'prompt'" in e and "run 2" in e for e in messages), messages


def test_every_node_must_be_reachable_from_start():
    flow = base_flow()
    flow["nodes"]["orphan"] = {"type": "end", "outcome": "success"}
    messages = errors_for(flow)
    assert any("'orphan': unreachable from 'start_node'" in e for e in messages), messages


def test_every_node_must_reach_an_end():
    flow = base_flow()
    flow["nodes"]["sink"] = {
        "type": "say",
        "message": {"mode": "literal", "text": "x"},
    }
    flow["edges"]["e_sink"] = {
        "source": "greet",
        "target": "sink",
        "forward_condition": {"type": "unconditional"},
    }
    flow["nodes"]["greet"]["edge_order"] = ["e2", "e_sink"]
    messages = errors_for(flow)
    assert any("'sink': cannot reach an end node" in e for e in messages), messages

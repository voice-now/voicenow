"""``tool`` nodes: injection, state writes, failure policies and timeouts."""
from __future__ import annotations

import time

import pytest

from src.flow.graph import GraphError, ToolSpec, compile_graph, validate_graph

START = "start_node"


def tool_flow(**overrides) -> dict:
    node = {
        "type": "tool",
        "tool": "lookup_order",
        "arguments": {"order_id": {"$var": "order_id"}},
        "result_key": "order",
        "edge_order": ["e_tool_end"],
    }
    node.update(overrides)
    return {
        "version": 2,
        "nodes": {
            START: {"type": "start", "edge_order": ["e_start_tool"]},
            "lookup": node,
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start_tool": {
                "source": START,
                "target": "lookup",
                "forward_condition": {"type": "unconditional"},
            },
            "e_tool_end": {
                "source": "lookup",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def run_flow(flow: dict, tools: dict, variables: dict | None = None) -> dict:
    graph = compile_graph(
        flow,
        llm=lambda messages, text: pytest.fail("a tool node must not call the model"),
        tools=tools,
    )
    return graph.invoke(
        {"messages": [], "node_id": "", "variables": variables or {}}
    )


def test_tool_success_writes_the_result_to_variables():
    seen: list[dict] = []

    def lookup_order(order_id):
        seen.append({"order_id": order_id})
        return {"id": order_id, "status": "paid"}

    registry = {"lookup_order": {"callable": lookup_order, "timeout": 1}}
    final = run_flow(tool_flow(), registry, {"order_id": "A-17"})
    assert final["node_id"] == "end_node"
    assert final["variables"]["order"] == {"id": "A-17", "status": "paid"}
    assert seen == [{"order_id": "A-17"}]
    assert "stop_reason" not in final


def test_arguments_accept_literals_and_nested_variable_references():
    captured: dict = {}

    def lookup_order(**kwargs):
        captured.update(kwargs)
        return "ok"

    flow = tool_flow(
        arguments={
            "order_id": {"$var": "order_id"},
            "limit": 3,
            "filter": {"channel": "wa", "tag": {"$var": "tag"}},
        }
    )
    final = run_flow(
        flow,
        {"lookup_order": ToolSpec(lookup_order, 1.0)},
        {"order_id": "A-17", "tag": "vip"},
    )
    assert captured == {
        "order_id": "A-17",
        "limit": 3,
        "filter": {"channel": "wa", "tag": "vip"},
    }
    assert final["variables"]["order"] == "ok"


def test_tool_failure_continue_writes_an_error_and_finishes():
    def lookup_order(order_id):
        raise ValueError(f"no order {order_id}")

    final = run_flow(
        tool_flow(), {"lookup_order": lookup_order}, {"order_id": "missing"}
    )
    assert final["node_id"] == "end_node"
    assert final["variables"]["order"]["error"] == "ValueError"
    assert "no order missing" in final["variables"]["order"]["message"]
    assert final["variables"]["order"]["message"].endswith(".")
    assert "stop_reason" not in final


def test_tool_failure_stop_ends_at_the_tool_node_with_a_reason():
    def lookup_order(order_id):
        raise RuntimeError("upstream unavailable")

    final = run_flow(
        tool_flow(on_error="stop"),
        {"lookup_order": lookup_order},
        {"order_id": "A-17"},
    )
    assert final["node_id"] == "lookup"
    assert final["stop_reason"] == "tool_error:lookup_order"
    assert final["variables"]["order"] == {
        "error": "RuntimeError",
        "message": "The tool 'lookup_order' failed with RuntimeError: "
        "upstream unavailable.",
    }
    assert final["messages"] == []


def test_tool_timeout_is_reported_as_a_failure_not_a_hang():
    def slow(order_id):
        time.sleep(0.3)
        return "late"

    started = time.monotonic()
    final = run_flow(
        tool_flow(),
        {"lookup_order": {"callable": slow, "timeout": 0.02}},
        {"order_id": "A-17"},
    )
    elapsed = time.monotonic() - started
    assert elapsed < 1.0
    assert final["node_id"] == "end_node"
    assert final["variables"]["order"]["error"] == "TimeoutError"
    assert "timed out after 0.02 seconds" in final["variables"]["order"]["message"]


def test_tool_timeout_with_stop_ends_the_graph():
    def slow(order_id):
        time.sleep(0.3)
        return "late"

    final = run_flow(
        tool_flow(on_error="stop"),
        {"lookup_order": {"callable": slow, "timeout": 0.02}},
        {"order_id": "A-17"},
    )
    assert final["node_id"] == "lookup"
    assert final["stop_reason"] == "tool_error:lookup_order"
    assert final["variables"]["order"]["error"] == "TimeoutError"


def test_result_key_defaults_to_tool_result():
    flow = tool_flow()
    del flow["nodes"]["lookup"]["result_key"]
    final = run_flow(flow, {"lookup_order": lambda order_id: order_id}, {"order_id": "A"})
    assert final["variables"]["tool_result"] == "A"
    assert "order" not in final["variables"]


def test_unknown_tool_name_is_a_validation_error_with_the_name():
    with pytest.raises(GraphError) as excinfo:
        compile_graph(
            tool_flow(tool="missing_tool"), llm=lambda messages, text: True, tools={}
        )
    message = str(excinfo.value)
    assert "unknown tool 'missing_tool'" in message
    assert any("missing_tool" in error for error in excinfo.value.errors)

    assert any(
        "missing_tool" in error
        for error in validate_graph(tool_flow(tool="missing_tool"), tools={})
    )


def test_tool_node_requires_a_name_and_a_valid_on_error():
    no_name = tool_flow()
    no_name["nodes"]["lookup"]["tool"] = ""
    assert any(
        "requires a non-empty 'tool' name" in error
        for error in validate_graph(no_name)
    )

    bad_policy = tool_flow(on_error="retry")
    assert any(
        "on_error must be one of" in error
        for error in validate_graph(bad_policy)
    )


def test_bad_registry_entry_is_a_compile_error():
    with pytest.raises(GraphError, match="registry entry"):
        compile_graph(
            tool_flow(), llm=lambda messages, text: True, tools={"lookup_order": 7}
        )

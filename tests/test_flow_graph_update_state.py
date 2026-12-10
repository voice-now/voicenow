"""``update_state`` nodes: ordered assignments, warnings, and the 50 cap."""
from __future__ import annotations

import pytest

from src.flow.graph import GraphError, compile_graph, validate_graph


def update_flow(updates: list[dict]) -> dict:
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e_start"]},
            "update": {
                "type": "update_state",
                "updates": updates,
                "edge_order": ["e_end"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": "start_node",
                "target": "update",
                "forward_condition": {"type": "unconditional"},
            },
            "e_end": {
                "source": "update",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def run_updates(updates: list[dict], variables: dict) -> dict:
    graph = compile_graph(
        update_flow(updates),
        llm=lambda messages, text: pytest.fail("update_state must not call the model"),
    )
    return graph.invoke(
        {"messages": [], "node_id": "", "variables": dict(variables)}
    )


def test_updates_apply_in_order_and_see_earlier_updates():
    updates = [
        {"key": "count", "expr": {"$var": "start"}},
        {"key": "double", "expr": {"add": [{"$var": "count"}, {"$var": "count"}]}},
        {"key": "count", "expr": {"add": [{"$var": "count"}, 1]}},
    ]
    final = run_updates(updates, {"start": 3})
    assert final["node_id"] == "end_node"
    # double saw count=3, then count moved to 4.
    assert final["variables"]["count"] == 4
    assert final["variables"]["double"] == 6


def test_expression_values_and_literals_land_in_variables():
    updates = [
        {"key": "customer_name", "expr": {"$var": "name"}},
        {"key": "is_vip", "expr": {"eq": [{"$var": "tier"}, "gold"]}},
        {"key": "greeting", "expr": "Halo"},
        {"key": "missing", "expr": {"$var": "not_there"}},
    ]
    final = run_updates(updates, {"name": "Ayu", "tier": "gold"})
    assert final["variables"]["customer_name"] == "Ayu"
    assert final["variables"]["is_vip"] is True
    assert final["variables"]["greeting"] == "Halo"
    assert final["variables"]["missing"] is None
    assert "warnings" not in final


def test_runtime_failure_writes_null_and_a_warning_instead_of_crashing():
    updates = [
        {"key": "ratio", "expr": {"div": [{"$var": "total"}, {"$var": "zero"}]}},
        {"key": "after", "expr": {"$var": "ratio"}},
    ]
    final = run_updates(updates, {"total": 10, "zero": 0})
    assert final["node_id"] == "end_node"
    assert final["variables"]["ratio"] is None
    # A later assignment in the same node sees the null that was written.
    assert final["variables"]["after"] is None
    assert len(final["warnings"]) == 1
    assert "'ratio'" in final["warnings"][0]
    assert "divides by zero" in final["warnings"][0]


def test_incomparable_runtime_value_writes_null_and_a_warning():
    updates = [{"key": "rank", "expr": {"gt": [{"$var": "name"}, 3]}}]
    final = run_updates(updates, {"name": "Ayu"})
    assert final["variables"]["rank"] is None
    assert "cannot compare" in final["warnings"][0]


def test_more_than_fifty_updates_is_a_validation_error_with_the_count():
    updates = [{"key": f"key_{index}", "expr": index} for index in range(51)]
    with pytest.raises(GraphError) as excinfo:
        compile_graph(update_flow(updates), llm=lambda messages, text: True)
    message = str(excinfo.value)
    assert "at most 50" in message
    assert "51" in message


def test_exactly_fifty_updates_are_accepted_and_applied():
    updates = [{"key": f"key_{index}", "expr": index} for index in range(50)]
    final = run_updates(updates, {})
    assert final["variables"] == {f"key_{index}": index for index in range(50)}


def test_statically_bad_expression_is_a_validation_error():
    bad_key = validate_graph(
        update_flow([{"key": "x", "expr": {"call": []}}])
    )
    assert any('unsupported expression key: "call"' in error for error in bad_key)

    div_zero = validate_graph(
        update_flow([{"key": "x", "expr": {"div": [1, 0]}}])
    )
    assert any("divides by zero" in error for error in div_zero)


def test_assignment_without_expr_is_a_validation_error():
    errors = validate_graph(update_flow([{"key": "x"}]))
    assert any("requires an 'expr'" in error for error in errors)

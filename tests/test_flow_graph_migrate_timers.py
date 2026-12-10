"""Run-2c3 migration: the legacy time fields become graph timers."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from src.flow.graph import validate_graph
from src.flow.graph.migrate import migrate_steps_document

NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)


def steps(*items: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": "timed steps",
        "trigger": {"type": "request_new"},
        "steps": list(items),
    }


def only_decision(result: Any) -> list[str]:
    return [
        f"{item.get('decision') or ''}: {item.get('reason') or ''}"
        for item in result.decisions
    ]


def test_a_wait_step_becomes_a_wait_node_with_its_own_timer():
    result = migrate_steps_document(
        steps(
            {"id": "w1", "type": "wait", "mode": "for", "amount": 5, "unit": "menit"},
            {"id": "m1", "type": "message", "text": "Halo"},
        )
    )
    document = result.document
    node = document["nodes"]["w1"]
    assert node["type"] == "wait"
    assert node["on_timeout"] == {
        "after": {"amount": 5, "unit": "minute"},
        "target": "m1",
    }
    # The normal lane (the customer answers before the timer) still continues.
    edges = [document["edges"][edge_id] for edge_id in node["edge_order"]]
    assert [(edge["target"], edge["forward_condition"]["type"]) for edge in edges] == [
        ("m1", "unconditional")
    ]
    assert validate_graph(document) == []


def test_the_timer_target_is_the_next_step_even_at_the_end_of_the_chain():
    document = migrate_steps_document(
        steps({"id": "w1", "type": "wait", "amount": 2, "unit": "jam"})
    ).document
    assert document["nodes"]["w1"]["on_timeout"] == {
        "after": {"amount": 2, "unit": "hour"},
        "target": "end_node",
    }
    assert validate_graph(document) == []


def test_a_fractional_amount_is_converted_to_whole_seconds_not_rounded():
    document = migrate_steps_document(
        steps(
            {"id": "w1", "type": "wait", "amount": 1.5, "unit": "jam"},
            {"id": "m1", "type": "message", "text": "Lanjut"},
        )
    ).document
    assert document["nodes"]["w1"]["on_timeout"]["after"] == {
        "amount": 5400,
        "unit": "second",
    }


def test_a_wait_in_an_unknown_unit_is_reported_instead_of_scheduled():
    result = migrate_steps_document(
        steps({"id": "w1", "type": "wait", "amount": 3, "unit": "minggu"})
    )
    document = result.document
    # No timer was invented: the old pause-and-continue node stays valid.
    assert document["nodes"]["w1"]["type"] == "say"
    assert document["nodes"]["w1"]["wait_for_user_response"] is True
    assert "on_timeout" not in document["nodes"]["w1"]
    assert any("minggu" in item for item in only_decision(result))
    assert validate_graph(document) == []


def test_an_absolute_time_in_the_past_is_reported():
    result = migrate_steps_document(
        steps(
            {"id": "w1", "type": "wait", "at": "2020-01-01T10:00:00Z"},
        ),
        now=NOW,
    )
    assert "on_timeout" not in result.document["nodes"]["w1"]
    assert any("in the past" in item for item in only_decision(result))


def test_an_absolute_time_needs_a_clock_to_become_a_relative_timer():
    document = migrate_steps_document(
        steps(
            {"id": "w1", "type": "wait", "at": "2026-01-01T11:00:00Z"},
            {"id": "m1", "type": "message", "text": "Lanjut"},
        )
    ).document
    assert "on_timeout" not in document["nodes"]["w1"]
    converted = migrate_steps_document(
        steps(
            {"id": "w1", "type": "wait", "at": "2026-01-01T11:00:00Z"},
            {"id": "m1", "type": "message", "text": "Lanjut"},
        ),
        now=NOW,
    ).document
    assert converted["nodes"]["w1"]["on_timeout"] == {
        "after": {"amount": 3600, "unit": "second"},
        "target": "m1",
    }


def test_the_before_anchor_is_reported_because_the_graph_has_no_request_date():
    result = migrate_steps_document(
        steps(
            {"id": "w1", "type": "wait", "mode": "before", "amount": 1, "unit": "hari",
             "at": "10:00"},
            {"id": "m1", "type": "message", "text": "Lanjut"},
        )
    )
    assert result.document["nodes"]["w1"]["type"] == "wait"
    assert any("anchor" in item for item in only_decision(result))


def test_an_ask_timeout_targets_the_steps_own_no_answer_lane():
    result = migrate_steps_document(
        steps(
            {
                "id": "a1",
                "type": "ask",
                "text": "Mau reservasi?",
                "answer": "yesno",
                "timeout": 30,
                "timeoutUnit": "menit",
                "yes": [{"id": "y1", "type": "notify", "text": "Ya"}],
                "no": [{"id": "n1", "type": "notify", "text": "Tidak"}],
            }
        )
    )
    node = result.document["nodes"]["a1"]
    assert node["type"] == "prompt_agent"
    assert node["on_timeout"] == {
        "after": {"amount": 30, "unit": "minute"},
        "target": "n1",
    }
    assert validate_graph(result.document) == []


def test_an_ask_timeout_without_a_no_answer_lane_is_a_human_decision():
    result = migrate_steps_document(
        steps(
            {
                "id": "a1",
                "type": "ask",
                "text": "Mau reservasi?",
                "answer": "yesno",
                "timeout": 2,
                "timeoutUnit": "jam",
                "yes": [{"id": "y1", "type": "notify", "text": "Ya"}],
            }
        )
    )
    node = result.document["nodes"]["a1"]
    assert "on_timeout" not in node
    assert any("no-answer lane" in item for item in only_decision(result))
    assert all(
        item["kind"] == "needs-human-decision" for item in result.decisions
    )


def test_an_ask_without_a_declared_timeout_reports_the_default_gap():
    result = migrate_steps_document(
        steps(
            {
                "id": "a1",
                "type": "ask",
                "text": "Mau reservasi?",
                "answer": "yesno",
                "yes": [{"id": "y1", "type": "notify", "text": "Ya"}],
                "no": [{"id": "n1", "type": "notify", "text": "Tidak"}],
            }
        )
    )
    assert "on_timeout" not in result.document["nodes"]["a1"]
    assert any("6 hours" in item for item in only_decision(result))


def test_an_ask_timeout_in_an_unknown_unit_is_reported():
    result = migrate_steps_document(
        steps(
            {
                "id": "a1",
                "type": "ask",
                "text": "Mau reservasi?",
                "answer": "yesno",
                "timeout": 1,
                "timeoutUnit": "minggu",
                "yes": [{"id": "y1", "type": "notify", "text": "Ya"}],
                "no": [{"id": "n1", "type": "notify", "text": "Tidak"}],
            }
        )
    )
    assert "on_timeout" not in result.document["nodes"]["a1"]
    assert any("minggu" in item for item in only_decision(result))


def test_an_ask_timeout_defaults_to_the_step_runtimes_hour_unit():
    document = migrate_steps_document(
        steps(
            {
                "id": "a1",
                "type": "ask",
                "text": "Mau reservasi?",
                "answer": "yesno",
                "timeout": 3,
                "yes": [{"id": "y1", "type": "notify", "text": "Ya"}],
                "no": [{"id": "n1", "type": "notify", "text": "Tidak"}],
            }
        )
    ).document
    assert document["nodes"]["a1"]["on_timeout"] == {
        "after": {"amount": 3, "unit": "hour"},
        "target": "n1",
    }

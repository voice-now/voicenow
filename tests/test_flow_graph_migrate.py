"""Run-2b migration: nine step types, audit metadata, idempotency, templates."""
from __future__ import annotations

from typing import Any

import pytest

from src.flow.graph import validate_graph
from src.flow.graph.migrate import (
    MigrationError,
    migrate_agent_flow,
    migrate_document,
    migrate_steps_document,
)
from src.flow.schema import TEMPLATES, build_flow


def nine_step_document() -> dict[str, Any]:
    return {
        "name": "all nine steps",
        "trigger": {"type": "request_new"},
        "steps": [
            {"id": "m1", "type": "message", "text": "Halo {nama}"},
            {
                "id": "a1",
                "type": "ask",
                "text": "Mau reservasi?",
                "answer": "yesno",
                "yes": [
                    {"id": "n1", "type": "notify", "text": "Ya: {nama}"},
                ],
                "no": [
                    {"id": "n2", "type": "notify", "text": "Tidak: {nama}"},
                ],
            },
            {"id": "w1", "type": "wait", "mode": "for", "amount": 5, "unit": "menit"},
            {
                "id": "b1",
                "type": "branch",
                "var": "status",
                "op": "eq",
                "value": "baru",
                "yes": [{"id": "m2", "type": "message", "text": "Baru"}],
                "no": [],
            },
            {
                "id": "h1",
                "type": "hours",
                "yes": [{"id": "m3", "type": "message", "text": "Buka"}],
                "no": [{"id": "m4", "type": "message", "text": "Tutup"}],
            },
            {"id": "u1", "type": "update", "status": "confirmed"},
            {"id": "web1", "type": "webhook", "url": "https://example.com/hook"},
            {"id": "run1", "type": "run", "target": "other-automation"},
        ],
    }


def test_all_nine_step_types_map_to_nodes_with_the_expected_shape():
    result = migrate_steps_document(nine_step_document())
    document = result.document
    assert document["version"] == 2
    assert result.source_kind == "steps"
    assert result.already_graph is False
    assert validate_graph(document) == []

    assert document["nodes"]["m1"]["type"] == "say"
    assert document["nodes"]["m1"]["message"]["text"] == "Halo {nama}"
    assert document["nodes"]["a1"]["type"] == "prompt_agent"
    assert document["nodes"]["n1"]["type"] == "say"
    assert document["nodes"]["n2"]["type"] == "say"
    # Run 2c3 maps the wait delay onto a timer instead of a plain pause.
    assert document["nodes"]["w1"]["type"] == "wait"
    assert document["nodes"]["w1"]["on_timeout"] == {
        "after": {"amount": 5, "unit": "minute"},
        "target": "b1",
    }
    assert document["nodes"]["b1"]["type"] == "update_state"
    assert document["nodes"]["b1"]["updates"] == []
    assert document["nodes"]["h1"]["type"] == "update_state"
    assert document["nodes"]["u1"]["updates"] == [
        {"key": "request_status", "expr": "confirmed"}
    ]
    assert document["nodes"]["web1"]["type"] == "tool"
    assert document["nodes"]["web1"]["tool"] == "webhook"
    assert document["nodes"]["run1"]["type"] == "tool"
    assert document["nodes"]["run1"]["tool"] == "run_automation"
    # notify keeps the source type for the audit trail.
    assert document["nodes"]["n1"]["x-legacy-type"] == "notify"
    assert document["nodes"]["n1"]["x-legacy-target"] == "team"


def test_every_node_records_its_source_step_index():
    document = migrate_steps_document(nine_step_document()).document
    indices = {
        node_id: node["x-legacy-step"]
        for node_id, node in document["nodes"].items()
        if "x-legacy-step" in node
    }
    # Preorder, including the yes/no children of ask, branch and hours.
    assert indices == {
        "m1": 0,
        "a1": 1,
        "n1": 2,
        "n2": 3,
        "w1": 4,
        "b1": 5,
        "m2": 6,
        "h1": 7,
        "m3": 8,
        "m4": 9,
        "u1": 10,
        "web1": 11,
        "run1": 12,
    }


def test_branch_and_hours_produce_two_expression_edges():
    document = migrate_steps_document(nine_step_document()).document
    branch_edges = [
        document["edges"][edge_id]
        for edge_id in document["nodes"]["b1"]["edge_order"]
    ]
    assert len(branch_edges) == 2
    assert all(edge["forward_condition"]["type"] == "expression" for edge in branch_edges)
    assert branch_edges[0]["forward_condition"]["expr"] == {
        "eq": [{"$var": "status"}, "baru"]
    }
    assert branch_edges[1]["forward_condition"]["expr"] == {
        "not": [{"eq": [{"$var": "status"}, "baru"]}]
    }

    hours_edges = [
        document["edges"][edge_id]
        for edge_id in document["nodes"]["h1"]["edge_order"]
    ]
    assert hours_edges[0]["forward_condition"]["expr"] == {"$var": "can_speak"}
    assert hours_edges[1]["forward_condition"]["expr"] == {
        "not": [{"$var": "can_speak"}]
    }


def test_ask_edges_use_the_resume_answer_variable():
    document = migrate_steps_document(nine_step_document()).document
    edges = [document["edges"][e] for e in document["nodes"]["a1"]["edge_order"]]
    assert edges[0]["forward_condition"]["expr"] == {
        "neq": [{"$var": "answer_a1"}, None]
    }
    assert edges[1]["forward_condition"]["expr"] == {
        "not": [{"neq": [{"$var": "answer_a1"}, None]}]
    }


def test_migration_is_idempotent_and_keeps_ids_stable():
    first = migrate_steps_document(nine_step_document())
    second = migrate_steps_document(first.document)
    assert second.already_graph is True
    assert second.document == first.document

    again = migrate_steps_document(nine_step_document())
    assert again.document == first.document


def test_duplicate_source_ids_are_suffixed_instead_of_overwriting_a_node():
    document = {
        "steps": [
            {"id": "same", "type": "message", "text": "satu"},
            {"id": "same", "type": "message", "text": "dua"},
        ]
    }
    graph = migrate_steps_document(document).document
    assert "same" in graph["nodes"]
    assert "same_2" in graph["nodes"]
    assert validate_graph(graph) == []


def test_unknown_step_type_is_converted_to_a_reported_placeholder():
    result = migrate_steps_document({"steps": [{"id": "x1", "type": "teleport"}]})
    assert result.document["nodes"]["x1"]["type"] == "say"
    assert any(
        "unknown step type 'teleport'" in item["decision"]
        for item in result.decisions
    )


def test_non_mechanical_parts_are_listed_as_human_decisions():
    result = migrate_steps_document(nine_step_document())
    decisions = [item["decision"] for item in result.decisions]
    # Run 2c1 captures deterministic ask answers instead of leaving them to the
    # caller; only the timeout still needs the scheduler (run 2c2).
    assert any("timeout" in item for item in decisions)
    assert any("can_speak" in item for item in decisions)
    assert any("injected tool registry" in item for item in decisions)
    assert all(item["kind"] == "needs-human-decision" for item in result.decisions)


def test_a_flow_without_steps_becomes_start_to_success_end():
    document = migrate_steps_document({"steps": []}).document
    assert set(document["nodes"]) == {"start_node", "end_node"}
    assert document["nodes"]["end_node"]["outcome"] == "success"
    assert validate_graph(document) == []


def test_a_step_list_without_steps_key_is_refused():
    with pytest.raises(MigrationError, match="steps"):
        migrate_steps_document({"name": "not a step list"})


@pytest.mark.parametrize("template", TEMPLATES)
def test_the_four_catalogue_templates_migrate_to_valid_graphs(template):
    flow = build_flow(template, "restaurant")
    result = migrate_agent_flow(flow)
    assert result.document["version"] == 2
    assert validate_graph(result.document) == []
    assert result.source_kind == "needs"
    if flow["needs"]:
        indexed = [
            node["x-legacy-step"]
            for node in result.document["nodes"].values()
            if "x-legacy-step" in node
        ]
        assert indexed, template
        assert min(indexed) == 0
    if template in ("receptionist", "support", "sales"):
        assert any(
            "detected_need" in item["decision"] for item in result.decisions
        ), template


def test_templates_are_picked_from_the_document_shape():
    steps = migrate_document({"steps": [{"id": "s1", "type": "message", "text": "Hi"}]})
    assert steps.source_kind == "steps"
    agent = migrate_document(build_flow("receptionist", "clinic"))
    assert agent.source_kind == "needs"


def test_an_already_migrated_agent_graph_is_left_alone():
    migrated = migrate_agent_flow(build_flow("blank", "restaurant")).document
    again = migrate_agent_flow(migrated)
    assert again.already_graph is True
    assert again.document == migrated
    picked = migrate_document(migrated, kind="agent")
    assert picked.already_graph is True
    assert picked.document == migrated

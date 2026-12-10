"""Run 3a — the graph form editor's endpoints and their error pointers.

The editor saves a version-2 document where the engine reads it, asks for a
dry-run of the step-list migration before writing, and needs every validator
message to name the field that caused it. These tests pin all three.
"""
from __future__ import annotations

import copy
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.flow.graph.error_paths import graph_error_paths
from src.flow.graph.validate import validate_graph
from src.flow.schema import build_flow

TENANT_ID = "55555555-5555-4555-8555-555555555555"
SUB = "66666666-6666-4666-8666-666666666666"

GRAPH: dict[str, Any] = {
    "version": 2,
    "nodes": {
        "start_node": {"type": "start", "edge_order": ["e_start"]},
        "greet": {
            "type": "say",
            "message": {"mode": "literal", "text": "Halo, ada yang bisa dibantu?"},
            "channel": "customer",
            "edge_order": ["e_end"],
        },
        "end_node": {"type": "end", "outcome": "success"},
    },
    "edges": {
        "e_start": {
            "source": "start_node",
            "target": "greet",
            "forward_condition": {"type": "unconditional"},
        },
        "e_end": {
            "source": "greet",
            "target": "end_node",
            "forward_condition": {"type": "unconditional"},
        },
    },
}


def _row(**overrides: Any) -> dict[str, Any]:
    row = {
        "id": TENANT_ID,
        "name": "Warung Sari",
        "vertical": "restaurant",
        "status": "active",
        "agent_config": {
            "greeting": "Halo, Warung Sari.",
            "flow": build_flow("receptionist", "restaurant"),
        },
        "agent_config_draft": {"greeting": "Halo, Warung Sari."},
        "workflow_config": {},
        "config_published_at": None,
        "automation_enabled": True,
    }
    row.update(overrides)
    return row


@pytest.fixture()
def client(monkeypatch):
    import src.unified_server as us

    monkeypatch.setenv("SUPABASE_URL", "http://stub-supabase")
    monkeypatch.setattr(us, "_verify_jwt", lambda tok: {"sub": SUB})
    yield TestClient(us.app)


@pytest.fixture()
def routes(monkeypatch):
    import src.unified_server_flow_routes as fr

    row = _row()
    writes: dict[str, Any] = {}

    def patch_tenant(tenant_id: str, cols: dict[str, Any]) -> bool:
        writes.update(cols)
        row.update(copy.deepcopy(cols))
        return True

    monkeypatch.setattr(fr, "resolve_tenant_strict", lambda req: TENANT_ID)
    monkeypatch.setattr(fr, "_tenant_row", lambda tid: row)
    monkeypatch.setattr(fr, "_patch_tenant", patch_tenant)
    monkeypatch.setattr(fr, "_automations", lambda tid: [])
    yield fr, row, writes


def _auth():
    return {"Authorization": "Bearer fake-token-for-tests"}


# ------------------------------------------------------------ GET ?format ---


def test_get_graph_serves_a_stored_version_two_document(client, routes):
    _, row, _ = routes
    row["agent_config"]["flow_graph"] = copy.deepcopy(GRAPH)

    r = client.get("/api/agents/me/flow", params={"format": "graph"}, headers=_auth())

    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "graph"
    assert body["graph"] == GRAPH
    assert body["warnings"] == []


def test_get_graph_previews_the_migration_for_a_steps_tenant(client, routes):
    r = client.get("/api/agents/me/flow", params={"format": "graph"}, headers=_auth())

    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "steps"
    assert "start_node" in body["graph"]["nodes"]
    assert body["graph"]["version"] == 2
    assert body["needs_human_decision"], "the needs flow leaves decisions to a human"
    assert body["warnings"] == validate_graph(body["graph"])


def test_get_graph_previews_the_draft_flow_the_tenant_is_editing(client, routes):
    _, row, _ = routes
    row["agent_config_draft"]["flow"] = build_flow("sales", "restaurant")

    r = client.get("/api/agents/me/flow", params={"format": "graph"}, headers=_auth())

    body = r.json()
    assert body["source"] == "steps"
    assert any("n_reservasi" in node_id for node_id in body["graph"]["nodes"]), "sales draft wins"


def test_get_graph_rejects_an_unknown_format(client, routes):
    r = client.get("/api/agents/me/flow", params={"format": "graphml"}, headers=_auth())

    assert r.status_code == 422


def test_get_flow_without_format_is_unchanged(client, routes):
    r = client.get("/api/agents/me/flow", headers=_auth())

    assert r.status_code == 200
    assert "draft" in r.json() and "checks" in r.json()


# ---------------------------------------------------------------- PATCH ----


def test_patch_graph_stores_the_document_where_the_engine_reads_it(client, routes):
    _, row, writes = routes

    r = client.patch("/api/agents/me/flow", json={"flow_graph": GRAPH}, headers=_auth())

    assert r.status_code == 200
    assert r.json() == GRAPH
    stored = writes["agent_config"]
    assert stored["flow_graph"] == GRAPH
    assert stored["greeting"] == "Halo, Warung Sari.", "other tenant config is preserved"
    assert row["agent_config"]["flow_graph"] == GRAPH


def test_patch_graph_leaves_the_draft_column_alone(client, routes):
    _, _, writes = routes
    assert client.patch("/api/agents/me/flow", json={"flow_graph": GRAPH}, headers=_auth()).status_code == 200

    assert list(writes) == ["agent_config"], "the engine reads agent_config, so that is the one write"


def test_patch_graph_returns_400_with_a_field_path_and_writes_nothing(client, routes):
    _, _, writes = routes
    broken = copy.deepcopy(GRAPH)
    broken["nodes"]["greet"]["channel"] = "everyone"

    r = client.patch("/api/agents/me/flow", json={"flow_graph": broken}, headers=_auth())

    assert r.status_code == 400
    errors = r.json()["errors"]
    assert errors[0]["path"] == "nodes[1].channel"
    assert "channel must be one of" in errors[0]["message"]
    assert writes == {}, "an invalid graph must never be written"


def test_a_saved_graph_is_what_the_editor_reads_back(client, routes):
    assert client.patch("/api/agents/me/flow", json={"flow_graph": GRAPH}, headers=_auth()).status_code == 200

    r = client.get("/api/agents/me/flow", params={"format": "graph"}, headers=_auth())

    assert r.json()["source"] == "graph"
    assert r.json()["graph"] == GRAPH


def test_a_saved_graph_with_positions_round_trips_byte_identically(client, routes):
    graph = copy.deepcopy(GRAPH)
    graph["nodes"]["start_node"]["position"] = {"x": 0, "y": 56}
    graph["nodes"]["greet"]["position"] = {"x": 0, "y": 264}

    assert client.patch(
        "/api/agents/me/flow", json={"flow_graph": graph}, headers=_auth()
    ).status_code == 200
    read = client.get(
        "/api/agents/me/flow", params={"format": "graph"}, headers=_auth()
    ).json()["graph"]

    assert json.dumps(read, separators=(",", ":")) == json.dumps(graph, separators=(",", ":"))
    assert validate_graph(read) == []


def test_patch_rejects_both_bodies_at_once(client, routes):
    r = client.patch(
        "/api/agents/me/flow",
        json={"flow": build_flow("blank", "restaurant"), "flow_graph": GRAPH},
        headers=_auth(),
    )

    assert r.status_code == 422


def test_patch_without_a_body_is_rejected(client, routes):
    r = client.patch("/api/agents/me/flow", json={}, headers=_auth())

    assert r.status_code == 422


def test_patch_steps_body_still_works(client, routes):
    flow = build_flow("receptionist", "restaurant")

    r = client.patch("/api/agents/me/flow", json={"flow": flow}, headers=_auth())

    assert r.status_code == 200
    assert r.json()["draft"]["template"] == "receptionist"


# -------------------------------------------------------------- migrate ----


def test_migrate_dry_run_converts_without_writing(client, routes):
    _, _, writes = routes

    r = client.post("/api/agents/me/flow/migrate", json={"apply": False}, headers=_auth())

    assert r.status_code == 200
    body = r.json()
    assert body["applied"] is False
    assert body["source"] == "steps"
    assert body["graph"]["version"] == 2
    assert body["needs_human_decision"]
    assert writes == {}


def test_migrate_apply_writes_the_graph_and_keeps_a_backup(client, routes):
    _, row, writes = routes
    previous_flow = row["agent_config"]["flow"]

    r = client.post("/api/agents/me/flow/migrate", json={"apply": True}, headers=_auth())

    assert r.status_code == 200
    body = r.json()
    assert body["applied"] is True
    assert body["source"] == "graph"
    stored = writes["agent_config"]
    assert stored["flow_graph"] == body["graph"]
    backup = stored["flow_graph_backup"]
    assert backup["at"], "the backup carries the migration instant"
    assert backup["flow"] == previous_flow
    assert validate_graph(body["graph"]) == []


def test_migrate_never_overwrites_an_existing_graph(client, routes):
    _, row, writes = routes
    row["agent_config"]["flow_graph"] = copy.deepcopy(GRAPH)

    r = client.post("/api/agents/me/flow/migrate", json={"apply": True}, headers=_auth())

    assert r.status_code == 200
    body = r.json()
    assert body["applied"] is False
    assert body["source"] == "graph"
    assert body["graph"] == GRAPH
    assert writes == {}


# ---------------------------------------------------------- error paths ----


def test_error_paths_point_at_the_owning_node_and_field():
    broken = copy.deepcopy(GRAPH)
    broken["nodes"]["greet"]["channel"] = "everyone"
    del broken["nodes"]["greet"]["edge_order"][0]

    mapped = graph_error_paths(broken, validate_graph(broken))

    assert [item["path"] for item in mapped] == [
        "nodes[1].channel",
        "nodes[1].edge_order",
    ]


def test_error_paths_name_a_capture_row_and_an_edge_condition():
    broken = copy.deepcopy(GRAPH)
    broken["nodes"]["greet"]["capture"] = [{"key": "", "kind": "text"}]
    broken["edges"]["e_end"]["forward_condition"] = {"type": "expression", "expr": {"nope": [1]}}

    mapped = graph_error_paths(broken, validate_graph(broken))

    assert mapped[0]["path"] == "nodes[1].capture[0].key"
    assert mapped[1]["path"] == "nodes[1].edges[0].forward_condition.expr"


def test_error_paths_place_a_malformed_position_on_the_node():
    broken = copy.deepcopy(GRAPH)
    broken["nodes"]["greet"]["position"] = {"x": "left", "y": 0, "z": 1}

    mapped = graph_error_paths(broken, validate_graph(broken))

    assert [item["path"] for item in mapped] == [
        "nodes[1].position",
        "nodes[1].position.x",
    ]
    assert all("'greet'" in item["message"] for item in mapped)


def test_error_paths_fall_back_to_the_document_for_unplaceable_messages():
    mapped = graph_error_paths({"version": 2, "nodes": {}, "edges": {}},
                               ["graph: exactly one start node is required, found 0"])

    assert mapped == [{"path": "graph", "message": "graph: exactly one start node is required, found 0"}]

"""Run 4b — the agent tools endpoints.

The Tools page saves one HTTP tool per row into ``agent_config.tools`` on the
tenant. These tests pin the CRUD contract, the stored shape, every refusal
(the message must name the field the form has to mark) and tenant isolation:
a tool belongs to exactly one tenant.
"""
from __future__ import annotations

import copy
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

TENANT_A = "55555555-5555-4555-8555-555555555555"
TENANT_B = "77777777-7777-4777-8777-777777777777"
SUB = "66666666-6666-4666-8666-666666666666"

TOOL: dict[str, Any] = {
    "name": "check_booking",
    "description": "Check whether a booking exists for this caller.",
    "method": "GET",
    "url": "https://tools.example.test/booking",
    "headers": {"Authorization": "Bearer test-token"},
    "enabled": True,
}


def _row(tenant_id: str) -> dict[str, Any]:
    return {
        "id": tenant_id,
        "name": "Warung Sari",
        "agent_config": {"greeting": "Halo, Warung Sari."},
        "agent_config_draft": {},
        "workflow_config": {},
    }


def _body(**overrides: Any) -> dict[str, Any]:
    body = copy.deepcopy(TOOL)
    body.update(overrides)
    return body


@pytest.fixture()
def client(monkeypatch):
    import src.unified_server as us

    monkeypatch.setenv("SUPABASE_URL", "http://stub-supabase")
    monkeypatch.setattr(us, "_verify_jwt", lambda tok: {"sub": SUB})
    yield TestClient(us.app)


@pytest.fixture()
def store(monkeypatch):
    """Two tenants, one in-memory row each, and a write log."""
    import src.routes.tools as tr

    state: dict[str, str] = {"tenant": TENANT_A}
    rows = {TENANT_A: _row(TENANT_A), TENANT_B: _row(TENANT_B)}
    writes: list[dict[str, Any]] = []

    def patch_tenant(tenant_id: str, cols: dict[str, Any]) -> bool:
        writes.append(copy.deepcopy(cols))
        rows[tenant_id].update(copy.deepcopy(cols))
        return True

    monkeypatch.setattr(tr, "resolve_tenant_strict", lambda req: state["tenant"])
    monkeypatch.setattr(tr, "_tenant_row", lambda tid: rows.get(tid))
    monkeypatch.setattr(tr, "_patch_tenant", patch_tenant)
    yield state, rows, writes


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer fake-token-for-tests"}


def _create(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    r = client.post("/api/agents/me/tools", json=body, headers=_auth())
    assert r.status_code == 201, r.text
    return r.json()


# ----------------------------------------------------------------- create --


def test_create_returns_the_tool_with_server_assigned_id_and_timestamps(client, store):
    _, _, writes = store

    created = _create(client, _body())

    assert uuid.UUID(created["id"])
    assert created["created_at"].endswith("Z") and created["updated_at"] == created["created_at"]
    assert created["name"] == "check_booking"
    assert created["headers"] == {"Authorization": "Bearer test-token"}
    stored = writes[-1]["agent_config"]["tools"]
    assert [tool["id"] for tool in stored] == [created["id"]]


def test_create_keeps_the_other_tenant_config_columns(client, store):
    _, rows, writes = store

    _create(client, _body())

    config = writes[-1]["agent_config"]
    assert config["greeting"] == "Halo, Warung Sari.", "the rest of agent_config is preserved"
    assert "tools" in rows[TENANT_A]["agent_config"]
    assert list(writes[-1]) == ["agent_config"], "only the column that holds the tools is written"


def test_headers_and_enabled_are_optional(client, store):
    created = _create(client, {"name": "look_up_order", "description": "Look up an order.", "method": "POST", "url": "https://orders.example.test"})

    assert created["headers"] == {}
    assert created["enabled"] is True


def test_the_stored_shape_round_trips_through_the_list_endpoint(client, store):
    created = _create(client, _body())

    r = client.get("/api/agents/me/tools", headers=_auth())

    assert r.status_code == 200
    tools = r.json()["tools"]
    assert tools == [created]
    assert set(tools[0]) == {
        "id", "name", "description", "method", "url", "headers", "enabled", "created_at", "updated_at",
    }


def test_list_is_an_empty_array_before_the_first_tool(client, store):
    r = client.get("/api/agents/me/tools", headers=_auth())

    assert r.status_code == 200
    assert r.json() == {"tools": []}


# --------------------------------------------------------------- refusals --


def _refusal(client: TestClient, body: dict[str, Any], status: int = 422) -> dict[str, str]:
    r = client.post("/api/agents/me/tools", json=body, headers=_auth())
    assert r.status_code == status, r.text
    return r.json()["detail"]


@pytest.mark.parametrize(
    "overrides, field",
    [
        ({"name": "Check Booking"}, "name"),
        ({"name": "1check"}, "name"),
        ({"name": "check-booking"}, "name"),
        ({"name": "a"}, "name"),
        ({"name": "x" * 42}, "name"),
        ({"description": ""}, "description"),
        ({"description": "   "}, "description"),
        ({"description": "x" * 281}, "description"),
        ({"method": "PUT"}, "method"),
        ({"method": "get"}, "method"),
        ({"url": "ftp://tools.example.test"}, "url"),
        ({"url": "tools.example.test/booking"}, "url"),
        ({"url": "https://two words.test"}, "url"),
        ({"headers": {"Authorization": 42}}, "headers"),
        ({"headers": "Authorization=test"}, "headers"),
        ({"headers": {"": "test"}}, "headers"),
        ({"enabled": "yes"}, "enabled"),
    ],
)
def test_each_bad_field_is_refused_with_its_own_name(client, store, overrides, field):
    detail = _refusal(client, _body(**overrides))

    assert detail["field"] == field
    assert detail["message"], "a refusal always explains itself"


@pytest.mark.parametrize("missing", ["name", "description", "method", "url"])
def test_a_create_without_a_required_field_names_that_field(client, store, missing):
    body = _body()
    del body[missing]

    detail = _refusal(client, body)

    assert detail["field"] == missing


def test_a_refused_create_writes_nothing(client, store):
    _, _, writes = store

    _refusal(client, _body(method="PATCH"))

    assert writes == []


def test_a_duplicate_name_is_refused_with_409(client, store):
    _create(client, _body())

    r = client.post("/api/agents/me/tools", json=_body(description="Another one."), headers=_auth())

    assert r.status_code == 409
    assert r.json()["detail"]["field"] == "name"


def test_two_tenants_may_use_the_same_slug(client, store):
    state, _, _ = store
    _create(client, _body())

    state["tenant"] = TENANT_B

    _create(client, _body(description="The other tenant's copy."))


# ----------------------------------------------------------------- update --


def test_update_changes_only_the_sent_fields(client, store):
    created = _create(client, _body())
    _, _, writes = store
    writes.clear()

    r = client.patch(
        f"/api/agents/me/tools/{created['id']}",
        json={"enabled": False},
        headers=_auth(),
    )

    assert r.status_code == 200
    updated = r.json()
    assert updated["enabled"] is False
    assert updated["name"] == created["name"]
    assert updated["description"] == created["description"]
    assert updated["headers"] == created["headers"]
    assert updated["created_at"] == created["created_at"]
    assert writes[-1]["agent_config"]["tools"][0] == updated


def test_update_bumps_updated_at(client, store, monkeypatch):
    import src.routes.tools as tr

    created = _create(client, _body())
    monkeypatch.setattr(tr, "_now", lambda: "2026-12-10T09:30:00Z")

    r = client.patch(f"/api/agents/me/tools/{created['id']}", json={"enabled": False}, headers=_auth())

    assert r.json()["updated_at"] == "2026-12-10T09:30:00Z"


def test_update_to_an_existing_name_is_refused(client, store):
    first = _create(client, _body())
    _create(client, _body(name="look_up_order", description="Look up an order."))

    r = client.patch(f"/api/agents/me/tools/{first['id']}", json={"name": "look_up_order"}, headers=_auth())

    assert r.status_code == 409
    assert r.json()["detail"]["field"] == "name"


def test_update_still_validates_the_merged_tool(client, store):
    created = _create(client, _body())

    r = client.patch(f"/api/agents/me/tools/{created['id']}", json={"url": "nope"}, headers=_auth())

    assert r.status_code == 422
    assert r.json()["detail"]["field"] == "url"


def test_update_of_an_unknown_tool_is_404(client, store):
    r = client.patch(
        f"/api/agents/me/tools/{uuid.uuid4()}",
        json={"enabled": False},
        headers=_auth(),
    )

    assert r.status_code == 404


def test_an_empty_update_is_refused(client, store):
    created = _create(client, _body())

    r = client.patch(f"/api/agents/me/tools/{created['id']}", json={}, headers=_auth())

    assert r.status_code == 422


# ----------------------------------------------------------------- delete --


def test_delete_removes_the_tool_and_answers_with_its_id(client, store):
    created = _create(client, _body())
    _, rows, _ = store

    r = client.delete(f"/api/agents/me/tools/{created['id']}", headers=_auth())

    assert r.status_code == 200
    assert r.json() == {"deleted": True, "id": created["id"]}
    assert rows[TENANT_A]["agent_config"]["tools"] == []
    assert rows[TENANT_A]["agent_config"]["greeting"] == "Halo, Warung Sari."


def test_deleting_twice_is_404(client, store):
    created = _create(client, _body())
    assert client.delete(f"/api/agents/me/tools/{created['id']}", headers=_auth()).status_code == 200

    assert client.delete(f"/api/agents/me/tools/{created['id']}", headers=_auth()).status_code == 404


# -------------------------------------------------------------- isolation --


def test_a_tenant_cannot_see_another_tenants_tools(client, store):
    state, _, _ = store
    created = _create(client, _body())

    state["tenant"] = TENANT_B

    assert client.get("/api/agents/me/tools", headers=_auth()).json() == {"tools": []}
    path = f"/api/agents/me/tools/{created['id']}"
    assert client.patch(path, json={"enabled": False}, headers=_auth()).status_code == 404
    assert client.delete(path, headers=_auth()).status_code == 404


def test_a_tenant_without_a_row_gets_503(client, store, monkeypatch):
    import src.routes.tools as tr

    monkeypatch.setattr(tr, "_tenant_row", lambda tid: None)

    assert client.get("/api/agents/me/tools", headers=_auth()).status_code == 503


# ----------------------------------------------------------------- wiring --


def test_the_tools_routes_are_mounted_on_the_served_app():
    import src.unified_server as us

    paths = us.app.openapi()["paths"]
    for method, path in (
        ("get", "/api/agents/me/tools"),
        ("post", "/api/agents/me/tools"),
        ("patch", "/api/agents/me/tools/{tool_id}"),
        ("delete", "/api/agents/me/tools/{tool_id}"),
    ):
        assert method in paths[path], f"{method.upper()} {path} is not served"


def test_writes_are_audited_under_the_agent_category():
    from src.audit import ROUTES

    assert ROUTES[("POST", "/api/agents/me/tools")].action == "agent.tool_created"
    assert ROUTES[("PATCH", "/api/agents/me/tools/{tool_id}")].action == "agent.tool_updated"
    assert ROUTES[("DELETE", "/api/agents/me/tools/{tool_id}")].action == "agent.tool_deleted"

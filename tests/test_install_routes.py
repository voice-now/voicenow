"""Install HTTP surface: public state, claim policy mapping, invite links."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch):
    import src.unified_server as us

    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    monkeypatch.setattr(us, "_verify_jwt", lambda token: {"sub": _SUB})
    return TestClient(us.app)


_SUB = "55555555-5555-5555-8555-555555555555"
_TOKEN = "t" * 40
_TOKEN_HASH = hashlib.sha256(_TOKEN.encode("utf-8")).hexdigest()


def test_install_state_is_public(monkeypatch, client):
    import src.install as install

    monkeypatch.setattr(
        install,
        "install_state",
        lambda: install.InstallState(
            claimed=False,
            business_name=None,
            tenant_id=None,
            tenant_count=0,
            signup_mode="owner_only",
            allow_additional_tenants=False,
            signup_open=True,
        ),
    )
    response = TestClient(client.app).get("/api/install/state")
    # The JWT middleware exempts this route: no bearer token required.
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["signup_mode"] == "owner_only"
    assert body["allow_additional_tenants"] is False
    assert body["signup_open"] is True


def test_claim_owner_returns_tenant(monkeypatch, client):
    import src.unified_server_install_routes as routes

    monkeypatch.setattr(routes, "_sub_from_request", lambda request: _SUB)
    monkeypatch.setattr(routes, "_profile_email", lambda uid: "owner@example.com")
    monkeypatch.setattr(routes.install, "claim_install", lambda uid, email: {
        "status": "owner", "tenant_id": "t-1", "created": True, "mode": "owner_only",
    })
    response = client.post("/api/install/claim", headers={"Authorization": "Bearer x"}, json={})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "owner"


def test_claim_refusal_is_403_with_code(monkeypatch, client):
    import src.unified_server_install_routes as routes

    monkeypatch.setattr(routes, "_sub_from_request", lambda request: _SUB)
    monkeypatch.setattr(routes, "_profile_email", lambda uid: "second@example.com")
    monkeypatch.setattr(routes.install, "claim_install", lambda uid, email: {
        "status": "refused", "mode": "owner_only", "message": "Ask the owner for an invitation.",
    })
    response = client.post("/api/install/claim", headers={"Authorization": "Bearer x"}, json={})
    assert response.status_code == 403
    body = response.json()
    assert body["code"] == "install_claimed"
    assert "invitation" in body["detail"].lower()


def test_claim_duplicate_own_race_returns_owner_200(monkeypatch, client):
    """A same-owner concurrent claim conflict resolves to 200, not 403."""
    import src.unified_server_install_routes as routes

    calls: list[str] = []
    member_lookups = 0

    def race_store(sql: str) -> str:
        nonlocal member_lookups
        calls.append(sql)
        if "install_member_role" in sql:
            member_lookups += 1
            if member_lookups == 1:
                return json.dumps({"role": "none", "tenant_id": None})
            return json.dumps({"role": "owner", "tenant_id": _SUB})
        if "claim_install_owner" in sql:
            return json.dumps({"status": "claimed", "tenant_id": _SUB, "created": False})
        raise AssertionError(f"unexpected SQL: {sql}")

    monkeypatch.setattr(routes, "_sub_from_request", lambda request: _SUB)
    monkeypatch.setattr(routes, "_profile_email", lambda uid: "owner@example.com")
    monkeypatch.setattr(routes.install, "_service", race_store)
    response = client.post("/api/install/claim", headers={"Authorization": "Bearer x"}, json={})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "owner"
    assert body["tenant_id"] == _SUB
    assert member_lookups == 2
    assert sum("claim_install_owner" in sql for sql in calls) == 1


def test_claim_conflict_for_different_user_stays_403_install_claimed(monkeypatch, client):
    import src.unified_server_install_routes as routes

    def second_store(sql: str) -> str:
        if "install_member_role" in sql:
            return json.dumps({"role": "none", "tenant_id": None})
        if "claim_install_owner" in sql:
            return json.dumps({"status": "claimed", "tenant_id": _SUB, "created": False})
        raise AssertionError(f"unexpected SQL: {sql}")

    monkeypatch.setattr(routes, "_sub_from_request", lambda request: _SUB)
    monkeypatch.setattr(routes, "_profile_email", lambda uid: "second@example.com")
    monkeypatch.setattr(routes.install, "_service", second_store)
    response = client.post("/api/install/claim", headers={"Authorization": "Bearer x"}, json={})
    assert response.status_code == 403
    body = response.json()
    assert body["code"] == "install_claimed"
    assert body["status"] == "refused"


def test_claim_disabled_is_403_with_code(monkeypatch, client):
    import src.unified_server_install_routes as routes

    monkeypatch.setattr(routes, "_sub_from_request", lambda request: _SUB)
    monkeypatch.setattr(routes, "_profile_email", lambda uid: "second@example.com")
    monkeypatch.setattr(routes.install, "claim_install", lambda uid, email: {
        "status": "disabled", "message": "Public signup is disabled.",
    })
    response = client.post("/api/install/claim", headers={"Authorization": "Bearer x"}, json={})
    assert response.status_code == 403
    assert response.json()["code"] == "signup_disabled"


def test_invite_preview_rejects_short_token(client):
    response = client.get("/api/invite/short")
    assert response.status_code == 404


def test_invite_preview_masks_email(monkeypatch, client):
    import src.unified_server_install_routes as routes

    monkeypatch.setattr(routes.install, "verify_invite_token", lambda token: {
        "status": "pending", "email": "staff@example.com", "business": "Acme", "tenant_id": str(uuid.uuid4()),
    })
    response = client.get(f"/api/invite/{_TOKEN}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["business"] == "Acme"
    assert body["invited_email"] == "s***@example.com"


def test_invite_accept_binds_session_and_tenant(monkeypatch, client):
    import src.unified_server_install_routes as routes

    monkeypatch.setattr(routes, "_sub_from_request", lambda request: _SUB)
    monkeypatch.setattr(routes, "_profile_email", lambda uid: "staff@example.com")
    monkeypatch.setattr(routes.install, "verify_invite_token", lambda token: {
        "status": "pending", "email": "staff@example.com", "business": "Acme", "tenant_id": "t-1",
    })
    statements: list[tuple[str, tuple | None]] = []

    def fake_service(sql, params=None):
        statements.append((sql, params))
        return json.dumps({"status": "active", "tenant_id": "t-1", "business": "Acme"})

    monkeypatch.setattr(routes.db, "psql_service", fake_service)
    response = client.post(f"/api/invite/{_TOKEN}/accept", headers={"Authorization": "Bearer x"})
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "staff"
    # The token digest, actor id and invited address are bound, not interpolated.
    sql, params = statements[0]
    assert "%s" in sql and _TOKEN_HASH not in sql
    assert params == (_TOKEN_HASH, _SUB, "staff@example.com", _SUB, _SUB)


def test_invite_accept_rejects_a_different_account(monkeypatch, client):
    import src.unified_server_install_routes as routes

    monkeypatch.setattr(routes, "_sub_from_request", lambda request: _SUB)
    monkeypatch.setattr(routes, "_profile_email", lambda uid: "someone-else@example.com")
    monkeypatch.setattr(routes.install, "verify_invite_token", lambda token: {
        "status": "pending", "email": "staff@example.com", "business": "Acme", "tenant_id": "t-1",
    })
    response = client.post(f"/api/invite/{_TOKEN}/accept", headers={"Authorization": "Bearer x"})
    assert response.status_code == 403


def test_invite_accept_rejects_a_used_or_unknown_token(monkeypatch, client):
    import src.unified_server_install_routes as routes

    monkeypatch.setattr(routes, "_sub_from_request", lambda request: _SUB)
    monkeypatch.setattr(routes, "_profile_email", lambda uid: "staff@example.com")
    monkeypatch.setattr(routes.install, "verify_invite_token", lambda token: {"status": "invalid"})
    response = client.post(f"/api/invite/{_TOKEN}/accept", headers={"Authorization": "Bearer x"})
    assert response.status_code == 404


def test_team_invite_returns_copyable_link_without_smtp(monkeypatch, client):
    import src.unified_server_team_routes as team

    calls: list[tuple[str, tuple | None]] = []

    def fake_db(sql: str, params=None) -> str:
        calls.append((sql, params))
        if "state='active'" in sql:
            return ""
        if "INSERT INTO public.tenant_staff" in sql:
            return "invitation-id"
        if "SELECT name FROM public.tenants" in sql:
            return "Acme"
        return ""

    monkeypatch.setattr(team, "_owner", lambda request: SimpleNamespace(
        tenant_id="t-1", user_id=_SUB, role="owner"))
    monkeypatch.setattr(team, "_db", fake_db)
    monkeypatch.setattr(team.install, "new_invite_token", lambda: ("raw-token", "hash", datetime.now(timezone.utc)))
    monkeypatch.setattr(team.install, "invite_link", lambda token: f"http://localhost:3001/invite/{token}")
    monkeypatch.setattr(team.install, "send_invite_email", lambda *a: False)
    monkeypatch.setattr(team.install, "email_delivery_configured", lambda: False)

    response = client.post(
        "/api/team/invitations",
        headers={"Authorization": "Bearer x"},
        json={"email": "staff@example.com"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["invite_url"] == "http://localhost:3001/invite/raw-token"
    assert body["email_sent"] is False
    assert body["email_configured"] is False
    inserted = [(sql, params) for sql, params in calls if "INSERT INTO public.tenant_staff" in sql]
    assert inserted, "the invitation insert must run"
    sql, params = inserted[0]
    assert "%s" in sql and "convert_from" not in sql
    assert "staff@example.com" not in sql and "'hash'" not in sql
    assert params == ("staff@example.com", "hash", params[2], "t-1", _SUB)

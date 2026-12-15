"""Owner activity/deletion access when the local GoTrue token lacks a tenant claim.

Local GoTrue tokens carry ``sub``/``email`` but not ``app_metadata.tenant_id``.
The audit routes must resolve the actor's owned business from the same store
the rest of the API uses, while still refusing staff/unknown users.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import audit
from src.parts.audit import router as audit_router
from src.tenant_staff_access import StaffAccess

TENANT = "11111111-1111-1111-1111-111111111111"
ACTOR = "22222222-2222-2222-2222-222222222222"


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(
        audit_router,
        "_page",
        lambda tenant, actor, limit, before, category: {
            "events": [
                {
                    "id": 1,
                    "created_at": "2026-12-16T00:00:00+00:00",
                    "actor_email": "owner@example.test",
                    "action": "agent.updated",
                    "target": "agent:me",
                    "detail": {},
                }
            ],
            "next_before": None,
        },
    )
    monkeypatch.setattr(
        audit_router,
        "_deletion",
        lambda tenant, actor, email, create: {
            "requested_at": None,
            "deadline_at": None,
            "created": False,
        },
    )
    app = FastAPI()

    @app.middleware("http")
    async def claims(request, call_next):
        if request.headers.get("x-test-auth"):
            request.state.jwt_claims = {"sub": ACTOR, "email": "owner@example.test"}
        return await call_next(request)

    app.include_router(audit.router)
    return TestClient(app)


def test_owner_list_and_deletion_work_without_a_tenant_claim(monkeypatch, client):
    from src import tenant_staff_access

    monkeypatch.setattr(
        tenant_staff_access,
        "actor_for",
        lambda user_id, tenant_id=None: StaffAccess(TENANT, ACTOR, "owner"),
    )
    response = client.get("/api/audit?limit=50", headers={"x-test-auth": "1"})
    assert response.status_code == 200, response.text
    assert response.json()["events"][0]["action"] == "agent.updated"

    status = client.get("/api/account/deletion-request", headers={"x-test-auth": "1"})
    assert status.status_code == 200, status.text
    assert status.json() == {"requested_at": None, "deadline_at": None}


def test_non_owner_is_still_refused(monkeypatch, client):
    from src import tenant_staff_access

    monkeypatch.setattr(
        tenant_staff_access,
        "actor_for",
        lambda user_id, tenant_id=None: StaffAccess(TENANT, ACTOR, "staff"),
    )
    response = client.get("/api/audit?limit=50", headers={"x-test-auth": "1"})
    assert response.status_code == 403


def test_claims_tenant_fast_path_is_still_used(monkeypatch):
    from src.parts.audit.writer import _resolve_identity

    monkeypatch.setattr(
        "src.tenant_staff_access.actor_for",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("store should not be read")),
    )
    who = _resolve_identity({"sub": ACTOR, "app_metadata": {"tenant_id": TENANT}, "email": "a@b.c"})
    assert who == (TENANT, ACTOR, "a@b.c")


def test_audit_write_records_with_resolved_owner_identity(monkeypatch):
    from src.parts.audit import middleware

    monkeypatch.setattr(
        "src.tenant_staff_access.actor_for",
        lambda user_id, tenant_id=None: StaffAccess(TENANT, ACTOR, "owner"),
    )
    captured: list[tuple] = []
    monkeypatch.setattr(middleware, "record", lambda *args: captured.append(args))
    monkeypatch.setattr(
        middleware,
        "_event",
        lambda *a, **k: ("agent.updated", "agent", "agent:me", {}),
    )
    middleware._record_request(
        "POST",
        "/api/agents/me",
        200,
        {},
        b"{}",
        b"{}",
        {"sub": ACTOR},
        None,
        None,
    )
    assert captured and captured[0][:2] == (TENANT, ACTOR)

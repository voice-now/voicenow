import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def tmp_db(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.setenv("TENANT_ID", "default")
    fd, p = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    Path(p).unlink(missing_ok=True)
    monkeypatch.setenv("VOICE_AGENT_DB", p)
    from src import storage
    storage.DB_PATH = Path(p)
    storage.init_db()
    yield p
    Path(p).unlink(missing_ok=True)


def test_cross_tenant_isolation(tmp_db):
    from src import storage
    storage.insert_ticket("villa", "c-a", json.dumps({"nama": "A"}), tenant_id="tenant-a")
    storage.insert_ticket("villa", "c-b", json.dumps({"nama": "B"}), tenant_id="tenant-b")

    a_rows = storage.find_tickets(vertical="villa", limit=10, tenant_id="tenant-a")
    b_rows = storage.find_tickets(vertical="villa", limit=10, tenant_id="tenant-b")
    assert len(a_rows) == 1 and json.loads(a_rows[0]["slots_json"])["nama"] == "A"
    assert len(b_rows) == 1 and json.loads(b_rows[0]["slots_json"])["nama"] == "B"

    cross = storage.find_tickets(vertical="villa", limit=10, tenant_id="tenant-a")
    assert all(r["tenant_id"] == "tenant-a" for r in cross)


def test_no_tenant_reads_empty_writes_403(tmp_db):
    from src.unified_server_tickets_routes import router
    from src.unified_server import app as unified_app

    app = FastAPI()
    app.include_router(router)

    with patch("src.unified_server_tickets_routes.resolve_tenant", return_value=None):
        c = TestClient(app)
        r = c.get("/api/tickets")
        assert r.status_code == 200 and r.json() == []
        r = c.post("/api/tickets", json={"vertical": "villa", "slots": {"nama": "X", "tanggal": "2026-09-15", "pax": 2}})
        assert r.status_code == 403
        assert "no tenant" in r.json()["detail"]

    with patch.dict(os.environ, {"SUPABASE_URL": ""}, clear=False):
        with patch("src.tenant_scope.resolve_tenant", return_value=None):
            c2 = TestClient(unified_app)
            r = c2.get("/api/reservations")
            assert r.status_code == 200 and r.json() == []
        with patch("src.tenant_scope.resolve_tenant", return_value=None):
            c2 = TestClient(unified_app)
            r = c2.post("/api/reservations", json={"nama": "Y", "tanggal": "besok", "pax": 2, "malam": 1})
            assert r.status_code == 403
        with patch("src.tenant_scope.resolve_tenant", return_value=None):
            c2 = TestClient(unified_app)
            r = c2.get("/api/ops/state")
            j = r.json()
            assert j["open_tickets"] == [] and j["calls"] == []


def test_legacy_default_invisible_to_real_tenant(tmp_db):
    from src import storage
    storage.insert_ticket("villa", "c0", json.dumps({"nama": "Legacy"}), tenant_id="default")
    real_id = "11111111-1111-1111-1111-111111111111"
    storage.insert_ticket("villa", "c1", json.dumps({"nama": "Real"}), tenant_id=real_id)

    default_rows = storage.find_tickets(limit=10, tenant_id="default")
    assert any(json.loads(r["slots_json"])["nama"] == "Legacy" for r in default_rows)
    assert not any(json.loads(r["slots_json"])["nama"] == "Legacy" for r in storage.find_tickets(limit=10, tenant_id=real_id))
    assert any(json.loads(r["slots_json"])["nama"] == "Real" for r in storage.find_tickets(limit=10, tenant_id=real_id))

    st_rid = storage.save_reservation("call-leg", nama="Old", tanggal="lama", pax=2, malam=1, tenant_id="default")
    st_rid2 = storage.save_reservation("call-new", nama="New", tanggal="baru", pax=2, malam=1, tenant_id=real_id)
    assert len(storage.list_reservations(limit=10, tenant_id="default")) == 1
    assert storage.list_reservations(limit=10, tenant_id="default")[0]["nama"] == "Old"
    assert storage.list_reservations(limit=10, tenant_id=real_id)[0]["nama"] == "New"


def test_get_by_id_guard(tmp_db):
    from src import storage
    from src.unified_server_tickets_routes import router
    real_id = "22222222-2222-2222-2222-222222222222"
    other_id = "33333333-3333-3333-3333-333333333333"
    tid = storage.insert_ticket("villa", "c-g", json.dumps({"nama": "Guard"}), tenant_id=real_id)

    app = FastAPI()
    app.include_router(router)

    with patch("src.unified_server_tickets_routes.resolve_tenant", return_value=real_id):
        c = TestClient(app)
        r = c.get(f"/api/tickets/{tid}")
        assert r.status_code == 200

    with patch("src.unified_server_tickets_routes.resolve_tenant", return_value=other_id):
        c = TestClient(app)
        r = c.get(f"/api/tickets/{tid}")
        assert r.status_code == 404

    with patch("src.unified_server_tickets_routes.resolve_tenant", return_value=None):
        c = TestClient(app)
        r = c.get(f"/api/tickets/{tid}")
        assert r.status_code == 404


def test_ops_state_scoped(tmp_db):
    from src import storage
    storage.insert_ticket("villa", "c1", json.dumps({"nama": "A"}), status="open", tenant_id="tenant-x")
    storage.insert_ticket("villa", "c2", json.dumps({"nama": "B"}), status="escalated", tenant_id="tenant-x")
    storage.insert_ticket("villa", "c3", json.dumps({"nama": "C"}), status="open", tenant_id="tenant-y")
    storage.start_call("call-x", tenant_id="tenant-x")
    storage.start_call("call-y", tenant_id="tenant-y")

    from src.unified_server import app
    with patch("src.tenant_scope.resolve_tenant", return_value="tenant-x"):
        c = TestClient(app)
        r = c.get("/api/ops/state")
        assert r.status_code == 200
        j = r.json()
        assert len(j["open_tickets"]) == 1
        assert j["open_tickets"][0]["tenant_id"] == "tenant-x"
        assert len(j["escalated"]) == 1
        assert all(cc["tenant_id"] == "tenant-x" for cc in j["calls"])

    with patch("src.tenant_scope.resolve_tenant", return_value="tenant-y"):
        c = TestClient(app)
        r = c.get("/api/ops/state")
        j = r.json()
        assert len(j["open_tickets"]) == 1
        assert j["open_tickets"][0]["tenant_id"] == "tenant-y"


def test_reservation_patch_delete_guard(tmp_db):
    from src import storage
    from src.unified_server import app
    tid_a = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    tid_b = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    rid = storage.save_reservation("call-a", nama="A", tanggal="besok", pax=2, malam=1, tenant_id=tid_a)

    with patch("src.tenant_scope.resolve_tenant", return_value=tid_b):
        c = TestClient(app)
        r = c.patch(f"/api/reservations/{rid}", json={"nama": "Hacked"})
        assert r.status_code == 404
        r = c.delete(f"/api/reservations/{rid}")
        assert r.status_code == 404

    with patch("src.tenant_scope.resolve_tenant", return_value=tid_a):
        c = TestClient(app)
        r = c.patch(f"/api/reservations/{rid}", json={"nama": "A2"})
        assert r.status_code == 200

# tests/test_tickets_api.py
import os
import tempfile
import uuid

# A per-process database file: two worktrees or two runs of this suite must never
# share the same SQLite file (they used to collide on /tmp/test-pr1-api.db).
os.environ["VOICE_AGENT_DB"] = os.path.join(
    tempfile.gettempdir(), "test-tickets-api-%s.db" % uuid.uuid4().hex
)
import json
from fastapi import FastAPI
from fastapi.testclient import TestClient


def setup_function(_):
    from pathlib import Path
    p = Path(os.environ["VOICE_AGENT_DB"])
    if p.exists():
        p.unlink()
    from src import storage
    storage.DB_PATH = p
    storage.init_db()


def test_list_tickets_empty():
    from src.unified_server_tickets_routes import router
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    r = client.get("/api/tickets")
    assert r.status_code == 200
    assert r.json() == []


def test_create_ticket_via_api():
    from src.unified_server_tickets_routes import router
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    r = client.post("/api/tickets", json={
        "vertical": "villa",
        "slots": {"nama": "Budi", "tanggal": "2026-09-15", "pax": 2},
    })
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["id"] > 0


def test_get_ticket_by_id():
    from src import storage
    tid = storage.insert_ticket("villa", "c1", json.dumps({"nama": "Sari"}))
    from src.unified_server_tickets_routes import router
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    r = client.get(f"/api/tickets/{tid}")
    assert r.status_code == 200
    assert r.json()["vertical"] == "villa"


def test_list_tickets_status_filter():
    """?status=done must surface the done ticket, not just filter the newest N."""
    from src import storage
    storage.insert_ticket("villa", "c1", json.dumps({"nama": "Open1"}), status="open")
    storage.insert_ticket("villa", "c2", json.dumps({"nama": "Done1"}), status="done")
    from src.unified_server_tickets_routes import router
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    r = client.get("/api/tickets?status=done")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 1
    assert rows[0]["status"] == "done"

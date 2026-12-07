# tests/test_tickets_storage.py
import os
os.environ.setdefault("VOICE_AGENT_DB", "/tmp/test-pr1-tickets.db")
import json
from src import storage
from src.storage import (
    insert_ticket, find_tickets, get_ticket_by_id, update_ticket,
)


def setup_function(_):
    if os.path.exists(os.environ["VOICE_AGENT_DB"]):
        os.unlink(os.environ["VOICE_AGENT_DB"])
    storage.DB_PATH = storage.Path(os.environ["VOICE_AGENT_DB"])
    storage.init_db()


def teardown_function(_):
    if os.path.exists(os.environ["VOICE_AGENT_DB"]):
        os.unlink(os.environ["VOICE_AGENT_DB"])


def test_insert_and_get_ticket():
    tid = insert_ticket(
        vertical="villa",
        call_id="call-1",
        slots_json=json.dumps({"nama": "Budi", "tanggal": "2026-09-15", "pax": 2}),
    )
    assert tid > 0
    t = get_ticket_by_id(tid)
    assert t["vertical"] == "villa"
    assert json.loads(t["slots_json"])["nama"] == "Budi"


def test_find_tickets_with_filters():
    insert_ticket("villa", "c1", json.dumps({"nama": "Budi"}))
    insert_ticket("villa", "c2", json.dumps({"nama": "Sari"}))
    insert_ticket("clinic", "c3", json.dumps({"nama": "Budi"}))
    results = find_tickets(vertical="villa", filters={"nama": "Budi"})
    assert len(results) == 1
    assert results[0]["vertical"] == "villa"


def test_update_ticket_status():
    tid = insert_ticket("villa", "c1", json.dumps({"nama": "Budi"}))
    ok = update_ticket(tid, status="confirmed")
    assert ok is True
    t = get_ticket_by_id(tid)
    assert t["status"] == "confirmed"


def test_update_ticket_invalid_id():
    assert update_ticket(99999, status="x") is False
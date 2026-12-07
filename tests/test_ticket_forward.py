"""NR-17 — tiket panggilan WA sampai ke dashboard pemilik.

Tiket "catat & teruskan" (NR-16) ditulis ke SQLite container tenant; dashboard
/api/tickets membaca SQLite host. Dulu tak ada relay → "saya teruskan ke tim"
tak pernah sampai ke siapa pun. Kini container → POST /control/v1/tickets
(kunci ingest) → upsert per (tenant, panggilan) di host.
"""
from __future__ import annotations

import json
import os
import threading

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import storage
import src.control_plane.usage as usage

TENANT = "a540b24a-8599-40dc-9b9a-147922de847d"


def _fresh_db(tmp_path, monkeypatch):
    db = tmp_path / "va.db"
    monkeypatch.setenv("VOICE_AGENT_DB", str(db))
    monkeypatch.setattr(storage, "DB_PATH", db)
    storage.init_db()


def _client(monkeypatch, key_ok=True) -> TestClient:
    monkeypatch.setattr(usage, "_verify_ingest_key", lambda raw, tid: key_ok and raw == "kunci-ingest-uji")
    app = FastAPI()
    app.include_router(usage.router)
    return TestClient(app)


def _payload(**kw) -> dict:
    p = {"tenant_id": TENANT, "call_id": "call_1791306392", "vertical": "restaurant", "status": "open",
         "notes": None, "slots": {"kebutuhan": "reservasi besok jam empat sore", "penelepon": "Salsa"}}
    p.update(kw)
    return p


def test_relay_upsert_satu_tiket_per_panggilan(tmp_path, monkeypatch):
    _fresh_db(tmp_path, monkeypatch)
    c = _client(monkeypatch)
    h = {"Authorization": "Bearer kunci-ingest-uji"}
    r1 = c.post("/control/v1/tickets", json=_payload(), headers=h)
    r2 = c.post("/control/v1/tickets", json=_payload(status="escalated", slots={"kebutuhan": "x", "pax": 2}), headers=h)
    assert r1.status_code == 200 and r2.status_code == 200 and r1.json()["id"] == r2.json()["id"]
    rows = storage.find_tickets(tenant_id=TENANT, limit=10)
    assert len(rows) == 1 and rows[0]["status"] == "escalated"
    assert json.loads(rows[0]["slots_json"]) == {"kebutuhan": "x", "pax": 2}
    assert storage.find_tickets(tenant_id="tenant-lain", limit=10) == [], "tenant lain tak melihatnya"


def test_relay_menolak_kunci_salah_dan_payload_rusak(tmp_path, monkeypatch):
    _fresh_db(tmp_path, monkeypatch)
    c = _client(monkeypatch)
    assert c.post("/control/v1/tickets", json=_payload(), headers={"Authorization": "Bearer kunci-palsu-123"}).status_code == 401
    assert c.post("/control/v1/tickets", json=_payload()).status_code == 401
    h = {"Authorization": "Bearer kunci-ingest-uji"}
    for bad in (_payload(tenant_id="bukan-uuid"), _payload(call_id="'; drop table tickets; --"),
                _payload(status="confirmed"), _payload(slots="teks"), _payload(vertical="Resto Besar")):
        assert c.post("/control/v1/tickets", json=bad, headers=h).status_code == 400, bad
    assert storage.find_tickets(tenant_id=TENANT, limit=10) == []


def test_container_meneruskan_tiket_beserta_penelepon(tmp_path, monkeypatch):
    """capture_request di container (INGEST_KEY+TENANT_ID) → report_ticket dengan
    kebutuhan + identitas WA penelepon dari tabel calls."""
    _fresh_db(tmp_path, monkeypatch)
    monkeypatch.setenv("TENANT_ID", TENANT)
    monkeypatch.setenv("INGEST_KEY", "kunci-ingest-uji")
    storage.start_call("call-fwd-1", caller="Salsa", tenant_id=TENANT)
    sent: list[dict] = []
    done = threading.Event()
    import src.telemetry as telemetry

    monkeypatch.setattr(telemetry, "report_ticket", lambda t: (sent.append(t), done.set(), True)[2])
    from src.booking import load_profile
    from src.ticket import capture_request

    r = capture_request({"kebutuhan": "reservasi meja", "_call_id": "call-fwd-1"}, load_profile("restaurant"))
    assert r["ok"] and done.wait(5)
    assert sent[0]["call_id"] == "call-fwd-1" and sent[0]["status"] == "open"
    assert sent[0]["slots"] == {"kebutuhan": "reservasi meja", "penelepon": "Salsa", "nama": "Salsa"}


def test_host_tanpa_ingest_key_tidak_meneruskan(tmp_path, monkeypatch):
    _fresh_db(tmp_path, monkeypatch)
    monkeypatch.delenv("INGEST_KEY", raising=False)
    import src.telemetry as telemetry

    monkeypatch.setattr(telemetry, "report_ticket", lambda t: (_ for _ in ()).throw(AssertionError("tak boleh")))
    from src.booking import load_profile
    from src.ticket import capture_request

    assert capture_request({"kebutuhan": "x", "_call_id": "c-host"}, load_profile("restaurant"))["ok"]
    assert os.environ.get("INGEST_KEY") is None

"""Tenant locale must reach every renderer that speaks for a tenant.

Two paths are covered here:

* ``src.flow.runtime`` (D-A single-turn hints) — fed by the tenant's
  ``agent_config.language`` through the Flow REST route;
* ticket drafting (``src.unified_server_tickets_routes``) — the staff review
  message must be written in the tenant's language.

The English case is explicit: threading the locale must not turn every tenant
into an Indonesian one.
"""
from __future__ import annotations

import json
import os

from fastapi import FastAPI
from fastapi.testclient import TestClient

TENANT_ID = "55555555-5555-4555-8555-555555555555"
SUB = "66666666-6666-4666-8666-666666666666"

# A need with NO stored ``ask`` text: the generated fallback is what follows
# ``locale``; owner-authored questions stay verbatim in both languages.
FLOW = {
    "version": 1,
    "template": "blank",
    "needs": [
        {
            "id": "tanya_nama",
            "name": "Nama tamu",
            "lib": "reservasi",
            "action": "capture",
            "when": ["mau reservasi"],
            "fields": [{"key": "nama", "label": "nama lengkap", "type": "text", "req": True}],
        }
    ],
    "rules": {},
}

ROW = {
    "id": TENANT_ID,
    "name": "Warung Sari",
    "vertical": "restaurant",
    "status": "active",
    "agent_config": {"greeting": "Halo, Warung Sari.", "language": "id"},
    "agent_config_draft": {},
    "workflow_config": {},
    "config_published_at": None,
    "automation_enabled": True,
}


def _render_hint(locale: str) -> str:
    from src.flow import ask_gate as gate
    from src.flow import runtime as rt

    state = gate.FlightState()
    state.need_id = "tanya_nama"
    return "\n".join(rt.turn_hint(state, FLOW, locale=locale))


def test_runtime_hint_renders_the_indonesian_fallback():
    hint = _render_hint("id")
    assert "Boleh sebutkan nama lengkap?" in hint
    assert "Could you tell me the nama lengkap?" not in hint


def test_runtime_hint_renders_the_english_fallback():
    hint = _render_hint("en")
    assert "Could you tell me the nama lengkap?" in hint
    assert "Boleh sebutkan nama lengkap?" not in hint


def test_runtime_recognises_both_localized_fallbacks_as_asked():
    from src.flow import runtime as rt

    need = FLOW["needs"][0]
    assert rt.asked_key_in("Boleh sebutkan nama lengkap?", need, locale="id") == "nama"
    assert rt.asked_key_in("Could you tell me the nama lengkap?", need, locale="en") == "nama"


def _flow_client(monkeypatch, language: str) -> TestClient:
    import src.unified_server as us
    import src.unified_server_flow_routes as fr

    monkeypatch.setenv("SUPABASE_URL", "http://stub-supabase")
    monkeypatch.setattr(us, "_verify_jwt", lambda tok: {"sub": SUB})
    monkeypatch.setattr(fr, "resolve_tenant_strict", lambda req: TENANT_ID)
    row = {**ROW, "agent_config": {**ROW["agent_config"], "language": language}}
    monkeypatch.setattr(fr, "_tenant_row", lambda tid: dict(row))
    return TestClient(us.app, headers={"Authorization": "Bearer fake-token-for-tests"})


def test_flow_uji_follows_the_indonesian_tenant_language(monkeypatch):
    client = _flow_client(monkeypatch, "id")
    r = client.post("/api/agents/me/flow/uji", json={"flow": FLOW, "utterances": ["mau reservasi"]})
    assert r.status_code == 200, r.text
    assert r.json()["next_question"] == "Boleh sebutkan nama lengkap?"


def test_flow_uji_keeps_english_for_an_english_tenant(monkeypatch):
    client = _flow_client(monkeypatch, "en")
    r = client.post("/api/agents/me/flow/uji", json={"flow": FLOW, "utterances": ["mau reservasi"]})
    assert r.status_code == 200, r.text
    assert r.json()["next_question"] == "Could you tell me the nama lengkap?"


# --------------------------------------------------------------- tickets ---


def setup_function(_):
    from pathlib import Path

    os.environ["VOICE_AGENT_DB"] = "/tmp/test-tenant-locale.db"
    path = Path(os.environ["VOICE_AGENT_DB"])
    if path.exists():
        path.unlink()
    from src import storage

    storage.DB_PATH = path
    storage.init_db()


def _ticket_client() -> TestClient:
    from src.unified_server_tickets_routes import router

    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _draft_for(locale: str) -> dict:
    from src import storage

    ticket_id = storage.insert_ticket(
        "restaurant",
        None,
        json.dumps({"nama": "Rina", "tanggal": "2099-12-31", "jam": "19.00", "pax": 4}),
    )
    client = _ticket_client()
    import src.unified_server_tickets_routes as tr

    original = tr._tenant_locale
    tr._tenant_locale = lambda tid: locale
    try:
        r = client.get(f"/api/tickets/{ticket_id}/wa-draft", params={"action": "confirm"})
    finally:
        tr._tenant_locale = original
    assert r.status_code == 200, r.text
    return r.json()


def test_ticket_locale_is_read_from_the_tenant_record(monkeypatch):
    import src.control_plane.db as db
    import src.unified_server_tickets_routes as tr

    seen: dict[str, str] = {}

    def fake_psql(sql: str, tuples_only: bool = False, **kwargs):
        seen["sql"] = sql
        return "id"

    monkeypatch.setattr(db, "psql", fake_psql)
    assert tr._tenant_locale(TENANT_ID) == "id"
    assert "agent_config->>'language'" in seen["sql"]
    assert TENANT_ID in seen["sql"]


def test_ticket_locale_falls_back_to_english(monkeypatch):
    import src.control_plane.db as db
    import src.unified_server_tickets_routes as tr

    monkeypatch.setattr(db, "psql", lambda *a, **k: "")
    assert tr._tenant_locale(TENANT_ID) == "en"


def test_ticket_draft_uses_the_indonesian_tenant_language():
    body = _draft_for("id")
    assert "terima kasih sudah menghubungi kami" in body["message"]
    assert "thank you for contacting us" not in body["message"]


def test_ticket_draft_uses_english_for_an_english_tenant():
    body = _draft_for("en")
    assert "thank you for contacting us" in body["message"]
    assert "terima kasih sudah menghubungi kami" not in body["message"]

"""F1/F5 — endpoint Alur agen dan Otomasi (REVAMP-FLOW-20261117).

Pola test_agent_routes.py: TestClient + SUPABASE_URL stub + monkeypatch
`us._verify_jwt`; lapisan data (PostgREST) dimock per-fungsi.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

TENANT_ID = "55555555-5555-4555-8555-555555555555"
SUB = "66666666-6666-4666-8666-666666666666"
AUTOMATION_ID = "77777777-7777-4777-8777-777777777777"

ROW = {
    "id": TENANT_ID,
    "name": "Warung Sari",
    "vertical": "restaurant",
    "status": "active",
    "agent_config": {"greeting": "Halo, Warung Sari.", "kb_basic": {
        "business_hours": "Setiap hari 10:00-22:00", "services": "Makan malam, Acara privat"}},
    "agent_config_draft": {"greeting": "Halo, Warung Sari."},
    "workflow_config": {},
    "config_published_at": None,
    "automation_enabled": True,
}


@pytest.fixture()
def client(monkeypatch):
    import src.unified_server as us

    monkeypatch.setenv("SUPABASE_URL", "http://stub-supabase")
    monkeypatch.setattr(us, "_verify_jwt", lambda tok: {"sub": SUB})
    yield TestClient(us.app)


def _auth():
    return {"Authorization": "Bearer fake-token-for-tests"}


@pytest.fixture()
def routes(monkeypatch):
    """Router dengan lapisan data dimock; kembalikan modulnya untuk diperiksa."""
    import src.unified_server_flow_routes as fr

    monkeypatch.setattr(fr, "resolve_tenant_strict", lambda req: TENANT_ID)
    monkeypatch.setattr(fr, "_tenant_row", lambda tid: dict(ROW))
    monkeypatch.setattr(fr, "_patch_tenant", lambda tid, cols: True)
    monkeypatch.setattr(fr, "_update", lambda table, row_id, payload: {"id": row_id, **payload})
    monkeypatch.setattr(fr, "_automations", lambda tid: [])
    monkeypatch.setattr(fr, "_run_counts", lambda tid: {})
    return fr


def _needs_auth(client):
    r = client.get("/api/agents/me/flow")
    assert r.status_code == 401


# ------------------------------------------------------------------- auth ---


def test_flow_requires_jwt(client, routes):
    _needs_auth(client)


def test_flow_403_without_tenant(client, routes, monkeypatch):
    from src.tenant_scope import TenantResolutionError
    import src.unified_server_flow_routes as fr

    def _boom(req):
        raise TenantResolutionError("no_tenant")

    monkeypatch.setattr(fr, "resolve_tenant_strict", _boom)
    r = client.get("/api/agents/me/flow", headers=_auth())
    assert r.status_code == 403


def test_flow_503_when_tenant_unreadable(client, routes, monkeypatch):
    import src.unified_server_flow_routes as fr

    monkeypatch.setattr(fr, "_tenant_row", lambda tid: None)
    r = client.get("/api/agents/me/flow", headers=_auth())
    assert r.status_code == 503


# ------------------------------------------------------------------- flow ---


def test_get_flow_returns_migrated_draft_and_checks(client, routes):
    r = client.get("/api/agents/me/flow", headers=_auth())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["tenant_id"] == TENANT_ID
    assert body["draft"]["template"] == "blank"
    assert body["draft_migrated"] is True
    assert body["catalog"]["needLibrary"]["reservasi"]["name"] == "Reservasi meja"
    assert any(c["text"].startswith("Belum ada kebutuhan aktif") for c in body["checks"])


def test_flow_checks_follow_install_language_and_expose_stable_codes(client, routes, monkeypatch):
    import src.unified_server_flow_routes as fr

    def _row(language: str) -> dict:
        return {
            **ROW,
            "agent_config": {
                "greeting": "Hello, Warung Sari.",
                "kb_basic": {},
                "language": language,
            },
        }

    monkeypatch.setattr(fr, "_tenant_row", lambda tid: _row("en"))
    en = client.get("/api/agents/me/flow", headers=_auth()).json()["checks"]
    by_code = {c["code"]: c for c in en if "code" in c}
    assert "no_active_needs" in by_code and "hours_not_set" in by_code
    assert by_code["hours_not_set"]["text"] == (
        "Service hours are not set in Knowledge, so after-hours rules are not active yet."
    )
    assert "Jam layanan" not in "\n".join(c["text"] for c in en)

    monkeypatch.setattr(fr, "_tenant_row", lambda tid: _row("id"))
    id_checks = client.get("/api/agents/me/flow", headers=_auth()).json()["checks"]
    id_by_code = {c["code"]: c for c in id_checks if "code" in c}
    assert id_by_code["hours_not_set"]["text"] == (
        "Jam layanan belum diisi di Pengetahuan, jadi aturan di luar jam belum berlaku."
    )
    assert id_by_code["no_active_needs"]["text"].startswith("Belum ada kebutuhan aktif")


def test_patch_flow_saves_normalized_draft_and_reports_dirty(client, routes):
    import src.flow.schema as schema

    flow = schema.build_flow("receptionist", "restaurant")
    r = client.patch("/api/agents/me/flow", headers=_auth(), json={"flow": flow})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [n["lib"] for n in body["draft"]["needs"]] == ["reservasi", "acara", "hubungi"]
    assert body["dirty"] is True
    assert not [c for c in body["checks"] if c["level"] == "error"]


def test_patch_flow_rejects_a_document_outside_the_schema(client, routes):
    r = client.patch("/api/agents/me/flow", headers=_auth(),
                     json={"flow": {"version": 1, "template": "salah", "needs": [], "rules": {}}})
    assert r.status_code == 422, r.text


def test_patch_flow_flags_link_action_without_a_link(client, routes):
    import src.flow.schema as schema

    flow = schema.build_flow("blank", "restaurant")
    brosur = schema.need_from_library("brosur")
    flow["needs"] = [brosur]
    r = client.patch("/api/agents/me/flow", headers=_auth(), json={"flow": flow})
    assert r.status_code == 200
    errors = [c for c in r.json()["checks"] if c["level"] == "error"]
    assert any("tautan" in c["text"] for c in errors), errors


def test_preview_returns_backend_rendered_instructions(client, routes):
    import src.flow.schema as schema

    flow = schema.build_flow("receptionist", "restaurant")
    r = client.post("/api/agents/me/flow/preview", headers=_auth(), json={"flow": flow})
    assert r.status_code == 200, r.text
    text = r.json()["instructions"]
    assert "Lima tahap" not in text  # bukan salinan UI
    # A tenant with no language configured gets the English renderer; the need
    # name and the owner-authored question are data and stay as stored.
    assert "Greet:" in text and "Reservasi meja" in text
    assert "Untuk berapa orang?" in text
    assert "Service hours: 10:00 to 22:00." in text


def test_preview_follows_the_tenant_language(client, routes, monkeypatch):
    import src.flow.schema as schema
    import src.unified_server_flow_routes as fr

    monkeypatch.setattr(
        fr, "_tenant_row",
        lambda tid: {**ROW, "agent_config": {**ROW["agent_config"], "language": "id"}},
    )
    flow = schema.build_flow("receptionist", "restaurant")
    r = client.post("/api/agents/me/flow/preview", headers=_auth(), json={"flow": flow})
    assert r.status_code == 200, r.text
    text = r.json()["instructions"]
    assert "Menyapa" in text
    assert "Jam layanan: 10:00 sampai 22:00." in text
    assert "Service hours:" not in text


def test_catalog_endpoint_exposes_the_shared_catalog(client):
    r = client.get("/api/agents/me/flow/catalog", headers=_auth())
    assert r.status_code == 200
    body = r.json()
    assert len(body["agentTemplates"]) == 4
    assert set(body["defaultRules"]) == {"afterHours", "silence", "spam", "faq", "unsure"}


# -------------------------------------------------------------- otomasi ----


def test_templates_gallery_has_seven_templates(client):
    r = client.get("/api/automations/templates", headers=_auth())
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 7
    assert {i["id"] for i in items} == {
        "call_summary", "dropped_call", "reminder", "stale", "csat", "followup_info", "webhook"
    }
    assert all(i["how_it_works"] for i in items)


def test_create_from_template_starts_as_draft_and_never_active(client, routes, monkeypatch):
    import src.unified_server_flow_routes as fr

    captured: dict = {}

    def _insert(table, payload):
        captured.update(payload)
        return {"id": AUTOMATION_ID, **payload}

    monkeypatch.setattr(fr, "_insert", _insert)
    r = client.post("/api/automations", headers=_auth(), json={"template_id": "reminder"})
    assert r.status_code == 200, r.text
    assert captured["status"] == "draft"
    assert captured["audience"] == "customer"
    assert captured["tenant_id"] == TENANT_ID
    assert captured["live"]["name"] == "Pengingat sehari sebelumnya"
    assert r.json()["status"] == "draft"


def test_create_rejects_customer_automation_that_is_born_active(client, routes):
    r = client.post("/api/automations", headers=_auth(),
                    json={"template_id": "reminder", "status": "active"})
    assert r.status_code == 409
    assert "draf" in r.json()["detail"]


def test_create_blank_automation(client, routes, monkeypatch):
    import src.unified_server_flow_routes as fr

    monkeypatch.setattr(fr, "_insert", lambda t, p: {"id": AUTOMATION_ID, **p})
    r = client.post("/api/automations", headers=_auth(), json={})
    assert r.status_code == 200
    assert r.json()["draft"]["steps"] == []


def test_list_includes_seven_day_run_counts(client, routes, monkeypatch):
    import src.unified_server_flow_routes as fr

    monkeypatch.setattr(fr, "_automations", lambda tid: [{
        "id": AUTOMATION_ID, "tenant_id": tid, "template_id": "call_summary",
        "status": "active", "live": {"name": "Ringkasan"}, "draft": {"name": "Ringkasan"},
        "audience": "team", "created_at": None, "updated_at": None, "activated_at": None,
    }])
    monkeypatch.setattr(fr, "_run_counts", lambda tid: {AUTOMATION_ID: 19})
    r = client.get("/api/automations", headers=_auth())
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert item["runs_7d"] == 19
    assert item["dirty"] is False
    assert item["status"] == "active"


def test_activate_is_refused_by_the_server_until_placeholders_are_filled(client, routes, monkeypatch):
    """Skenario acceptance 13 (K20): Aktifkan ditolak server, bukan hanya tombol."""
    import src.automation.version as V
    import src.unified_server_flow_routes as fr

    version = V.from_template("followup_info")
    monkeypatch.setattr(fr, "_select", lambda table, params: [{
        "id": AUTOMATION_ID, "tenant_id": TENANT_ID, "template_id": "followup_info",
        "status": "draft", "live": version, "draft": version, "audience": "customer",
        "created_at": None, "updated_at": None, "activated_at": None,
    }] if table == "automations" else [])
    r = client.post(f"/api/automations/{AUTOMATION_ID}/activate", headers=_auth())
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert any("Ganti isian [tautan info]" in e for e in detail["errors"])


def test_activate_succeeds_once_the_placeholder_is_replaced(client, routes, monkeypatch):
    import src.automation.version as V
    import src.unified_server_flow_routes as fr

    version = V.normalize_version(V.from_template("followup_info"))
    for step in V.walk(version["steps"]):
        if step.get("type") == "message":
            step["text"] = step["text"].replace("[tautan info]", "https://contoh.id/menu")
    state = {"row": {
        "id": AUTOMATION_ID, "tenant_id": TENANT_ID, "template_id": "followup_info",
        "status": "draft", "live": {}, "draft": version, "audience": "customer",
        "created_at": None, "updated_at": None, "activated_at": None,
    }}
    monkeypatch.setattr(fr, "_select", lambda table, params: [state["row"]] if table == "automations" else [])

    def _update(table, row_id, payload):
        state["row"] = {**state["row"], **payload}
        return state["row"]

    monkeypatch.setattr(fr, "_update", _update)
    r = client.post(f"/api/automations/{AUTOMATION_ID}/activate", headers=_auth())
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "active"
    assert r.json()["live"]["steps"]


def test_patch_cannot_activate_directly(client, routes, monkeypatch):
    import src.unified_server_flow_routes as fr

    monkeypatch.setattr(fr, "_select", lambda table, params: [{
        "id": AUTOMATION_ID, "tenant_id": TENANT_ID, "template_id": None, "status": "draft",
        "live": {}, "draft": {}, "audience": "team",
        "created_at": None, "updated_at": None, "activated_at": None,
    }] if table == "automations" else [])
    r = client.patch(f"/api/automations/{AUTOMATION_ID}", headers=_auth(),
                     json={"status": "active"})
    assert r.status_code == 409
    assert "Aktifkan" in r.json()["detail"]


def test_patch_rejects_a_version_outside_the_schema(client, routes, monkeypatch):
    import src.unified_server_flow_routes as fr

    monkeypatch.setattr(fr, "_select", lambda table, params: [{
        "id": AUTOMATION_ID, "tenant_id": TENANT_ID, "template_id": None, "status": "draft",
        "live": {}, "draft": {}, "audience": "team",
        "created_at": None, "updated_at": None, "activated_at": None,
    }] if table == "automations" else [])
    r = client.patch(f"/api/automations/{AUTOMATION_ID}", headers=_auth(),
                     json={"version": {"name": "X", "trigger": {"type": "salah"}, "steps": []}})
    assert r.status_code == 422


def test_dry_run_returns_intents_and_never_sends(client, routes, monkeypatch):
    """Skenario acceptance 14: uji interaktif tanpa pengiriman nyata."""
    import src.automation.version as V
    import src.unified_server_flow_routes as fr

    version = V.from_template("call_summary")
    monkeypatch.setattr(fr, "_select", lambda table, params: [{
        "id": AUTOMATION_ID, "tenant_id": TENANT_ID, "template_id": "call_summary",
        "status": "active", "live": version, "draft": version, "audience": "team",
        "created_at": None, "updated_at": None, "activated_at": None,
    }] if table == "automations" else [])
    r = client.post(f"/api/automations/{AUTOMATION_ID}/dry-run", headers=_auth(),
                    json={"answers": {}, "sample": {"nama": "Rina"}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["result"]["status"] == "done"
    assert body["would_send"][0]["channel"] == "team"
    assert "Rina" in body["would_send"][0]["text"]
    assert "tidak mengirim apa pun" in body["note"]


def test_dry_run_ask_waits_for_an_answer_instead_of_sending(client, routes, monkeypatch):
    import src.automation.version as V
    import src.unified_server_flow_routes as fr

    version = V.from_template("csat")
    monkeypatch.setattr(fr, "_select", lambda table, params: [{
        "id": AUTOMATION_ID, "tenant_id": TENANT_ID, "template_id": "csat",
        "status": "active", "live": version, "draft": version, "audience": "customer",
        "created_at": None, "updated_at": None, "activated_at": None,
    }] if table == "automations" else [])
    first = client.post(f"/api/automations/{AUTOMATION_ID}/dry-run", headers=_auth(), json={})
    assert first.status_code == 200
    assert first.json()["result"]["status"] in ("waiting", "done")
    ask_id = next(s["id"] for s in V.walk(version["steps"]) if s["type"] == "ask")
    answered = client.post(f"/api/automations/{AUTOMATION_ID}/dry-run", headers=_auth(),
                           json={"answers": {ask_id: "2"}})
    assert answered.status_code == 200
    kinds = [s["type"] for s in answered.json()["result"]["steps"]]
    assert "branch" in kinds and "notify" in kinds


def test_off_and_delete_are_tenant_scoped(client, routes, monkeypatch):
    import src.unified_server_flow_routes as fr

    monkeypatch.setattr(fr, "_select", lambda table, params: [])
    assert client.post(f"/api/automations/{AUTOMATION_ID}/off", headers=_auth()).status_code == 404
    assert client.delete(f"/api/automations/{AUTOMATION_ID}", headers=_auth()).status_code == 404


# ------------------------------------------------- pasang template (F6/K17) --

@pytest.fixture
def installer(monkeypatch, routes):
    from src.flow.schema import link_automations
    captured = {}
    def install(params):
        captured.update(params)
        linked = {p['template_id']: f"row-{p['template_id']}" for p in params['p_presets']}
        return {'draft': link_automations(params['p_flow'], linked),
                'automations_installed': sorted(linked), 'notes': []}
    monkeypatch.setattr(routes, '_install_agent_template', install)
    return captured


def test_apply_template_builds_flow_and_links_installed_automations(client, routes, installer):
    r = client.post("/api/agents/me/flow/apply-template", headers=_auth(),
                    json={"template": "receptionist", "vertical": "restaurant"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [n["lib"] for n in body["draft"]["needs"]] == ["reservasi", "acara", "hubungi"]
    # K21: otomasi lahir sebagai draf; yang ke tim naik aktif bila pemeriksaan lulus.
    assert {row["template_id"] for row in installer["p_presets"]} == {"call_summary", "reminder", "followup_info"}
    acara = next(n for n in body["draft"]["needs"] if n["lib"] == "acara")
    assert acara["automation"], "kebutuhan tersambung ke otomasi yang benar-benar dipasang"
    assert installer["p_replace"] is False
    assert all(not p["activate"] for p in installer["p_presets"] if p["audience"] == "customer")
    assert body["automations_installed"]


def test_apply_template_keeps_the_flow_when_automations_cannot_be_created(client, routes, monkeypatch):
    """Migrasi otomasi belum diterapkan: pilihan pemilik tidak boleh hilang."""
    import src.unified_server_flow_routes as fr

    monkeypatch.setattr(fr, "_install_agent_template", lambda params: None)
    saved: dict = {}
    monkeypatch.setattr(fr, "_save_flow_without_presets", lambda tid, row, flow, phone: saved.update(flow))
    r = client.post("/api/agents/me/flow/apply-template", headers=_auth(),
                    json={"template": "receptionist", "vertical": "clinic"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["automations_installed"] == []
    assert body["notes"], "respons harus jujur menyebut otomasi belum terpasang"
    saved_flow = saved
    assert saved_flow["needs"][0]["lib"] == "janji"
    assert all(n["automation"] == "" for n in saved_flow["needs"])


def test_apply_template_rejects_unknown_template(client, routes):
    r = client.post("/api/agents/me/flow/apply-template", headers=_auth(),
                    json={"template": "robot"})
    assert r.status_code == 422


def test_apply_template_stores_optional_admin_phone(client, routes, installer):
    r = client.post("/api/agents/me/flow/apply-template", headers=_auth(),
                    json={"template": "blank", "admin_phone": "0812 0000 0001"})
    assert r.status_code == 200
    assert installer["p_phone"] == "0812 0000 0001"


@pytest.mark.parametrize("value,expected", [
    ("0812 0000 0001", "+6281200000001"),
    ("62 812-0000-0001", "+6281200000001"),
    ("+1 (202) 555-0124", "+12025550124"),
    ("+44 7700 900123", "+447700900123"),
])
def test_onboarding_template_saves_normalized_phone_for_owner(client, routes, installer, value, expected):
    request_id = "00000000-0000-4000-8000-000000000080"
    payload = {"tenant_id": TENANT_ID, "template": "blank", "request_id": request_id, "admin_phone": value}
    response = client.post("/api/onboarding/template", headers=_auth(), json=payload)
    assert response.status_code == 200, response.text
    assert (installer["p_tenant"], installer["p_phone"], installer["p_request"]) == (TENANT_ID, expected, request_id)
    assert installer["p_vertical"] == ROW["vertical"]


@pytest.mark.parametrize("fields", [
    {}, {"admin_phone": ""}, {"admin_phone": " "}, {"admin_phone": "0812abc0000001"},
    {"admin_phone": "12345"}, {"admin_phone": "+44 77+00 900123"},
    {"admin_phone": "+06 812345678"}, {"admin_phone": "00000000000"},
    {"admin_phone": "+62 08123456789"}, {"admin_phone": "+44123456789012345"},
])
def test_onboarding_template_rejects_missing_or_malformed_phone_before_install(client, routes, installer, fields):
    payload = {"tenant_id": TENANT_ID, "template": "blank", "request_id": "00000000-0000-4000-8000-000000000080", **fields}
    response = client.post("/api/onboarding/template", headers=_auth(), json=payload)
    assert response.status_code == 422
    assert installer == {}


def test_onboarding_template_derives_business_from_session_not_body(client, routes, installer):
    # The body's tenant_id is a deprecated client hint: the verified session
    # tenant wins, so a stale tab cannot target another business.
    payload = {"tenant_id": "00000000-0000-4000-8000-000000000090", "template": "blank",
               "request_id": "00000000-0000-4000-8000-000000000080", "admin_phone": "+12025550124"}
    response = client.post("/api/onboarding/template", headers=_auth(), json=payload)
    assert response.status_code == 200, response.text
    assert installer["p_tenant"] == TENANT_ID


def test_onboarding_cannot_finish_when_idempotent_storage_is_unavailable(client, routes, monkeypatch):
    monkeypatch.setattr(routes, "_install_agent_template", lambda params: None)
    monkeypatch.setattr(routes, "_save_flow_without_presets", lambda *args: pytest.fail("unexpected legacy write"))
    payload = {"tenant_id": TENANT_ID, "template": "blank", "request_id": "00000000-0000-4000-8000-000000000080",
               "admin_phone": "+12025550124"}
    response = client.post("/api/onboarding/template", headers=_auth(), json=payload)
    assert response.status_code == 503


@pytest.mark.parametrize("vertical,expected", [
    ("restaurant", ["reservasi", "acara", "hubungi"]),
    ("villa", ["villa", "jemput", "hubungi"]),
    ("clinic", ["janji", "hubungi"]),
    ("retail", ["stok", "pesanan", "hubungi"]),
    ("properti", ["survei", "hubungi"]),
    ("logistik", ["resi", "alamat", "hubungi"]),
])
def test_receptionist_template_is_right_for_every_vertical(client, routes, installer, vertical, expected):
    """Skenario acceptance 16: template terpasang benar untuk enam jenis bisnis."""
    r = client.post("/api/agents/me/flow/apply-template", headers=_auth(),
                    json={"template": "receptionist", "vertical": vertical})
    assert r.status_code == 200, r.text
    assert [n["lib"] for n in r.json()["draft"]["needs"]] == expected


def test_flow_payload_previews_template_needs_per_vertical(client, routes, monkeypatch):
    """Layar Tugas agen tidak menyalin aturan pemasangan: server menghitungnya."""
    import src.unified_server_flow_routes as fr

    row = dict(ROW)
    row["vertical"] = "clinic"
    monkeypatch.setattr(fr, "_tenant_row", lambda tid: row)
    body = client.get("/api/agents/me/flow", headers=_auth()).json()
    libs = body["template_libs"]
    assert set(libs) == {"receptionist", "support", "sales", "blank"}
    assert libs["receptionist"] == ["Janji periksa", "Minta dihubungi"]
    assert libs["support"] == ["Keluhan", "Minta dihubungi"]
    assert libs["blank"] == []


# ------------------------------------------------- Uji agen (F8, jejak) -----

def _built(**kw):
    import src.flow.schema as schema

    return schema.build_flow(kw.get("template", "receptionist"), kw.get("vertical", "restaurant"))


def test_uji_returns_a_runtime_trace(client, routes):
    r = client.post("/api/agents/me/flow/uji", headers=_auth(),
                    json={"flow": _built(),
                          "utterances": ["Saya mau reservasi meja untuk empat orang besok malam."]})
    assert r.status_code == 200, r.text
    body = r.json()
    turn = body["turns"][0]
    assert body["need_name"] == "Reservasi meja"
    assert turn["need_name"] == "Reservasi meja"
    assert "Tanggal = besok" in turn["read"]
    assert turn["next_question"] and turn["next_question"] != "Untuk berapa orang?"
    assert body["evidence"]["uses_live_decision_code"] is True
    assert body["evidence"]["uses_language_model"] is False
    assert body["greeting"]


def test_uji_greeting_follows_the_tenant_language(client, routes, monkeypatch):
    import src.unified_server_flow_routes as fr

    base = {**ROW, "agent_config": {"kb_basic": ROW["agent_config"]["kb_basic"]},
            "agent_config_draft": {}}
    monkeypatch.setattr(fr, "_tenant_row", lambda tid: dict(base))
    body = client.post("/api/agents/me/flow/uji", headers=_auth(),
                       json={"flow": _built(), "utterances": []}).json()
    assert body["greeting"].startswith("Hello, thank you for contacting Warung Sari.")

    indonesian = {**base, "agent_config": {**base["agent_config"], "language": "id"}}
    monkeypatch.setattr(fr, "_tenant_row", lambda tid: dict(indonesian))
    body = client.post("/api/agents/me/flow/uji", headers=_auth(),
                       json={"flow": _built(), "utterances": []}).json()
    assert body["greeting"].startswith("Halo, terima kasih sudah menghubungi Warung Sari.")


def test_uji_reads_the_draft_flow_so_the_owner_tests_before_publishing(client, routes, monkeypatch):
    """Alur yang diuji adalah DRAF, bukan yang sudah terbit."""
    import src.unified_server_flow_routes as fr

    draft = _built()
    draft["needs"][0]["when"] = ["pesan tempat duduk"]
    row = {**ROW, "agent_config_draft": {**ROW["agent_config_draft"], "flow": draft},
           "agent_config": {**ROW["agent_config"], "flow": _built()}}
    monkeypatch.setattr(fr, "_tenant_row", lambda tid: dict(row))

    hit = client.post("/api/agents/me/flow/uji", headers=_auth(),
                      json={"utterances": ["saya mau pesan tempat duduk"]})
    assert hit.status_code == 200
    assert hit.json()["need_name"] == "Reservasi meja"

    miss = client.post("/api/agents/me/flow/uji", headers=_auth(),
                       json={"utterances": ["saya mau reservasi meja"]})
    assert miss.json()["need_name"] == ""


def test_uji_refuses_a_flow_without_needs(client, routes):
    r = client.post("/api/agents/me/flow/uji", headers=_auth(),
                    json={"utterances": ["halo"], "flow": {"version": 1, "needs": []}})
    assert r.status_code == 409


def test_uji_rejects_an_invalid_flow(client, routes):
    r = client.post("/api/agents/me/flow/uji", headers=_auth(),
                    json={"utterances": ["halo"], "flow": {"version": 1, "needs": [
                        {"id": "x", "name": "X", "when": [], "fields": [], "action": "bukan_aksi"}]}})
    assert r.status_code == 422


def test_webhook_key_is_owner_only_and_write_only(client, routes, monkeypatch):
    import src.tenant_scope as scope

    monkeypatch.setattr(scope, '_sub_from_request', lambda req: SUB)
    owner = [False]
    configured = []
    def select(table, params):
        if table == 'tenants':
            assert params['id'] == 'eq.' + TENANT_ID and params['owner_id'] == 'eq.' + SUB
            return [{'id': TENANT_ID}] if owner[0] else []
        assert table == 'automation_webhook_credentials' and params['select'] == 'tenant_id'
        return [{'tenant_id': TENANT_ID}] if configured else []
    monkeypatch.setattr(routes, '_select', select)
    monkeypatch.setattr(routes.httpx, 'post', lambda *a, **kw: configured.append(kw['json'])
                        or type('OK', (), {'status_code': 204})())
    path = '/api/integrations/automation-webhook'
    assert client.get(path,headers=_auth()).status_code == 403
    owner[0] = True
    assert client.get(path,headers=_auth()).json() == {'configured':False}
    assert client.put(path,headers=_auth(),json={'signing_key':'short'}).status_code == 422
    assert client.put(path,headers=_auth(),json={'signing_key':'fixture-'*8}).json() == {'configured':True}
    assert client.get(path,headers=_auth()).json() == {'configured':True}
    assert configured[0]['tenant_id'] == TENANT_ID

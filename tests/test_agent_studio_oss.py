"""OSS Agent Studio backend — template catalog, blueprint, SOP, insights, uji.

Pola sama dengan test route lain: TestClient + SUPABASE_URL stub + monkeypatch
``us._verify_jwt``; lapisan penyimpanan tenant dimock lewat helper facade.
"""
from __future__ import annotations

import copy
from typing import Any

import pytest
from fastapi.testclient import TestClient

TENANT_A = "55555555-5555-4555-8555-555555555555"
TENANT_B = "77777777-7777-4777-8777-777777777777"
SUB = "66666666-6666-4666-8666-666666666666"

EXPECTED_FEATURES = {
    "templates": True,
    "workflow_branches": None,
    "procedures_max": 20,
    "evaluation": True,
    "data_collection_fields": 20,
    "audio_advanced": True,
    "queue": True,
    "queue_slots": 10,
    "queue_custom_hold_audio": True,
    "llm_presets": ["hemat", "seimbang", "mendalam"],
    "tools": ["handoff", "note", "booking", "notify", "webhook"],
    "kb_limit": None,
    "kb_crawl": True,
    "guardrails_custom": True,
    "voice_cloning": False,
    "topics": True,
    "testing_runs_per_month": 9999,
}


def _row(tenant_id: str, **overrides: Any) -> dict[str, Any]:
    row = {
        "id": tenant_id,
        "name": "Klinik Sehat",
        "vertical": "clinic",
        "status": "active",
        "agent_config": {},
        "agent_config_draft": {},
        "workflow_config": {},
        "config_published_at": None,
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
def store(monkeypatch):
    import src.unified_server_studio_routes as sr

    state: dict[str, str] = {"tenant": TENANT_A}
    rows: dict[str, dict[str, Any]] = {
        TENANT_A: _row(TENANT_A),
        TENANT_B: _row(TENANT_B, name="Kafe B", vertical="restaurant"),
    }
    writes: list[tuple[str, dict[str, Any]]] = []

    def patch_tenant(tenant_id: str, cols: dict[str, Any]) -> bool:
        writes.append((tenant_id, copy.deepcopy(cols)))
        rows[tenant_id].update(copy.deepcopy(cols))
        return True

    monkeypatch.setattr(sr, "_tid_or_http", lambda request: state["tenant"])
    monkeypatch.setattr(sr, "_tenant_row", lambda tenant_id: rows.get(tenant_id))
    monkeypatch.setattr(sr, "_patch_tenant", patch_tenant)
    yield state, rows, writes


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer fake-token-for-tests"}


def _apply(client: TestClient, template_id: str = "klinik-kesehatan", body: dict[str, Any] | None = None):
    return client.post(
        f"/api/agents/templates/{template_id}/apply",
        json=body or {},
        headers=_auth(),
    )


# ------------------------------------------------------------------ catalog --


def test_catalog_ships_ten_curated_templates_with_clean_plan_badge():
    from src import agent_templates

    catalog = agent_templates.template_catalog()

    assert len(catalog) == 10
    assert [item.template_id for item in catalog] == [
        "klinik-kesehatan",
        "hotel-villa",
        "salon-barbershop",
        "restoran-cafe",
        "customer-support",
        "sales-lead",
        "properti-kpr",
        "bengkel-otomotif",
        "pendidikan-kursus",
        "travel-tour",
    ]
    assert all(item.recommended_plan == "" for item in catalog)
    assert agent_templates.find_template("klinik_kesehatan").template_id == "klinik-kesehatan"
    assert agent_templates.find_template("tidak-ada") is None
    assert [item.template_id for item in agent_templates.filter_templates(q="klinik")] == [
        "klinik-kesehatan"
    ]
    assert [item.template_id for item in agent_templates.filter_templates(vertical="Hotels & Villas")] == [
        "hotel-villa"
    ]


# ---------------------------------------------------------------- templates --


def test_templates_list_requires_auth_and_returns_clean_summary(client, store):
    assert client.get("/api/agents/templates").status_code == 401

    r = client.get("/api/agents/templates", headers=_auth())

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["plan_code"] == "self_hosted"
    assert body["can_use"] is True
    assert body["note"] == ""
    assert len(body["templates"]) == 10
    assert all(item["recommended_plan"] == "" for item in body["templates"])
    assert set(body["templates"][0]) == {
        "template_id",
        "vertical",
        "name",
        "tagline",
        "industries",
        "step_count",
        "recommended_plan",
    }


def test_templates_list_filters_by_query_and_vertical(client, store):
    r = client.get("/api/agents/templates", params={"q": "reservation"}, headers=_auth())
    assert r.status_code == 200
    ids = {item["template_id"] for item in r.json()["templates"]}
    assert "hotel-villa" in ids

    r = client.get("/api/agents/templates", params={"vertical": "Klinik"}, headers=_auth())
    assert [item["template_id"] for item in r.json()["templates"]] == ["klinik-kesehatan"]


def test_template_detail_returns_catalog_copy_flow_and_clean_badge(client, store):
    r = client.get("/api/agents/templates/klinik-kesehatan", headers=_auth())

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["plan_code"] == "self_hosted"
    assert body["can_use"] is True
    detail = body["template"]
    assert detail["template_id"] == "klinik-kesehatan"
    assert detail["recommended_plan"] == ""
    assert detail["steps"] and detail["preview_turns"] and detail["procedures"]
    flow = body["flow"]
    assert set(flow) == {"nodes", "edges"}
    assert flow["nodes"] and flow["edges"]
    assert flow["nodes"][0]["node_id"] == flow["nodes"][0]["id"]
    assert flow["edges"][0]["source"] and flow["edges"][0]["target"]

    unknown = client.get("/api/agents/templates/tidak-ada", headers=_auth())
    assert unknown.status_code == 404


def test_apply_template_persists_synced_blueprint_and_honours_overrides(client, store):
    _, rows, _ = store
    rows[TENANT_A]["agent_config_draft"] = {
        "persona": {"tone": "hangat"},
        "greeting": "Sapaan lama",
    }

    r = _apply(client, "klinik-kesehatan")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["template_id"] == "klinik-kesehatan"
    assert body["warnings"] == []
    blueprint = body["blueprint"]
    assert blueprint["template_id"] == "klinik-kesehatan"
    assert blueprint["agent_name"] == "Clinic Receptionist"
    assert blueprint["audio"]["voice_id"] == "realtime-v1"

    draft = rows[TENANT_A]["agent_config_draft"]
    assert draft["blueprint"] == blueprint
    assert draft["greeting"] == blueprint["greeting"]
    assert draft["language"] == "en"
    assert draft["persona"] == {
        "tone": "hangat",
        "name": blueprint["agent_name"],
        "business_focus": blueprint["business_focus"],
    }

    r = _apply(
        client,
        "hotel-villa",
        {"voice_id": "voice-custom", "agent_name": "Resepsionis Villa"},
    )
    assert r.status_code == 200, r.text
    blueprint = r.json()["blueprint"]
    assert blueprint["agent_name"] == "Resepsionis Villa"
    assert blueprint["audio"]["voice_id"] == "voice-custom"
    assert rows[TENANT_A]["agent_config_draft"]["persona"]["name"] == "Resepsionis Villa"

    assert _apply(client, "tidak-ada").status_code == 404


# ---------------------------------------------------------------- blueprint --


def test_get_blueprint_bootstraps_read_only_from_vertical_and_draft(client, store):
    _, rows, writes = store
    rows[TENANT_A]["agent_config_draft"] = {
        "greeting": "Halo dari Klinik Sehat!",
        "language": "en",
        "persona": {"business_focus": "Melayani pasien dengan ramah."},
    }

    r = client.get("/api/agents/me/blueprint", headers=_auth())

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["plan_code"] == "self_hosted"
    assert body["published"] is None
    assert body["features"] == EXPECTED_FEATURES
    blueprint = body["blueprint"]
    assert blueprint["template_id"] == "klinik-kesehatan"
    assert blueprint["agent_name"] == "Klinik Sehat"
    assert blueprint["greeting"] == "Halo dari Klinik Sehat!"
    assert blueprint["business_focus"] == "Melayani pasien dengan ramah."
    assert blueprint["language"] == "en"
    assert writes == [], "GET blueprint must not persist the synthesized draft"


def test_get_blueprint_falls_back_to_customer_support_template(client, store):
    _, rows, _ = store
    rows[TENANT_A]["vertical"] = "vertikal-tidak-dikenal"
    rows[TENANT_A]["name"] = ""

    r = client.get("/api/agents/me/blueprint", headers=_auth())

    assert r.status_code == 200, r.text
    blueprint = r.json()["blueprint"]
    assert blueprint["template_id"] == "customer-support"
    assert blueprint["agent_name"] == "Customer Support Assistant"


def test_put_blueprint_validates_and_syncs_draft_fields(client, store):
    _, rows, writes = store
    _apply(client)
    blueprint = client.get("/api/agents/me/blueprint", headers=_auth()).json()["blueprint"]
    blueprint["agent_name"] = "Agen Baru"
    blueprint["greeting"] = "Halo, ada yang bisa dibantu?"
    blueprint["language"] = "en"
    blueprint["business_focus"] = "Fokus baru layanan."
    blueprint["llm_preset"] = "seimbang"

    r = client.put(
        "/api/agents/me/blueprint",
        json={"blueprint": blueprint},
        headers=_auth(),
    )

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["blueprint"] == blueprint
    assert body["warnings"] == []
    assert body["saved_at"].endswith("Z")
    draft = rows[TENANT_A]["agent_config_draft"]
    assert draft["blueprint"]["agent_name"] == "Agen Baru"
    assert draft["greeting"] == "Halo, ada yang bisa dibantu?"
    assert draft["language"] == "en"
    assert draft["persona"]["name"] == "Agen Baru"
    assert draft["persona"]["business_focus"] == "Fokus baru layanan."

    writes_before = len(writes)
    bad = client.put(
        "/api/agents/me/blueprint",
        json={"blueprint": {**blueprint, "tidak_dikenal": True}},
        headers=_auth(),
    )
    assert bad.status_code == 422
    assert "tidak_dikenal" in bad.json()["detail"]

    missing = client.put("/api/agents/me/blueprint", json={}, headers=_auth())
    assert missing.status_code == 422
    assert len(writes) == writes_before


def test_publish_blueprint_writes_metadata_and_synced_published_config(client, store):
    _, rows, _ = store
    _apply(client, "klinik-kesehatan", {"agent_name": "Agen Terbit"})

    r = client.post("/api/agents/me/blueprint/publish", headers=_auth())

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["published"] is True
    assert body["agent_id"] == f"oss-{TENANT_A[:8]}"
    assert body["status"] == "active"
    assert body["warnings"] == []
    assert body["published_at"].endswith("Z")

    draft = rows[TENANT_A]["agent_config_draft"]
    assert draft["blueprint_published"] == {
        "agent_id": f"oss-{TENANT_A[:8]}",
        "status": "active",
        "published_at": body["published_at"],
    }
    published = rows[TENANT_A]["agent_config"]
    assert published["greeting"] == draft["blueprint"]["greeting"]
    assert published["persona"]["name"] == "Agen Terbit"
    assert published["blueprint"] == draft["blueprint"]
    assert rows[TENANT_A]["config_published_at"] == body["published_at"]


def test_publish_blueprint_bootstraps_when_no_blueprint_exists(client, store):
    _, rows, _ = store

    r = client.post("/api/agents/me/blueprint/publish", headers=_auth())

    assert r.status_code == 200, r.text
    draft = rows[TENANT_A]["agent_config_draft"]
    assert draft["blueprint"]["template_id"] == "klinik-kesehatan"
    assert draft["blueprint_published"]["status"] == "active"


# ------------------------------------------------------------------- presets --


def test_llm_presets_returns_three_available_self_hosted_profiles(client, store):
    r = client.get("/api/agents/llm-presets", headers=_auth())

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["current"] == "hemat"
    assert [item["code"] for item in body["presets"]] == ["hemat", "seimbang", "mendalam"]
    assert all(item["available"] is True for item in body["presets"])
    assert all("/settings#set-model" in item["note"] for item in body["presets"])
    assert all("model provider" in item["note"] for item in body["presets"])
    assert [item["label"] for item in body["presets"]] == [
        "Fast & efficient",
        "Balanced",
        "Deep reasoning",
    ]

    blueprint = client.get("/api/agents/me/blueprint", headers=_auth()).json()["blueprint"]
    blueprint["llm_preset"] = "seimbang"
    saved = client.put(
        "/api/agents/me/blueprint",
        json={"blueprint": blueprint},
        headers=_auth(),
    )
    assert saved.status_code == 200, saved.text
    assert client.get("/api/agents/llm-presets", headers=_auth()).json()["current"] == "seimbang"


# ---------------------------------------------------------------- procedures --


def test_procedures_crud_and_compile(client, store):
    _, rows, _ = store

    listing = client.get("/api/agents/me/procedures", headers=_auth())
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert body["limit"] == 20
    assert body["synced"] is False
    assert [item["procedure_id"] for item in body["procedures"]] == ["sop_janji_temu"]

    created = client.post(
        "/api/agents/me/procedures",
        json={
            "procedure_id": "sop_cek_pesanan",
            "name": "SOP Cek Pesanan",
            "trigger": "Pelanggan menanyakan pesanan",
            "steps": ["Minta nomor pesanan", "Cek status di sistem"],
            "enabled": True,
        },
        headers=_auth(),
    )
    assert created.status_code == 200, created.text
    created_body = created.json()
    assert created_body["procedure"]["procedure_id"] == "sop_cek_pesanan"
    assert len(created_body["procedures"]) == 2
    assert [p["procedure_id"] for p in rows[TENANT_A]["agent_config_draft"]["blueprint"]["procedures"]] == [
        "sop_janji_temu",
        "sop_cek_pesanan",
    ]

    patched = client.patch(
        "/api/agents/me/procedures/sop_cek_pesanan",
        json={"enabled": False},
        headers=_auth(),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["procedure"]["enabled"] is False
    assert patched.json()["procedure"]["steps"] == [
        "Minta nomor pesanan",
        "Cek status di sistem",
    ]

    compiled = client.post("/api/agents/me/procedures/compile", json={}, headers=_auth())
    assert compiled.status_code == 200, compiled.text
    compile_body = compiled.json()
    assert compile_body["procedure_count"] == 1
    assert "## Procedures" in compile_body["compiled_prompt"]
    assert "Appointment requests" in compile_body["compiled_prompt"]
    assert "SOP Cek Pesanan" not in compile_body["compiled_prompt"]

    deleted = client.delete("/api/agents/me/procedures/sop_cek_pesanan", headers=_auth())
    assert deleted.status_code == 200, deleted.text
    assert [p["procedure_id"] for p in deleted.json()["procedures"]] == ["sop_janji_temu"]

    assert (
        client.delete("/api/agents/me/procedures/sop_cek_pesanan", headers=_auth()).status_code
        == 404
    )
    invalid = client.post(
        "/api/agents/me/procedures",
        json={"name": "Tanpa Langkah", "steps": []},
        headers=_auth(),
    )
    assert invalid.status_code == 422
    unknown = client.patch(
        "/api/agents/me/procedures/sop_janji_temu",
        json={"kolom_aneh": True},
        headers=_auth(),
    )
    assert unknown.status_code == 422


def test_compile_without_procedures_returns_empty_preview(client, store):
    _, rows, _ = store
    _apply(client, "customer-support")
    draft = rows[TENANT_A]["agent_config_draft"]
    blueprint = draft["blueprint"]
    blueprint["procedures"] = []
    rows[TENANT_A]["agent_config_draft"] = {**draft, "blueprint": blueprint}

    r = client.post("/api/agents/me/procedures/compile", json={}, headers=_auth())
    assert r.status_code == 200
    assert r.json()["procedure_count"] == 0
    assert r.json()["compiled_prompt"] == ""


# ------------------------------------------------------------------ insights --


def test_insights_return_honest_empty_local_overview(client, store):
    topics = client.get("/api/agents/me/insights/topics", params={"days": 28}, headers=_auth())
    assert topics.status_code == 200, topics.text
    assert topics.json() == {
        "source": "kosong",
        "topics": [],
        "sentiment": {"positif": 0, "netral": 0, "negatif": 0},
        "conversations": 0,
        "note": "No conversation summaries have been recorded.",
    }

    evaluations = client.get(
        "/api/agents/me/insights/evaluations", params={"days": 28}, headers=_auth()
    )
    assert evaluations.status_code == 200, evaluations.text
    body = evaluations.json()
    assert body["recent"] == []
    assert body["conversations_checked"] == 0
    assert body["note"] == "No conversation summaries have been recorded."
    assert body["criteria"]
    assert all(
        row["pass"] == 0 and row["fail"] == 0 and row["average_score"] is None
        for row in body["criteria"]
    )
    assert "elevenlabs" not in topics.text.lower()
    assert "elevenlabs" not in evaluations.text.lower()


# ------------------------------------------------------------ automated tests --


def test_test_scenarios_crud_suggested_and_limits(client, store):
    listing = client.get("/api/agents/tests", headers=_auth())
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert body["scenarios"] == []
    assert body["limits"] == {
        "used": 0,
        "limit": None,
        "remaining": None,
        "cycle_key": "self_hosted",
    }
    assert body["suggested"]
    assert all(item["template_id"] == "klinik-kesehatan" for item in body["suggested"])
    assert "quota" not in body

    created = client.post(
        "/api/agents/tests",
        json={
            "test_id": "cek_jam_buka",
            "name": "Cek jam buka",
            "description": "Pelanggan bertanya jam buka.",
            "utterances": ["Jam buka sampai jam berapa?"],
            "expected_behavior": "Agen menyebut jam buka.",
        },
        headers=_auth(),
    )
    assert created.status_code == 200, created.text
    assert created.json()["scenario"]["test_id"] == "cek_jam_buka"
    assert [item["test_id"] for item in created.json()["scenarios"]] == ["cek_jam_buka"]

    duplicate = client.post(
        "/api/agents/tests",
        json={"test_id": "cek_jam_buka", "name": "Duplikat", "utterances": ["Halo"]},
        headers=_auth(),
    )
    assert duplicate.status_code == 409

    patched = client.patch(
        "/api/agents/tests/cek_jam_buka",
        json={"name": "Cek jam operasional", "utterances": ["Buka jam berapa?", "Minggu buka?"]},
        headers=_auth(),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["scenario"]["name"] == "Cek jam operasional"
    assert patched.json()["scenario"]["utterances"] == ["Buka jam berapa?", "Minggu buka?"]

    invalid = client.patch(
        "/api/agents/tests/cek_jam_buka",
        json={"kolom_aneh": True},
        headers=_auth(),
    )
    assert invalid.status_code == 422

    deleted = client.delete("/api/agents/tests/cek_jam_buka", headers=_auth())
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["scenarios"] == []
    assert client.delete("/api/agents/tests/cek_jam_buka", headers=_auth()).status_code == 404


@pytest.mark.parametrize("language, expected_locale", [(None, "en"), ("auto", "en"), ("id", "id")])
def test_test_run_executes_against_draft_flow_and_persists_results(
    client, store, monkeypatch, language, expected_locale
):
    from src.flow import schema as flow_schema
    from src.routes.agent import studio

    _, rows, _ = store
    flow = flow_schema.build_flow("receptionist", "restaurant")
    rows[TENANT_A]["vertical"] = "restaurant"
    rows[TENANT_A]["agent_config_draft"] = {
        "greeting": "Halo, Restoran Sari.",
        "flow": flow,
    }
    if language is not None:
        rows[TENANT_A]["agent_config_draft"]["language"] = language
    real_replay = studio._replay_utterances
    locales = []

    def record_locale(flow, utterances, locale):
        locales.append(locale)
        return real_replay(flow, utterances, locale)

    monkeypatch.setattr(studio, "_replay_utterances", record_locale)
    created = client.post(
        "/api/agents/tests",
        json={
            "test_id": "reservasi_meja",
            "name": "Reservasi meja",
            "utterances": ["Saya mau reservasi meja untuk empat orang besok malam."],
            "expected_behavior": "Kebutuhan reservasi dikenali.",
        },
        headers=_auth(),
    )
    assert created.status_code == 200, created.text

    r = client.post(
        "/api/agents/tests/run",
        json={"test_ids": ["reservasi_meja"], "simulate": True},
        headers=_auth(),
    )

    assert r.status_code == 200, r.text
    assert locales == [expected_locale]
    body = r.json()
    assert body["units_charged"] == 0
    assert body["warnings"] == []
    assert len(body["results"]) == 1
    row = body["results"][0]
    assert set(row) == {"test_id", "name", "status", "summary", "details"}
    assert row["test_id"] == "reservasi_meja"
    assert row["status"] in ("lulus", "perlu_perbaikan", "gagal")
    assert row["status"] == "lulus"
    assert "Reservasi meja" in row["summary"]
    assert row["details"]
    assert any("Saya mau reservasi meja" in detail for detail in row["details"])

    stored = rows[TENANT_A]["agent_config_draft"]["test_results"]
    assert stored == [row]

    results = client.get("/api/agents/tests/results", params={"days": 30}, headers=_auth())
    assert results.status_code == 200, results.text
    assert results.json()["results"] == [row]
    assert results.json()["limits"]["used"] == 1


def test_test_run_without_active_needs_reports_needs_attention(client, store):
    created = client.post(
        "/api/agents/tests",
        json={
            "test_id": "tanpa_alur",
            "name": "Tanpa alur",
            "utterances": ["Halo, saya mau tanya sesuatu."],
        },
        headers=_auth(),
    )
    assert created.status_code == 200, created.text

    r = client.post(
        "/api/agents/tests/run",
        json={"test_ids": ["tanpa_alur"], "simulate": True},
        headers=_auth(),
    )

    assert r.status_code == 200, r.text
    row = r.json()["results"][0]
    assert row["status"] == "perlu_perbaikan"
    assert row["details"]


# --------------------------------------------------------------- isolation --


def test_tenants_are_isolated_and_row_missing_returns_503(client, store, monkeypatch):
    import src.unified_server_studio_routes as sr

    state, _, _ = store
    _apply(client, "klinik-kesehatan", {"agent_name": "Agen A"})
    assert client.get("/api/agents/me/blueprint", headers=_auth()).json()["blueprint"]["agent_name"] == "Agen A"

    state["tenant"] = TENANT_B
    other = client.get("/api/agents/me/blueprint", headers=_auth()).json()["blueprint"]
    assert other["agent_name"] == "Kafe B"
    assert other["template_id"] == "restoran-cafe"

    monkeypatch.setattr(sr, "_tenant_row", lambda tenant_id: None)
    assert client.get("/api/agents/me/blueprint", headers=_auth()).status_code == 503


def test_tenant_resolution_errors_map_to_403_and_503(client, monkeypatch):
    from src.routes.agent import shared
    from src.tenant_scope import TenantResolutionError

    def no_tenant(request):
        raise TenantResolutionError("no_tenant")

    monkeypatch.setattr(shared, "resolve_tenant_strict", no_tenant)
    assert client.get("/api/agents/templates", headers=_auth()).status_code == 403

    def infra(request):
        raise TenantResolutionError("infra")

    monkeypatch.setattr(shared, "resolve_tenant_strict", infra)
    assert client.get("/api/agents/me/blueprint", headers=_auth()).status_code == 503


# ------------------------------------------------------------------ wiring --


def test_studio_routes_mounted_without_colliding_with_tools():
    import src.unified_server as us

    paths = us.app.openapi()["paths"]
    expected = {
        ("get", "/api/agents/templates"),
        ("get", "/api/agents/templates/{template_id}"),
        ("post", "/api/agents/templates/{template_id}/apply"),
        ("get", "/api/agents/me/blueprint"),
        ("put", "/api/agents/me/blueprint"),
        ("post", "/api/agents/me/blueprint/publish"),
        ("get", "/api/agents/llm-presets"),
        ("get", "/api/agents/me/procedures"),
        ("post", "/api/agents/me/procedures"),
        ("patch", "/api/agents/me/procedures/{procedure_id}"),
        ("delete", "/api/agents/me/procedures/{procedure_id}"),
        ("post", "/api/agents/me/procedures/compile"),
        ("get", "/api/agents/me/insights/topics"),
        ("get", "/api/agents/me/insights/evaluations"),
        ("get", "/api/agents/tests"),
        ("post", "/api/agents/tests"),
        ("patch", "/api/agents/tests/{test_id}"),
        ("delete", "/api/agents/tests/{test_id}"),
        ("post", "/api/agents/tests/run"),
        ("get", "/api/agents/tests/results"),
    }
    for method, path in expected:
        assert path in paths and method in paths[path], f"{method.upper()} {path} not served"

    assert "/api/agents/tools" not in paths
    assert set(paths["/api/agents/me/tools"]) == {"get", "post"}
    assert set(paths["/api/agents/me/tools/{tool_id}"]) == {"patch", "delete"}


def test_facade_seams_for_resolver_and_clock_are_patchable(client, monkeypatch):
    import src.unified_server_studio_routes as sr

    row = _row(TENANT_A)
    monkeypatch.setattr(sr, "resolve_tenant_strict", lambda request: TENANT_A)
    monkeypatch.setattr(sr, "_tenant_row", lambda tenant_id: row)
    monkeypatch.setattr(sr, "_patch_tenant", lambda tenant_id, cols: row.update(cols) or True)
    monkeypatch.setattr(sr, "_iso_now", lambda: "2026-01-02T03:04:05Z")

    applied = _apply(client, "klinik-kesehatan")
    assert applied.status_code == 200, applied.text

    published = client.post("/api/agents/me/blueprint/publish", headers=_auth())
    assert published.status_code == 200, published.text
    assert published.json()["published_at"] == "2026-01-02T03:04:05Z"
    assert row["agent_config_draft"]["blueprint_published"]["published_at"] == "2026-01-02T03:04:05Z"

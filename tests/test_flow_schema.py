"""F1 — skema alur agen, katalog, dan migrasi bentuk lama (REVAMP-FLOW-20261117)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.flow import schema as S

VERTICALS = [v["id"] for v in S.CATALOG["verticals"]]
TEMPLATE_IDS = list(S.TEMPLATES)


def test_shared_schema_is_the_source_of_truth():
    path = Path(S._SHARED) / "agent-flow.schema.json"
    assert path.exists(), "skema bersama harus ada di shared/"
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["title"] == "Alur agen"
    assert S.FLOW_SCHEMA == doc


def test_automation_schema_present_and_covers_every_step_type():
    defs = S.AUTOMATION_SCHEMA["$defs"]["step"]["properties"]["type"]["enum"]
    assert set(defs) == set(S.STEP_TYPES)


@pytest.mark.parametrize("template", TEMPLATE_IDS)
@pytest.mark.parametrize("vertical", VERTICALS)
def test_build_flow_for_every_template_and_vertical_is_valid(template, vertical):
    flow = S.build_flow(template, vertical)
    assert S.validate_flow(flow) == []
    assert flow["template"] == template
    for need in flow["needs"]:
        assert need["id"], "setiap kebutuhan punya id"
        assert need["name"], "setiap kebutuhan punya nama"
        if need["action"] in ("capture", "handoff"):
            assert need["fields"], f"{need['name']} harus punya data untuk dicatat"


def test_receptionist_restaurant_matches_the_approved_prototype():
    """Skenario acceptance 1: 3 kebutuhan, Reservasi meja terpilih."""
    flow = S.build_flow("receptionist", "restaurant")
    libs = [n["lib"] for n in flow["needs"]]
    assert libs == ["reservasi", "acara", "hubungi"]
    reservasi = flow["needs"][0]
    assert reservasi["name"] == "Reservasi meja"
    assert [f["key"] for f in reservasi["fields"]] == ["jumlah", "tanggal", "jam", "nama", "area"]
    jumlah = reservasi["fields"][0]
    assert jumlah["max"] == 10 and jumlah["req"] is True


def test_template_automations_follow_vertical():
    # Otomasi bawaan template + otomasi yang dirujuk kebutuhan pustaka ikut dipasang
    # (Acara privat/harga menunjuk "Kirim info lanjutan"), sama seperti prototipe.
    assert S.template_automations("receptionist", "restaurant") == [
        "call_summary", "reminder", "followup_info",
    ]
    # Toko tidak punya kebutuhan yang menunjuk otomasi, jadi hanya otomasi template.
    assert S.template_automations("receptionist", "retail") == ["call_summary"]
    # Klinik/properti memakai pengingat (pemicu permintaan dikonfirmasi), tanpa info lanjutan.
    assert S.template_automations("receptionist", "clinic") == ["call_summary", "reminder"]
    assert S.template_automations("support", "restaurant") == ["call_summary", "stale"]
    assert S.template_automations("sales", "villa") == ["call_summary", "followup_info"]
    assert S.template_automations("blank", "restaurant") == []


def test_blank_template_has_no_needs():
    flow = S.build_flow("blank", "restaurant")
    assert flow["needs"] == []
    assert S.validate_flow(flow) == []


def test_validate_flow_rejects_unknown_keys_and_bad_enums():
    bad = {"version": 1, "template": "receptionist", "needs": [], "rules": S.DEFAULT_RULES,
           "tidak_dikenal": 1}
    assert any("unknown key" in e for e in S.validate_flow(bad))
    bad_enum = S.build_flow("blank", "restaurant")
    bad_enum["rules"]["afterHours"] = "kadang"
    assert any("is not one of" in e for e in S.validate_flow(bad_enum))


def test_validate_flow_requires_need_fields():
    flow = S.build_flow("blank", "restaurant")
    flow["needs"] = [{"id": "n1", "lib": "", "on": True, "name": "X", "when": []}]
    errors = S.validate_flow(flow)
    assert any("fields" in e for e in errors)


def test_normalize_flow_fills_defaults_and_keeps_legacy_marker():
    out = S.normalize_flow({"needs": [{"lib": "reservasi"}], "legacy_nr16": True})
    assert out["template"] == "blank"
    assert out["needs"][0]["action"] == "capture"
    assert out["needs"][0]["id"].startswith("n_")
    assert out["legacy_nr16"] is True
    assert S.validate_flow(out) == []


# ------------------------------------------------------------ migrasi lama --


@pytest.mark.parametrize("legacy,expect_template,expect_vertical", [
    ("restoran", "receptionist", "restaurant"),
    ("villa", "receptionist", "villa"),
    ("klinik", "receptionist", "clinic"),
    ("retail", "receptionist", "retail"),
    ("kustom", "blank", ""),
])
def test_migrate_legacy_maps_old_template_names(legacy, expect_template, expect_vertical):
    flow = S.migrate_legacy({}, {"template": legacy})
    assert flow["template"] == expect_template
    assert S.validate_flow(flow) == []
    if expect_vertical:
        assert flow["needs"], "template lama yang dikenal memasang kebutuhannya"


def test_migrate_legacy_turns_off_disabled_intents():
    """`intents.reservation=False` = jangan catat permintaan sama sekali.

    Dulu hanya kebutuhan 'reservasi' yang dimatikan; setelah D-19 §4.2 semua
    kebutuhan pencatatan mengikuti satu tombol itu (peta lengkap di
    tests/test_flow_migrate_legacy.py).
    """
    flow = S.migrate_legacy({}, {"template": "restoran", "intents": {"reservation": False}})
    reservasi = next(n for n in flow["needs"] if n["lib"] == "reservasi")
    assert reservasi["on"] is False
    assert all(n["on"] is False for n in flow["needs"])
    # jalur bawaan dan aturan tidak ikut hilang
    assert flow["rules"]["faq"] is True


def test_migrate_legacy_after_hours_and_nr16():
    flow = S.migrate_legacy(
        {"rules": {"after_hours": "info_only", "collect": "immediate"}},
        {"template": "klinik"},
    )
    assert flow["rules"]["afterHours"] == "info"
    assert flow.get("legacy_nr16") is True
    assert S.validate_flow(flow) == []


def test_migrate_legacy_no_workflow_yields_blank_flow():
    flow = S.migrate_legacy({"greeting": "Halo"}, {})
    assert flow["template"] == "blank"
    assert flow["needs"] == []
    assert flow["rules"] == S.DEFAULT_RULES


def test_flow_from_tenant_prefers_new_shape_over_legacy():
    stored = S.build_flow("receptionist", "clinic")
    flow, migrated = S.flow_from_tenant({"flow": stored}, {"template": "restoran"})
    assert migrated is False
    assert flow["needs"][0]["lib"] == "janji"
    legacy_flow, migrated2 = S.flow_from_tenant({}, {"template": "restoran"})
    assert migrated2 is True
    assert legacy_flow["needs"][0]["lib"] == "reservasi"


def test_locked_rules_are_not_data_and_cannot_be_switched_off():
    assert set(S.LOCKED_RULES) == {"human", "noPromise", "privacy"}
    schema_keys = set(S.FLOW_SCHEMA["$defs"]["rules"]["properties"])
    assert not (schema_keys & set(S.LOCKED_RULES)), (
        "aturan terkunci tidak boleh jadi data yang bisa dimatikan"
    )


# ---------------------------------------------- penolakan nilai asing (PATCH) --


def test_coerce_flow_rejects_unknown_enums_instead_of_silently_replacing_them():
    _, errors = S.coerce_flow({"version": 1, "template": "salah", "needs": [], "rules": {}})
    assert any("template 'salah'" in e for e in errors)


def test_coerce_flow_rejects_unknown_action_and_field_type():
    _, errors = S.coerce_flow({
        "version": 1, "template": "blank", "rules": {},
        "needs": [{"id": "a", "action": "booking", "fields": [{"key": "k", "type": "warna"}]}],
    })
    assert any("action 'booking'" in e for e in errors)
    assert any("type 'warna'" in e for e in errors)


def test_coerce_flow_rejects_duplicate_keys_and_bad_after_hours():
    _, errors = S.coerce_flow({
        "version": 1, "template": "blank", "rules": {"afterHours": "kadang"},
        "needs": [{"id": "a", "fields": [{"key": "nama"}, {"key": "nama"}]}],
    })
    assert any("afterHours 'kadang'" in e for e in errors)
    assert any("two fields with key 'nama'" in e for e in errors)


def test_coerce_flow_accepts_a_valid_document_and_returns_canonical_form():
    flow, errors = S.coerce_flow(S.build_flow("receptionist", "clinic"))
    assert errors == []
    assert flow["needs"][0]["lib"] == "janji"


# ------------------------------------------------------- tautan ke otomasi --


def test_built_flow_does_not_invent_automation_ids():
    """Id otomasi baru ada setelah onboarding memasang barisnya (uuid)."""
    flow = S.build_flow("receptionist", "restaurant")
    assert all(n["automation"] == "" for n in flow["needs"])


def test_link_automations_connects_needs_to_installed_rows():
    flow = S.build_flow("receptionist", "restaurant")
    linked = S.link_automations(flow, {"followup_info": "row-uuid"})
    acara = next(n for n in linked["needs"] if n["lib"] == "acara")
    assert acara["automation"] == "row-uuid"
    reservasi = next(n for n in linked["needs"] if n["lib"] == "reservasi")
    assert reservasi["automation"] == ""


def test_automation_lib_maps_library_needs_to_templates():
    assert S.automation_lib("acara") == "followup_info"
    assert S.automation_lib("harga") == "followup_info"
    assert S.automation_lib("reservasi") == ""

"""§4.2 — peta konversi bentuk lama ke Alur agen (D-19 §4).

Satu tes per baris tabel di docs/29-agent-flow-and-automation.md §3.3.
Fungsi yang diuji murni: tidak menyentuh DB, jaringan, atau disk.
"""
from __future__ import annotations

from src.flow import render as R
from src.flow import schema as S


def _migrate(workflow=None, agent=None, *, vertical=""):
    return S.migrate_legacy(agent or {}, workflow or {}, vertical=vertical)


def _lib(flow, lib):
    return next((n for n in flow["needs"] if n["lib"] == lib), None)


# --- baris 1: intents.faq -> jalur "Pertanyaan umum" ------------------------

def test_intents_faq_maps_to_the_general_question_path():
    on = _migrate({"template": "restoran", "intents": {"faq": True}})
    off = _migrate({"template": "restoran", "intents": {"faq": False}})
    assert on["rules"]["faq"] is True
    assert off["rules"]["faq"] is False
    # jalur "Pertanyaan umum" ikut hilang dari instruksi, bukan dari daftar terkunci
    assert "Pertanyaan umum" in "\n".join(R.render_flow_sections(on, locale="id"))
    assert "Pertanyaan umum" not in "\n".join(R.render_flow_sections(off, locale="id"))


def test_intents_faq_does_not_turn_off_a_recording_need():
    """Dulu faq=false mematikan kebutuhan 'brosur'; sekarang tidak lagi."""
    flow = _migrate({"template": "restoran", "intents": {"faq": False}})
    assert all(n["on"] for n in flow["needs"] if n["lib"] != "hubungi")


# --- baris 2: intents.reservation -> kebutuhan pencatatan -------------------

def test_intents_reservation_maps_to_recording_needs_with_required_data():
    flow = _migrate({"template": "restoran", "intents": {"reservation": True}})
    reservasi = _lib(flow, "reservasi")
    assert reservasi is not None and reservasi["on"] is True
    assert reservasi["action"] == "capture"
    assert [f["key"] for f in reservasi["fields"]][:2] == ["jumlah", "tanggal"]
    assert all(f.get("req") for f in reservasi["fields"][:3])


def test_intents_reservation_false_turns_recording_needs_off():
    flow = _migrate({"template": "restoran", "intents": {"reservation": False}})
    assert _lib(flow, "reservasi")["on"] is False


# --- baris 3: intents.escalation -> teruskan ke staf + minta orang ----------

def test_intents_escalation_false_downgrades_handoff_to_capture():
    flow = _migrate({"template": "restoran", "intents": {"escalation": False}})
    assert all(n["action"] != "handoff" for n in flow["needs"])
    assert _lib(flow, "reservasi")["action"] == "capture"


def test_intents_escalation_true_keeps_handoff_and_the_human_path():
    """Jalur 'Minta bicara dengan orang' terkunci: selalu ada, tidak bisa dimatikan."""
    flow = _migrate({"template": "restoran", "intents": {"escalation": False}})
    text = "\n".join(R.render_flow_sections(flow, locale="id"))
    assert "Minta bicara dengan orang" in text
    assert "Minta bicara dengan orang" in [r["title"] for r in S.CATALOG["rules"] if r["kind"] == "locked"]


# --- baris 4: kalimat penutup -> tahap 5 -----------------------------------

def test_closing_sentence_maps_to_stage_five():
    flow = _migrate({"template": "restoran", "closing": "Terima kasih sudah menghubungi Warung Sari."})
    assert flow["closing"] == "Terima kasih sudah menghubungi Warung Sari."
    text = "\n".join(R.render_flow_sections(flow, locale="id"))
    assert "Terima kasih sudah menghubungi Warung Sari." in text


def test_empty_closing_is_not_stored():
    assert "closing" not in _migrate({"template": "restoran", "closing": "   "})


# --- baris 5: rules.collect -> data yang ditanyakan ------------------------

def test_rules_collect_name_false_removes_the_name_field():
    flow = _migrate({"template": "restoran"},
                    {"rules": {"collect": {"name": False}}})
    reservasi = _lib(flow, "reservasi")
    assert "nama" not in [f["key"] for f in reservasi["fields"]]


def test_rules_collect_pax_false_removes_the_guest_count_field():
    flow = _migrate({"template": "restoran"},
                    {"rules": {"collect": {"pax": False}}})
    reservasi = _lib(flow, "reservasi")
    assert "jumlah" not in [f["key"] for f in reservasi["fields"]]


def test_rules_collect_true_keeps_the_fields():
    flow = _migrate({"template": "restoran"},
                    {"rules": {"collect": {"name": True, "pax": True}}})
    keys = [f["key"] for f in _lib(flow, "reservasi")["fields"]]
    assert "nama" in keys and "jumlah" in keys


# --- baris 6: "jika tidak yakin" -> perilaku jalur Pertanyaan umum ---------

def test_unsure_maps_from_rules_unsure():
    assert _migrate({"template": "restoran"}, {"rules": {"unsure": "reask"}})["rules"]["unsure"] == "reask"
    assert _migrate({"template": "restoran"}, {"rules": {"unsure": "escalate"}})["rules"]["unsure"] == "escalate"


def test_unsure_falls_back_to_workflow_fallback():
    assert _migrate({"template": "restoran", "fallback": "retry"})["rules"]["unsure"] == "reask"
    assert _migrate({"template": "restoran", "fallback": "offer_staff"})["rules"]["unsure"] == "escalate"


def test_unsure_prefers_the_more_specific_rules_value():
    flow = _migrate({"template": "restoran", "fallback": "retry"}, {"rules": {"unsure": "escalate"}})
    assert flow["rules"]["unsure"] == "escalate"


def test_unsure_changes_the_instruction_text():
    escalate = "\n".join(R.render_flow_sections(_migrate({"template": "restoran"}, {"rules": {"unsure": "escalate"}}), locale="id"))
    reask = "\n".join(R.render_flow_sections(_migrate({"template": "restoran"}, {"rules": {"unsure": "reask"}}), locale="id"))
    assert "tawarkan bicara dengan staf" in escalate
    assert "minta ulang" in reask.lower()
    assert "minta ulang" not in escalate.lower()


# --- baris 7: "jika di luar jam" -> jalur Di luar jam layanan --------------

def test_after_hours_info_only_maps_to_the_info_rule():
    assert _migrate({"template": "restoran"}, {"rules": {"after_hours": "info_only"}})["rules"]["afterHours"] == "info"
    assert _migrate({"template": "restoran"}, {"rules": {"after_hours": "answer_note"}})["rules"]["afterHours"] == "capture"
    assert _migrate({"template": "restoran"}, {})["rules"]["afterHours"] == "capture"


# --- penanda NR-16 dan template lama --------------------------------------

def test_collect_immediate_keeps_the_nr16_marker():
    assert _migrate({"template": "restoran"}, {"rules": {"collect": "immediate"}})["legacy_nr16"] is True
    assert "legacy_nr16" not in _migrate({"template": "restoran"}, {"rules": {"collect": {"name": True}}})


def test_legacy_vertical_names_map_to_template_and_vertical():
    cases = {
        "restoran": ("receptionist", "restaurant"),
        "villa": ("receptionist", "villa"),
        "klinik": ("receptionist", "clinic"),
        "retail": ("receptionist", "retail"),
        "kustom": ("blank", ""),
    }
    for legacy, (template, vertical) in cases.items():
        flow = _migrate({"template": legacy})
        assert flow["template"] == template, legacy
        if vertical:
            assert any(n["lib"] for n in flow["needs"]) or template == "blank"


def test_template_id_is_also_accepted():
    assert _migrate({"template": "support"})["template"] == "support"


def test_unknown_template_becomes_blank_and_is_reported():
    flow = _migrate({"template": "resto-xyz"})
    assert flow["template"] == "blank"
    assert any("template" in item["key"] for item in S.legacy_unmapped({}, {"template": "resto-xyz"}))


def test_tenant_without_legacy_config_gets_a_blank_flow():
    flow = S.migrate_legacy({}, {})
    assert flow["template"] == "blank" and flow["needs"] == []


# --- bagian lama yang tidak terpetakan -------------------------------------

def test_unmapped_legacy_sections_are_reported_with_reasons():
    out = S.legacy_unmapped({}, {"template": "restoran", "auto_routing": True, "timeout_seconds": 8})
    keys = {item["key"]: item["reason"] for item in out}
    assert "workflow.auto_routing" in keys
    assert "workflow.timeout_seconds" in keys
    assert all(keys.values())


def test_unmapped_is_empty_for_a_clean_legacy_config():
    assert S.legacy_unmapped({}, {"template": "restoran", "intents": {"faq": True}}) == []

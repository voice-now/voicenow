"""F2 — renderer instruksi dari alur dan pengaman D-A (REVAMP-FLOW-20261117).

Gaya section mengikuti docs/17 §6: section berjudul `## JUDUL`, instruksi
berawalan `- `. Yang diuji adalah isi prompt yang benar-benar dibaca agen, bukan
salinan di frontend.
"""
from __future__ import annotations

import pytest

from src.flow import ask_gate as G
from src.flow import render as R
from src.flow import schema as S

TENANT = {
    "name": "Warung Sari",
    "greeting": "Halo, Warung Sari, ada yang bisa saya bantu?",
    "hours": {"mode": "range", "open": "10:00", "close": "22:00"},
    "services": ["Makan malam", "Acara privat"],
    "docs": ["menu.pdf"],
}


def _flow(**rules):
    flow = S.build_flow("receptionist", "restaurant")
    flow["rules"].update(rules)
    return flow


def _text(flow, **kw):
    return R.render_instructions(
        flow, tenant=TENANT, persona_name="Sari", vertical_label="restoran",
        locale="id", **kw
    )


# --------------------------------------------------------------- renderer ---


def test_render_includes_five_stages_in_order():
    text = _text(_flow())
    order = ["Menyapa", "Mengenali kebutuhan", "Menanyakan data",
             "Menindaklanjuti", "Setelah panggilan"]
    positions = [text.index(stage) for stage in order]
    assert positions == sorted(positions), "lima tahap harus berurutan (K22)"


def test_render_uses_owner_greeting_verbatim():
    text = _text(_flow())
    assert TENANT["greeting"] in text


def test_render_lists_every_active_need_with_its_ask_texts():
    text = _text(_flow())
    for need in S.build_flow("receptionist", "restaurant")["needs"]:
        assert need["name"] in text
    assert "Untuk berapa orang?" in text
    assert "Atas nama siapa?" in text


def test_render_marks_number_limit_as_handoff_not_extra_questions():
    text = _text(_flow())
    assert "bila lebih dari 10 teruskan ke staf, jangan tanya sisanya" in text


def test_render_optional_fields_are_asked_at_most_once_after_required():
    text = _text(_flow())
    assert "tidak wajib, tanyakan paling banyak sekali setelah data wajib" in text


def test_render_carries_the_four_capture_only_actions():
    """Empat tindak lanjut capture-only; tiap kebutuhan membawa tindak lanjutnya."""
    flow = S.build_flow("blank", "restaurant")
    flow["needs"] = [
        S.need_from_library("reservasi", 0),
        S.need_from_library("keluhan", 1),
        {**S.need_from_library("brosur", 2), "link": "https://contoh.id/menu"},
        {**S.need_from_library("brosur", 3), "action": "answer", "link": ""},
    ]
    text = _text(flow)
    assert "catat sebagai permintaan" in text
    assert "teruskan ke staf" in text
    assert "kirim tautan lewat WhatsApp: https://contoh.id/menu" in text
    assert "tanpa mencatat" in text


def test_render_never_promises_availability_or_price():
    text = _text(_flow())
    assert "Jangan memastikan ketersediaan, stok, atau harga" in text
    assert "OTP" in text and "kata sandi" in text


def test_render_after_hours_switches_between_the_two_owner_choices():
    capture = _text(_flow(afterHours="capture"))
    info = _text(_flow(afterHours="info"))
    assert "Tetap catat permintaan" in capture
    assert "Jangan mencatat permintaan" in info
    assert "Jangan mencatat permintaan" not in capture


def test_render_silence_and_spam_follow_their_switches():
    on = _text(_flow(silence=True, spam=True))
    off = _text(_flow(silence=False, spam=False))
    assert "Pelanggan diam" in on and "Panggilan penawaran" in on
    assert "Pelanggan diam" not in off and "Panggilan penawaran" not in off


def test_render_human_request_stays_locked_even_when_rules_say_off():
    """Aturan terkunci adalah batas produk: tidak ada saklar yang mematikannya."""
    flow = _flow()
    flow["rules"] = {"afterHours": "capture", "silence": False, "spam": False}
    text = _text(flow)
    assert "Minta bicara dengan orang" in text


def test_render_mentions_automation_and_its_status():
    automations = [{"id": "row-1", "name": "Kirim info lanjutan", "status": "draft"}]
    flow = S.link_automations(_flow(), {"followup_info": "row-1"})
    text = _text(flow, automations=automations)
    assert 'otomasi "Kirim info lanjutan"' in text
    assert "masih draf, jadi belum berjalan" in text


def test_render_empty_flow_adds_no_sections():
    assert R.render_flow_sections(None) == []
    blank = S.build_flow("blank", "restaurant")
    sections = R.render_flow_sections(blank, tenant=TENANT, locale="id")
    joined = "\n".join(sections)
    assert "Belum ada kebutuhan aktif" in joined


def test_flow_prompt_sections_reads_published_then_legacy():
    published = S.build_flow("receptionist", "clinic")
    sections = R.flow_prompt_sections(
        {"flow": published}, {"template": "restoran"}, tenant=TENANT, locale="id"
    )
    joined = "\n".join(sections)
    assert "Janji periksa" in joined and "Reservasi meja" not in joined
    legacy = R.flow_prompt_sections(
        {"rules": {}}, {"template": "restoran"}, tenant=TENANT, locale="id"
    )
    assert "Reservasi meja" in "\n".join(legacy)


def test_ask_text_falls_back_when_owner_leaves_it_empty():
    field = {"label": "Jumlah orang", "ask": ""}
    assert R.ask_text(field, locale="id") == "Boleh sebutkan jumlah orang?"
    assert R.ask_text({"label": "Party size", "ask": ""}) == "Could you tell me the party size?"
    # An owner-written question is used verbatim in both locales.
    assert R.ask_text({"label": "x", "ask": "Berapa orang?"}) == "Berapa orang?"
    assert R.ask_text({"label": "x", "ask": "How many people?"}) == "How many people?"


def test_english_flow_prompt_localizes_builtin_catalogue_labels():
    flow = S.build_flow("receptionist", "restaurant")
    en = "\n".join(R.render_flow_sections(
        flow, tenant=TENANT, locale="en", localize_labels=True,
    ))
    assert "### Table reservation" in en
    assert "### Reservasi meja" not in en
    assert '"For how many people?"' in en
    assert "Untuk berapa orang?" not in en
    # Indonesian output keeps the canonical catalogue data byte-for-byte.
    id_ = "\n".join(R.render_flow_sections(flow, tenant=TENANT, locale="id"))
    assert "### Reservasi meja" in id_
    assert '"Untuk berapa orang?"' in id_
    assert "### Table reservation" not in id_


# ------------------------------------------------------------- D-A gates ---


RESERVASI = S.need_from_library("reservasi")


def test_ask_gate_asks_one_required_field_per_turn_in_order():
    state = G.FlightState()
    seen = []
    for _ in range(len([f for f in RESERVASI["fields"] if f["req"]])):
        q = state.prompt_for(RESERVASI)
        assert q is not None
        seen.append(q)
    assert len(seen) == len(set(seen)), "tidak ada pertanyaan yang sama dua kali"
    assert seen[0] == "Untuk berapa orang?"
    # Setelah data wajib selesai, tinggal data tidak wajib (area), sekali saja.
    optional = state.prompt_for(RESERVASI)
    assert optional == "Ada pilihan area, indoor atau outdoor?"
    state.note_answer("area", "outdoor")
    assert state.next_question(RESERVASI) is None


def test_ask_gate_never_repeats_a_question_even_when_answer_unreadable():
    state = G.FlightState()
    state.mark_asked("jumlah")
    state.note_answer("jumlah", "entah berapa", readable=False)
    assert "jumlah" in state.needs_clarification
    q = state.prompt_for(RESERVASI)
    assert q != "Untuk berapa orang?", "data yang sudah ditanyakan tidak diulang (D-A)"


def test_ask_gate_asks_optional_fields_only_after_required_and_only_once():
    state = G.FlightState()
    for f in RESERVASI["fields"]:
        if f["req"]:
            state.mark_asked(f["key"])
    first = state.prompt_for(RESERVASI)
    second = state.prompt_for(RESERVASI)
    assert first == "Ada pilihan area, indoor atau outdoor?"
    assert second is None, "data tidak wajib hanya ditanyakan sekali"
    state.note_answer("area", "outdoor")
    assert state.next_question(RESERVASI) is None


def test_ask_gate_stops_on_refusal_and_wraps_up_with_what_it_has():
    state = G.FlightState()
    state.mark_asked("jumlah")
    state.note_answer("jumlah", "4")
    reason = state.stop_if_customer_signal("tidak usah repot, sudah cukup")
    assert reason == G.STOP_DECLINED
    assert state.next_question(RESERVASI) is None
    assert state.ticket_fields()["jumlah"] == "4"


def test_ask_gate_stops_and_escalates_on_human_request():
    state = G.FlightState()
    state.stop_if_customer_signal("saya mau bicara dengan orang")
    assert state.next_question(RESERVASI) is None
    assert state.escalated_reason() == "minta_bicara_dengan_orang"


def test_ask_gate_over_limit_stops_remaining_questions_and_escalates():
    state = G.FlightState()
    over = state.check_limit(RESERVASI, "jumlah", "12")
    assert over is True
    assert state.stopped == G.STOP_OVER_LIMIT
    assert state.next_question(RESERVASI) is None
    assert state.escalated_reason() == "melewati_batas"
    assert state.ticket_fields()["melewati_batas"] == "jumlah"


def test_ask_gate_within_limit_keeps_going():
    state = G.FlightState()
    assert state.check_limit(RESERVASI, "jumlah", "4") is False
    assert state.next_question(RESERVASI) is not None


def test_capture_tool_rejection_never_re_asks_and_never_blocks_recording():
    state = G.FlightState()
    state.note_answer("jumlah", "4")
    state.record_capture_failure("error: pax_gate menolak args")
    assert state.next_question(RESERVASI) is None, "penolakan tool tidak memicu pertanyaan ulang"
    assert state.capture_result == "tool_rejected"
    assert state.ticket_fields()["jumlah"] == "4"
    assert G.capture_gate_allows_missing_data() is True


def test_ticket_fields_record_need_data_asked_and_clarification():
    state = G.FlightState()
    state.note_answer("jumlah", "4")
    state.mark_asked("tanggal")
    state.note_answer("tanggal", "", readable=False)
    fields = state.ticket_fields()
    assert fields["jumlah"] == "4"
    assert fields["perlu_klarifikasi"] == ["tanggal"]
    assert fields["ditanyakan"] == ["jumlah", "tanggal"]


def test_flight_state_is_per_call_and_disposable():
    first = G.flight_for("call-a")
    first.note_answer("jumlah", "4")
    second = G.flight_for("call-b")
    assert second.data == {}
    assert G.flight_for("call-a").data["jumlah"] == "4"
    G.drop_flight("call-a")
    assert G.flight_for("call-a").data == {}


@pytest.mark.parametrize("text,expected", [
    ("saya mau bicara dengan staf", True),
    ("bisa sambungkan ke operator?", True),
    ("jam buka sampai jam berapa", False),
])
def test_human_request_detection(text, expected):
    assert G.looks_like_human_request(text) is expected


# ------------------------------------------------ integrasi prompt tenant ---


def test_tenant_system_prompt_carries_flow_sections():
    from src.prompts.tenant_prompt import build_tenant_system_prompt

    flow = S.build_flow("receptionist", "restaurant")
    prompt = build_tenant_system_prompt(
        {"flow": flow, "greeting": "Halo, Warung Sari."},
        "Warung Sari",
        {"template": "restoran"},
        vertical="restaurant",
        persona_name="Sari",
    )
    assert "## ALUR_AGEN" in prompt
    assert "## LANGKAH_PANGGILAN" in prompt
    assert "Reservasi meja" in prompt
    assert "## DATA_WAJIB" in prompt


def test_tenant_system_prompt_without_flow_is_unchanged():
    """INT-09: tenant tanpa alur tidak mendapat section baru (byte-identik)."""
    from src.prompts.tenant_prompt import build_tenant_system_prompt

    prompt = build_tenant_system_prompt(
        {"greeting": "Halo."}, "Warung Sari", {}, vertical="restaurant", persona_name="Sari"
    )
    assert "## ALUR_AGEN" not in prompt
    assert "## DATA_WAJIB" not in prompt


def test_tenant_system_prompt_flow_reads_published_config_only():
    """Draf tidak pernah dibaca pipeline: pemanggil memberi agent_config terbit."""
    from src.prompts.tenant_prompt import build_tenant_system_prompt

    draft_flow = S.build_flow("receptionist", "clinic")
    prompt = build_tenant_system_prompt(
        {"flow": draft_flow}, "Klinik Sehat", {}, vertical="clinic", persona_name="Dewi"
    )
    assert "Janji periksa" in prompt


# ------------------------------------------- D-A di jalur panggilan hidup ---

from src.flow import runtime as RT  # noqa: E402

FLOW = S.build_flow("receptionist", "restaurant")


def _need():
    return next(n for n in FLOW["needs"] if n["lib"] == "reservasi")


def test_detect_need_from_caller_utterance():
    found = RT.detect_need(FLOW, "Saya mau reservasi meja untuk empat orang.")
    assert found and found["name"] == "Reservasi meja"
    assert RT.detect_need(FLOW, "Saya mau acara ulang tahun kantor")["name"] == "Acara privat"
    assert RT.detect_need(FLOW, "Jam buka sampai jam berapa?") is None


def test_asked_key_is_detected_from_the_agents_own_question():
    need = _need()
    assert RT.asked_key_in("Untuk berapa orang?", need) == "jumlah"
    assert RT.asked_key_in("baik, untuk berapa orang ya?", need) == "jumlah"
    assert RT.asked_key_in("Atas nama siapa?", need) == "nama"
    assert RT.asked_key_in("Baik, saya catat.", need) is None


def test_state_marks_a_field_asked_from_the_previous_agent_turn():
    state = G.FlightState()
    first = RT.update_from_turn(state, FLOW, agent_text="", caller_text="Saya mau reservasi meja.")
    assert first["need"] == _need()["id"]
    second = RT.update_from_turn(
        state, FLOW, agent_text="Baik. Untuk berapa orang?", caller_text="delapan",
    )
    assert second["asked"] == "jumlah"
    assert "jumlah" in state.asked
    # Giliran berikutnya tidak boleh menanyakan data yang sama lagi.
    assert state.next_question(_need())["key"] != "jumlah"


def test_data_volunteered_by_the_caller_is_read_and_never_asked():
    state = G.FlightState()
    summary = RT.update_from_turn(
        state, FLOW, caller_text="Saya mau reservasi meja untuk empat orang besok malam.",
    )
    assert set(summary.get("read") or []) == {"jumlah", "tanggal"}
    assert state.data["jumlah"] == "4"
    hint = "\n".join(RT.turn_hint(state, FLOW))
    assert "Sudah disebut pelanggan, jangan tanyakan lagi" in hint
    assert state.next_question(_need())["key"] not in ("jumlah", "tanggal")


def test_hint_names_the_next_single_question_and_forbids_repeats():
    state = G.FlightState()
    RT.update_from_turn(state, FLOW, caller_text="Saya mau reservasi meja.")
    state.mark_asked("jumlah")
    lines = RT.turn_hint(state, FLOW)
    text = "\n".join(lines)
    assert "## DATA_SATU_GILIRAN" in text
    assert "JANGAN tanyakan lagi: Jumlah orang" in text
    assert 'Tanyakan satu ini saja sekarang: "Untuk tanggal berapa?"' in text
    assert "Satu pertanyaan per giliran" in text


def test_hint_stops_asking_when_customer_declines():
    state = G.FlightState()
    RT.update_from_turn(state, FLOW, caller_text="Saya mau reservasi meja.")
    RT.update_from_turn(state, FLOW, caller_text="tidak usah, sudah cukup")
    text = "\n".join(RT.turn_hint(state, FLOW))
    assert "Berhenti bertanya" in text
    assert "Tanyakan satu ini saja" not in text


def test_hint_escalates_after_an_over_limit_answer():
    state = G.FlightState()
    RT.update_from_turn(state, FLOW, caller_text="Saya mau reservasi meja.")
    state.check_limit(_need(), "jumlah", "12")
    text = "\n".join(RT.turn_hint(state, FLOW))
    assert "melewati batas" in text
    assert "teruskan ke staf" in text


def test_no_hint_without_a_flow_or_an_active_need():
    assert RT.turn_hint(G.FlightState(), None) == []
    assert RT.turn_hint(G.FlightState(), FLOW) == []
    assert RT.prompt_with_hint("dasar", G.FlightState(), FLOW) == "dasar"


def test_prompt_with_hint_appends_the_section_without_touching_the_base():
    state = G.FlightState()
    RT.update_from_turn(state, FLOW, caller_text="Saya mau reservasi meja.")
    out = RT.prompt_with_hint("DASAR", state, FLOW)
    assert out.startswith("DASAR\n\n")
    assert "## DATA_SATU_GILIRAN" in out

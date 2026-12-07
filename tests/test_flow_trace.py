"""F8 — jejak keputusan Uji agen dari kode runtime, dan pembacaan data.

Yang diuji di sini adalah kode yang juga dipakai panggilan hidup
(`src/flow/runtime.py` + `ask_gate`), bukan tiruan di peramban.
"""
from __future__ import annotations

import pytest

from src.flow import ask_gate as G
from src.flow import runtime as RT
from src.flow import schema as S
from src.flow import trace as T

FLOW = S.build_flow("receptionist", "restaurant")
NEED = FLOW["needs"][0]


# ------------------------------------------------------ pembacaan data ------

@pytest.mark.parametrize("text,expected", [
    ("Saya mau reservasi meja untuk empat orang besok malam.",
     {"jumlah": "4", "tanggal": "besok"}),
    ("reservasi 4 orang jam 7 malam", {"jumlah": "4", "jam": "19:00"}),
    ("dua belas orang", {"jumlah": "12"}),
    ("jam tujuh malam", {"jam": "19:00"}),
    ("jam 19.30", {"jam": "19:30"}),
    ("hari ini", {"tanggal": "hari ini"}),
    ("lusa ya", {"tanggal": "lusa"}),
    ("outdoor saja", {"area": "Outdoor"}),
])
def test_values_are_read_without_a_language_model(text, expected):
    assert RT.extract_values(NEED, text) == expected


def test_a_time_is_never_read_as_a_guest_count():
    """Bug yang tertangkap Uji: "jam tujuh malam" jadi 7 orang."""
    values = RT.extract_values(NEED, "jam tujuh malam")
    assert "jumlah" not in values
    assert values["jam"] == "19:00"


def test_free_text_is_never_guessed():
    """Nama dan nomor telepon dibiarkan untuk model — menebak di sini = data palsu."""
    assert RT.extract_values(NEED, "Rina") == {}
    assert RT.extract_values(NEED, "081234567890") == {}


# ------------------------------------------------------------- replay ------

def _replay(*utterances):
    return T.replay(FLOW, list(utterances))


def test_replay_detects_the_need_and_names_it():
    out = _replay("Saya mau reservasi meja.")
    assert out.need_name == "Reservasi meja"
    assert out.turns[0].need_name == "Reservasi meja"


def test_data_the_customer_volunteered_is_not_asked_again():
    """Inti D-A: yang sudah disebut tidak boleh ditanyakan."""
    out = _replay("Saya mau reservasi meja untuk empat orang besok malam.")
    hint = "\n".join(out.turns[0].hint)
    assert "Sudah disebut pelanggan, jangan tanyakan lagi" in hint
    assert "Jumlah orang" in hint and "Tanggal" in hint
    assert "Tanyakan satu ini saja sekarang" in hint
    # Pertanyaan berikutnya bukan data yang sudah disebut.
    assert out.turns[0].next_question not in ("Untuk berapa orang?", "Untuk tanggal berapa?")


def test_replay_never_repeats_a_question():
    out = _replay("Saya mau reservasi meja.", "empat orang", "Rina")
    asked_pairs = [(t.asked_key, t.next_question) for t in out.turns]
    asked_keys = [k for k, _ in asked_pairs if k]
    assert len(asked_keys) == len(set(asked_keys)), "satu data tidak ditanyakan dua kali"


def test_over_limit_stops_the_questions_and_explains_why():
    out = _replay("Mau reservasi 12 orang")
    assert out.stopped == "over_limit"
    assert out.escalates is True
    assert out.escalates_label == "salah satu data melewati batas yang diizinkan"
    assert any("melewati batas" in line for line in out.turns[0].read)
    hint = "\n".join(out.turns[0].hint)
    assert "Berhenti bertanya" in hint
    assert "Tanyakan satu ini saja" not in hint


def test_refusing_stops_the_questions():
    out = _replay("Saya mau reservasi meja.", "tidak usah, sudah cukup")
    assert out.stopped == "declined"
    assert "Berhenti bertanya" in "\n".join(out.turns[-1].hint)


def test_human_request_escalates():
    out = _replay("Saya mau reservasi meja.", "saya mau bicara dengan orang")
    assert out.stopped == "human_request"
    assert out.escalates_label == "pelanggan minta bicara dengan orang"


def test_replay_is_deterministic():
    first = _replay("Saya mau reservasi meja untuk empat orang.", "Rina")
    second = _replay("Saya mau reservasi meja untuk empat orang.", "Rina")
    assert first.as_dict() == second.as_dict()


def test_replay_of_an_unrelated_conversation_traces_nothing():
    out = _replay("Jam buka sampai jam berapa?")
    assert out.need_name == ""
    assert out.turns[0].as_dict() == {"caller": "Jam buka sampai jam berapa?"}


def test_replay_ignores_empty_utterances():
    out = _replay("Saya mau reservasi meja.", "", "   ")
    assert len(out.turns) == 1


def test_prompt_for_turn_is_the_section_that_would_be_injected():
    prompt = T.prompt_for_turn(FLOW, ["Saya mau reservasi meja."])
    assert prompt.startswith("## DATA_SATU_GILIRAN")
    assert "Tanyakan satu ini saja sekarang" in prompt


def test_evidence_level_is_stated_not_implied():
    note = T.check_supported()
    assert note["uses_live_decision_code"] is True
    assert note["uses_language_model"] is False
    assert "Bukan panggilan suara" in note["note"]


def test_flight_state_is_not_leaked_between_replays():
    G.drop_flight("unknown")
    _replay("Saya mau reservasi meja.", "empat orang")
    assert G.peek_flight("unknown") is None  # replay memakai keadaan sendiri

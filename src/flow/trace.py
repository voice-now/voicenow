"""Jejak keputusan Uji agen dari kode runtime, bukan dari simulasi peramban (F8).

Yang dihasilkan di sini berasal dari modul yang SAMA dengan panggilan hidup:

- `src.flow.runtime` — pengenalan kebutuhan, penandaan data yang sudah ditanyakan,
  sinyal berhenti, dan section `## DATA_SATU_GILIRAN` yang benar-benar disuntikkan
  ke prompt giliran berikutnya;
- `src.flow.ask_gate` — keadaan per panggilan (satu pertanyaan per giliran, tidak
  pernah mengulang, batas angka);
- `src.flow.render` — kalimat tanya yang akan diinstruksikan.

Bukan panggilan suara: tidak ada STT, TTS, atau model bahasa. `replay()` memutar
ulang ucapan pelanggan secara deterministik supaya pemilik melihat keputusan yang
sama tanpa menunggu model. Batas ini ditulis di layar dan di laporan, bukan
disamarkan sebagai bukti panggilan.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.flow import ask_gate as gate
from src.flow import runtime as rt
from src.flow.render import ask_text


@dataclass
class TurnTrace:
    caller: str = ""
    need_id: str = ""
    need_name: str = ""
    detected_from: str = ""
    read: list[str] = field(default_factory=list)
    asked_key: str = ""
    asked_label: str = ""
    question: str = ""
    stopped: str = ""
    stopped_reason: str = ""
    over_limit: str = ""
    hint: list[str] = field(default_factory=list)
    next_question: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v not in ("", [], None)}


@dataclass
class ReplayResult:
    turns: list[TurnTrace] = field(default_factory=list)
    need_name: str = ""
    asked: list[str] = field(default_factory=list)
    known: dict[str, str] = field(default_factory=dict)
    stopped: str = ""
    next_question: str = ""
    escalates: bool = False
    escalates_reason: str = ""
    escalates_label: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "turns": [t.as_dict() for t in self.turns],
            "need_name": self.need_name,
            "asked": self.asked,
            "known": self.known,
            "stopped": self.stopped,
            "next_question": self.next_question,
            "escalates": self.escalates,
            "escalates_reason": self.escalates_reason,
            "escalates_label": self.escalates_label,
        }


_ESCALATE_LABEL = {
    "melewati_batas": "salah satu data melewati batas yang diizinkan",
    "minta_bicara_dengan_orang": "pelanggan minta bicara dengan orang",
    "menolak_menjawab": "pelanggan menolak menjawab",
    "pelanggan_marah": "pelanggan marah atau kecewa",
    "di_luar_jam": "permintaan di luar jam buka",
    "gagal_mencatat": "permintaan gagal dicatat",
}

_STOP_REASON = {
    gate.STOP_DECLINED: "pelanggan menolak menjawab atau ingin cepat selesai",
    gate.STOP_HUMAN: "pelanggan minta bicara dengan orang",
    gate.STOP_OVER_LIMIT: "salah satu data melewati batas yang diizinkan",
    gate.STOP_WRAP_UP: "percakapan akan ditutup",
    gate.STOP_ALREADY_CAPTURED: "permintaan sudah dicatat",
}


def _field_by_key(need: dict[str, Any] | None, key: str) -> dict[str, Any] | None:
    if not isinstance(need, dict) or not key:
        return None
    for field_def in need.get("fields") or []:
        if isinstance(field_def, dict) and str(field_def.get("key") or "") == key:
            return field_def
    return None


def replay(flow: dict[str, Any], utterances: list[str],
           locale: str = "en") -> ReplayResult:
    """Putar ulang percakapan dari daftar ucapan pelanggan.

    Deterministik dan murni: keadaan dibangun dari nol setiap kali, jadi hasilnya
    sama berapa kali pun dipanggil dan tidak menyimpan apa pun di server.
    """
    result = ReplayResult()
    flow = flow if isinstance(flow, dict) else {}
    state = gate.FlightState()
    pending = ""

    for raw in utterances:
        text = str(raw or "").strip()
        if not text:
            continue
        trace = TurnTrace(caller=text)

        # 1. Ucapan pelanggan memperbarui keadaan (kebutuhan, sinyal berhenti,
        #    dan penandaan data yang tadi disuruh tanyakan).
        before_need = state.need_id
        summary = rt.update_from_turn(state, flow, caller_text=text, pending_ask=pending)
        pending = ""
        need = rt.current_need(flow, state)
        if state.need_id != before_need and need is not None:
            trace.need_id = state.need_id
            trace.need_name = str(need.get("name") or "")
            trace.detected_from = str(summary.get("detected") or "")
        if summary.get("asked"):
            field_def = _field_by_key(need, str(summary["asked"]))
            trace.asked_key = str(summary["asked"])
            if field_def is not None:
                trace.asked_label = str(field_def.get("label") or "")
                trace.question = ask_text(field_def, locale)
        for key in summary.get("read") or []:
            field_def = _field_by_key(need, str(key))
            if field_def is None:
                continue
            label = str(field_def.get("label") or key)
            trace.read.append(f"{label} = {state.data.get(str(key), '')}")

        # 2. Batas angka: satu-satunya nilai yang dibaca runtime dari ucapan.
        if need is not None:
            for field_def in need.get("fields") or []:
                if not isinstance(field_def, dict):
                    continue
                if field_def.get("max") is None:
                    continue
                number = gate.number_value(text)
                if number is None:
                    continue
                if state.check_limit(need, str(field_def.get("key") or ""), number):
                    trace.over_limit = str(field_def.get("label") or "")
                    trace.read.append(
                        f"{trace.over_limit} {number:g} melewati batas {field_def['max']}"
                    )

        # 3. Keadaan sesudah giliran ini menentukan petunjuk untuk giliran berikutnya.
        trace.stopped = state.stopped
        trace.stopped_reason = _STOP_REASON.get(state.stopped, "")
        trace.hint = rt.turn_hint(state, flow, locale)
        pending = rt.next_ask_key(state, flow) if state.can_ask() else ""
        next_field = _field_by_key(need, pending)
        if next_field is not None:
            trace.next_question = ask_text(next_field, locale)
        result.turns.append(trace)

    need = rt.current_need(flow, state)
    result.need_name = str((need or {}).get("name") or "")
    result.asked = list(state.asked)
    result.known = {k: str(v) for k, v in state.data.items()}
    result.stopped = state.stopped
    result.escalates = bool(state.escalated_reason())
    result.escalates_reason = state.escalated_reason()
    result.escalates_label = _ESCALATE_LABEL.get(result.escalates_reason, "")
    next_field = _field_by_key(need, pending)
    result.next_question = ask_text(next_field, locale) if next_field is not None else ""
    return result


def prompt_for_turn(flow: dict[str, Any], utterances: list[str],
                    locale: str = "en") -> str:
    """Section D-A yang akan disuntikkan ke prompt giliran berikutnya."""
    outcome = replay(flow, utterances, locale)
    lines = outcome.turns[-1].hint if outcome.turns else []
    return "\n".join(lines)


def greeting_for(flow: dict[str, Any], tenant: dict[str, Any] | None = None,
                 persona_name: str = "agen") -> str:
    """Sapaan yang dipakai Uji dan Atur agen (satu sumber)."""
    from src.flow.render import greeting_of

    tenant = tenant if isinstance(tenant, dict) else {}
    return greeting_of(tenant, persona_name)


def check_supported() -> dict[str, Any]:
    """Keterangan tingkat bukti untuk layar Uji — ditulis apa adanya."""
    return {
        "engine": "runtime",
        "uses_live_decision_code": True,
        "uses_language_model": False,
        "note": (
            "Jejak ini berasal dari kode keputusan yang sama dengan panggilan hidup "
            "(pengenalan kebutuhan, penandaan data yang sudah ditanyakan, aturan berhenti, "
            "dan petunjuk prompt). Bukan panggilan suara: tidak ada STT, TTS, atau model "
            "bahasa di sini."
        ),
    }

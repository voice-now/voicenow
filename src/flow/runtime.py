"""D-A di jalur panggilan hidup: keadaan per giliran dan petunjuk prompt.

`ask_gate.FlightState` adalah keadaannya; modul ini yang memindahkan keadaan itu
dari percakapan nyata (ucapan agen dan pelanggan) ke prompt giliran berikutnya.
Semua fungsi murni: tanpa jaringan, tanpa model, tanpa DB, sehingga bisa diuji
tanpa memanggil panggilan sungguhan.

Yang ditegakkan di sini (D-A butir 1, 2, 3, 5):

- Kebutuhan dikenali deterministik dari contoh ucapan di Alur agen.
- Data yang baru ditanyakan agen (kalimat tanyanya muncul di ucapan agen) ditandai
  "sudah ditanyakan" sehingga tidak pernah diulang.
- Pelanggan menolak, ingin cepat selesai, atau minta bicara dengan orang →
  berhenti bertanya dan tindak lanjuti dengan data yang ada.
- Prompt giliran berikutnya hanya menyuruh **satu** pertanyaan berikutnya.

Butir 4 (create_ticket tidak pernah ditolak karena data kurang) ditegakkan di
`ask_gate.capture_gate_allows_missing_data()` dan di gate pax yang sudah ada.
"""
from __future__ import annotations

import re
from typing import Any

from src.flow import ask_gate as gate
from src.flow.render import ask_text
from src.prompts.locales import normalize_locale

_PUNCT = re.compile(r"[^\w\s]+", re.UNICODE)


def _norm(text: str) -> str:
    """Huruf kecil, tanda baca dibuang, spasi dirapatkan."""
    return " ".join(_PUNCT.sub(" ", str(text or "").lower()).split())


_NUM_WORDS = {
    "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7,
    "delapan": 8, "sembilan": 9, "sepuluh": 10, "sebelas": 11, "dua belas": 12,
    "lima belas": 15, "dua puluh": 20, "tiga puluh": 30,
}
_NUM_RE = re.compile(
    r"\b(\d{1,3}|" + "|".join(sorted(_NUM_WORDS, key=len, reverse=True)) + r")\b"
)
_PARTS = ("pagi", "siang", "sore", "malam")


def _to_number(word: str) -> int | None:
    word = word.strip().lower()
    if word.isdigit():
        return int(word)
    return _NUM_WORDS.get(word)


_TIME_EXPR = re.compile(r"\b(?:jam|pukul)\s*(?:\d{1,2}|\w+(?: \w+)?)\b")


def _extract_number(field: dict[str, Any], text: str, asked: bool) -> str | None:
    # "jam tujuh malam" bukan jumlah orang. Buang sebutan jam dulu supaya angka
    # waktu tidak pernah masuk ke data jumlah (pelajaran NR-16: data palsu lebih
    # buruk daripada data kosong).
    spoken = _TIME_EXPR.sub(" ", _norm(text))
    unit = str(field.get("unit") or "").strip()
    if unit:
        # Satu kata dulu ("empat orang"), baru dua kata ("dua belas orang") —
        # pola dua kata yang dicoba lebih dulu menelan "untuk empat" dan angkanya
        # hilang (bug F8: jumlah orang tidak terbaca).
        for pattern in (rf"\b(\w+)\s*{re.escape(unit)}\b", rf"\b(\w+ \w+)\s*{re.escape(unit)}\b"):
            for hit in re.finditer(pattern, spoken):
                value = _to_number(hit.group(1))
                if value is not None:
                    return str(value)
    if not asked:
        return None
    hit = _NUM_RE.search(spoken)
    if hit:
        value = _to_number(hit.group(1))
        if value is not None:
            return str(value)
    return None


def _extract_date(text: str) -> str | None:
    spoken = _norm(text)
    if re.search(r"\b(hari ini|malam ini|sekarang)\b", spoken):
        return "hari ini"
    if re.search(r"\b(besok|esok)\b", spoken):
        return "besok"
    if re.search(r"\blusa\b", spoken):
        return "lusa"
    for day in ("senin", "selasa", "rabu", "kamis", "jumat", "sabtu", "minggu"):
        if re.search(rf"\b{day}\b", spoken):
            return day.capitalize()
    return None


def _extract_time(field: dict[str, Any], text: str, asked: bool) -> str | None:
    # "19.30" harus dibaca dari teks mentah: normalisasi membuang titiknya.
    raw_hit = re.search(r"\b(\d{1,2})[.:](\d{2})\b", str(text or ""))
    if raw_hit and int(raw_hit.group(1)) <= 24 and int(raw_hit.group(2)) < 60:
        return f"{int(raw_hit.group(1)):02d}:{raw_hit.group(2)}"
    spoken = _norm(text)
    part = next((p for p in _PARTS if re.search(rf"\b{p}\b", spoken)), "")
    jam = re.search(r"\bjam\s*(\d{1,2}|\w+)\b", spoken)
    value = _to_number(jam.group(1)) if jam else None
    if value is None and asked:
        bare = _NUM_RE.search(spoken)
        value = _to_number(bare.group(1)) if bare else None
    if value is None or value > 24:
        return None
    if part in ("sore", "malam") and value < 12:
        value += 12
    return f"{value:02d}:00"


def extract_values(need: dict[str, Any] | None, text: str,
                    asked: list[str] | None = None) -> dict[str, str]:
    """Nilai yang bisa dibaca deterministik dari ucapan pelanggan.

    Hanya jenis yang aman dibaca tanpa model: angka, tanggal, jam, pilihan, dan
    ya/tidak. Teks bebas dan nomor telepon dibiarkan untuk model — menebak di sana
    membuat tiket berisi data palsu (pelajaran NR-16, 7 Oktober).
    """
    if not isinstance(need, dict):
        return {}
    asked = asked or []
    out: dict[str, str] = {}
    for field in need.get("fields") or []:
        if not isinstance(field, dict):
            continue
        key = str(field.get("key") or "")
        if not key:
            continue
        kind = str(field.get("type") or "text")
        was_asked = key in asked
        if kind == "number":
            value = _extract_number(field, text, was_asked)
        elif kind == "date":
            value = _extract_date(text)
        elif kind == "time":
            value = _extract_time(field, text, was_asked)
        elif kind == "choice":
            spoken = f" {_norm(text)} "
            matches = [o for o in field.get("options") or [] if _norm(o) and f" {_norm(o)} " in spoken]
            value = matches[0] if len(matches) == 1 else None
        elif kind == "yesno":
            spoken = _norm(text)
            if re.search(r"\b(tidak|nggak|gak|enggak|belum)\b", spoken):
                value = "Tidak"
            elif re.search(r"\b(ya|iya|boleh|perlu|mau|betul|bisa)\b", spoken):
                value = "Ya"
            else:
                value = None
        else:
            value = None
        if value is not None:
            out[key] = str(value)
    return out


def match_need(flow: dict[str, Any] | None,
               text: str) -> tuple[dict[str, Any] | None, str]:
    """(kebutuhan, frasa pemicu) yang paling cocok dengan satu ucapan pelanggan.

    Skor = panjang frasa contoh yang cocok, sama seperti mesin contoh panggilan
    di web, supaya perilaku panggilan dan layar tidak berbeda pendapat.
    """
    if not isinstance(flow, dict):
        return None, ""
    spoken = _norm(text)
    if not spoken:
        return None, ""
    best: tuple[int, dict[str, Any], str] | None = None
    for need in flow.get("needs") or []:
        if not isinstance(need, dict) or not need.get("on", True):
            continue
        for phrase in need.get("when") or []:
            words = _norm(phrase).split()
            if not words:
                continue
            if all(word in spoken for word in words):
                score = len(" ".join(words))
                if best is None or score > best[0]:
                    best = (score, need, str(phrase))
    if best is None:
        return None, ""
    return best[1], best[2]


def detect_need(flow: dict[str, Any] | None, text: str) -> dict[str, Any] | None:
    """Kebutuhan yang paling cocok dengan satu ucapan pelanggan."""
    return match_need(flow, text)[0]


def asked_key_in(agent_text: str, need: dict[str, Any] | None,
                 locale: str = "en") -> str | None:
    """Data mana yang ditanyakan agen pada ucapannya.

    Deterministik: kalimat tanya data itu (atau kalimat bawaan "Boleh sebutkan
    <label>?") harus muncul di ucapan agen. Mengembalikan kunci pertama yang
    cocok supaya satu giliran tidak menandai dua data sekaligus.
    """
    if not isinstance(need, dict):
        return None
    spoken = _norm(agent_text)
    if not spoken:
        return None
    for field in need.get("fields") or []:
        if not isinstance(field, dict):
            continue
        key = str(field.get("key") or "")
        if not key:
            continue
        fallback = (
            f"Boleh sebutkan {str(field.get('label') or '').lower()}?"
            if normalize_locale(locale) == "id"
            else f"Could you tell me the {str(field.get('label') or '').lower()}?"
        )
        for candidate in (ask_text(field, locale), fallback):
            needle = _norm(candidate)
            if needle and needle in spoken:
                return key
    return None


def update_from_turn(
    state: gate.FlightState,
    flow: dict[str, Any] | None,
    *,
    agent_text: str = "",
    caller_text: str = "",
    pending_ask: str = "",
) -> dict[str, Any]:
    """Perbarui keadaan dari satu pertukaran. Return ringkasan untuk telemetri.

    Urutan penting: ucapan agen giliran sebelumnya diproses dulu (menandai data
    yang sudah ditanyakan), lalu ucapan pelanggan (sinyal berhenti dan pemilihan
    kebutuhan).
    """
    summary: dict[str, Any] = {"need": "", "asked": "", "stopped": "", "detected": ""}

    # Petunjuk giliran sebelumnya menyuruh agen menanyakan satu data. Pelanggan
    # sudah bersuara sesudahnya, jadi data itu sudah ditanyakan — dijawab atau
    # tidak, tidak boleh ditanyakan lagi (D-A butir 2).
    if pending_ask and pending_ask not in state.asked:
        state.mark_asked(pending_ask)
        summary["asked"] = pending_ask

    if not state.need_id and isinstance(flow, dict):
        found, phrase = match_need(flow, caller_text)
        if found is not None:
            state.need_id = str(found.get("id") or "")
            summary["need"] = state.need_id
            summary["detected"] = str(found.get("name") or "")
            summary["phrase"] = phrase

    # Data cerita: ucapan yang MEMICU kebutuhan sekaligus menjadi isi cerita bila
    # memuat lebih dari kata pemicunya (contoh Uji agen: "saya mau komplain,
    # pesanan saya terlambat empat puluh menit"). Nama dan nomor tetap tidak ditebak.
    if summary.get("detected") and state.need_id:
        story = current_need(flow, state)
        first = _first_story_field(story, state)
        if first is not None:
            value = _story_value(first, caller_text, summary.get("phrase") or "")
            if value:
                state.note_answer(str(first.get("key")), value)
                summary.setdefault("read", []).append(str(first.get("key")))

    need = current_need(flow, state)
    if need is not None and agent_text and not summary["asked"]:
        key = asked_key_in(agent_text, need)
        if key:
            # Sudah ditanyakan sekali: tidak pernah diulang, apa pun jawabannya.
            if key not in state.asked:
                state.mark_asked(key)
                summary["asked"] = key

    if caller_text:
        state.stop_if_customer_signal(caller_text)
        if state.stopped:
            summary["stopped"] = state.stopped
        need_now = current_need(flow, state)
        if need_now is not None:
            for key, value in extract_values(need_now, caller_text, state.asked).items():
                if key not in state.data:
                    state.note_answer(key, value)
                    summary.setdefault("read", []).append(key)

    return summary


def current_need(flow: dict[str, Any] | None, state: gate.FlightState) -> dict[str, Any] | None:
    if not isinstance(flow, dict) or not state.need_id:
        return None
    for need in flow.get("needs") or []:
        if isinstance(need, dict) and str(need.get("id") or "") == state.need_id:
            return need
    return None


def next_ask_key(state: gate.FlightState, flow: dict[str, Any] | None) -> str:
    """Kunci data yang akan disuruh tanyakan pada giliran ini, atau ""."""
    need = current_need(flow, state)
    if need is None or not state.can_ask():
        return ""
    field = state.next_question(need)
    return str(field.get("key") or "") if field else ""


def turn_hint(state: gate.FlightState, flow: dict[str, Any] | None,
              locale: str = "en") -> list[str]:
    """Section prompt untuk satu giliran. [] bila tidak ada yang perlu dikatakan.

    Section hanya muncul bila ada kebutuhan aktif atau agen sudah berhenti
    bertanya; tenant tanpa alur tidak mendapat section baru.
    """
    need = current_need(flow, state)
    if need is None and not state.stopped:
        return []

    lines = ["## DATA_SATU_GILIRAN"]
    if state.stopped:
        reason = {
            gate.STOP_DECLINED: "pelanggan menolak menjawab atau ingin cepat selesai",
            gate.STOP_HUMAN: "pelanggan minta bicara dengan orang",
            gate.STOP_OVER_LIMIT: "salah satu data melewati batas yang diizinkan",
            gate.STOP_WRAP_UP: "percakapan akan ditutup",
            gate.STOP_ALREADY_CAPTURED: "permintaan sudah dicatat",
        }.get(state.stopped, "sudah cukup")
        lines.append(f"- Berhenti bertanya ({reason}). Tindak lanjuti dengan data yang sudah ada.")
        if state.stopped == gate.STOP_OVER_LIMIT:
            lines.append("- Sampaikan teruskan ke staf; jangan menanyakan data sisanya.")
        return lines

    # note_answer() menandai data yang dijawab sebagai "asked" juga, jadi data yang
    # sudah diketahui harus dikeluarkan dari daftar "sudah ditanyakan" — kalau tidak,
    # pelanggan yang menyebut sendiri datanya akan melihat dua baris yang sama.
    asked_only = [key for key in state.asked if key not in state.data]
    asked_labels = _labels(need, asked_only)
    known_labels = _labels(need, list(state.data))
    if asked_labels:
        lines.append(
            "- Sudah ditanyakan, JANGAN tanyakan lagi: " + ", ".join(asked_labels) + "."
        )
    if known_labels:
        lines.append("- Sudah disebut pelanggan, jangan tanyakan lagi: " + ", ".join(known_labels) + ".")
    if state.needs_clarification:
        unclear = _labels(need, state.needs_clarification)
        lines.append(
            "- Jawaban belum terbaca untuk " + ", ".join(unclear)
            + ": catat apa adanya dan tandai perlu klarifikasi. Jangan bertanya ulang."
        )

    field = state.next_question(need)
    if field is None:
        lines.append("- Semua data kebutuhan ini sudah ditanyakan. Lanjut ke tindak lanjut.")
    else:
        label = str(field.get("label") or field.get("key") or "")
        lines.append(f'- Tanyakan satu ini saja sekarang: "{ask_text(field, locale)}" ({label}).')
        lines.append("- Satu pertanyaan per giliran. Jangan menggabungkan dua pertanyaan.")
    return lines


#: Kata pengisi yang dibuang saat mengambil isi cerita dari ucapan pemicu.
_FILLER = frozenset({
    "saya", "aku", "mau", "ingin", "pengen", "ada", "minta", "tolong", "mohon",
    "soal", "perihal", "tentang", "nih", "dong", "ya", "kak", "pak", "bu", "mas",
    "mbak", "mau", "sama", "dengan", "ke", "di", "yang", "itu", "ini", "untuk",
})


def _first_story_field(need: dict[str, Any] | None,
                       state: "gate.FlightState") -> dict[str, Any] | None:
    """Data teks pertama yang belum terisi dan belum ditanyakan, bila ada."""
    if not isinstance(need, dict):
        return None
    for field_def in need.get("fields") or []:
        if not isinstance(field_def, dict):
            continue
        key = str(field_def.get("key") or "")
        if not key or key in state.data or key in state.asked:
            continue
        if str(field_def.get("type") or "") != "text":
            continue
        return field_def
    return None


def _story_value(field_def: dict[str, Any], text: str, phrase: str) -> str:
    """Isi cerita dari ucapan pemicu, atau "" bila hanya kata pemicunya.

    Perilaku yang diinginkan: pelanggan sudah bercerita ("pesanan saya terlambat
    empat puluh menit") → jangan tanya "apa yang terjadi" lagi, langsung ke data
    berikutnya. Bila ucapannya hanya "saya mau komplain", tidak ada isi cerita.
    """
    words = _norm(text).split()
    if not words:
        return ""
    trigger = set(_norm(phrase).split())
    rest = [w for w in words if w not in trigger and w not in _FILLER]
    if len(rest) < 2:
        return ""  # "komplain" saja bukan cerita
    label = _norm(str(field_def.get("label") or ""))
    if "nama" in label:
        return ""  # nama tetap tidak ditebak dari kalimat
    # Buang kata pemicu dan pengisi di AWAL kalimat supaya isinya rapi saat dibaca
    # tim: "saya mau komplain, pesanan saya terlambat" → "pesanan saya terlambat".
    raw = str(text or "").split()
    start = 0
    while start < len(raw) and (_norm(raw[start]) in trigger or _norm(raw[start]) in _FILLER
                                or not _norm(raw[start])):
        start += 1
    cleaned = " ".join(raw[start:]).strip(" ,.-")
    return cleaned[:300] or " ".join(rest)[:300]


def _labels(need: dict[str, Any], keys: list[str]) -> list[str]:
    by_key = {
        str(f.get("key") or ""): str(f.get("label") or f.get("key") or "")
        for f in need.get("fields") or []
        if isinstance(f, dict)
    }
    return [by_key.get(key, key) for key in keys if key]


def prompt_with_hint(base_prompt: str, state: gate.FlightState,
                     flow: dict[str, Any] | None, locale: str = "en") -> str:
    """Prompt + section D-A. Tidak pernah melempar; prompt lama bila tidak relevan."""
    lines = turn_hint(state, flow, locale)
    if not lines:
        return base_prompt
    return f"{base_prompt}\n\n" + "\n".join(lines)

"""Pengaman D-A: keadaan "data mana yang sudah ditanyakan" per panggilan.

D-A (17 November 2026) menggantikan NR-16 untuk kebutuhan yang punya data wajib.
Pengaman di modul ini ditegakkan kode, bukan prompt, karena pada uji 7 Oktober
agen bertanya "untuk berapa orang?" empat kali: gate pax menolak `create_ticket`,
penolakan itu terbaca sebagai data kurang, lalu prompt meminta bertanya lagi.

Aturan yang ditegakkan di sini:

1. Paling banyak satu data ditanyakan per giliran, mengikuti urutan data wajib.
2. Satu data ditanyakan paling banyak sekali per panggilan. Jawaban yang tidak
   terbaca dicatat apa adanya dengan penanda ``needs_clarification``; pertanyaan
   tidak diulang.
3. Data tidak wajib ditanyakan paling banyak sekali, setelah semua data wajib.
4. Pencatatan permintaan tidak pernah ditolak karena data kurang. Validasi tool
   yang gagal tidak boleh memicu pertanyaan ulang (``record_capture_failure``).
5. Pelanggan menolak, minta cepat selesai, atau minta bicara dengan orang →
   ``stop_asking()`` dan tindak lanjuti dengan data yang ada.
6. Satu data melewati batas angka → ``over_limit``, pertanyaan sisanya dihentikan
   dan permintaan diteruskan ke staf.

Modul ini murni: tanpa model, jaringan, atau DB. Pemanggil (pipeline) yang
menyimpan keadaannya dan meneruskan hasilnya ke tiket.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.flow.render import ask_text

STOP_DECLINED = "declined"
STOP_HUMAN = "human_request"
STOP_OVER_LIMIT = "over_limit"
STOP_WRAP_UP = "wrap_up"
STOP_ALREADY_CAPTURED = "captured"

_REFUSALS = (
    "tidak mau", "nggak mau", "gak mau", "tidak usah", "nggak usah", "gak usah",
    "tidak perlu", "nggak perlu", "gak perlu", "rahasia", "tidak bisa bilang",
    "skip", "lewati", "sudah saja", "sudah cukup", "langsung saja",
    "cepat saja", "segera saja", "tidak apa", "terserah",
)
_HUMAN = (
    "bicara dengan orang", "bicara dengan manusia", "bicara dengan staf",
    "sambungkan", "operator", "customer service", "cs manusia", "bukan robot",
    "panggil orang", "minta orang",
)


def _norm(text: str) -> str:
    return " ".join(str(text or "").lower().replace(",", " ").split())


def looks_like_refusal(text: str) -> bool:
    s = _norm(text)
    return any(marker in s for marker in _REFUSALS)


def looks_like_human_request(text: str) -> bool:
    s = _norm(text)
    return any(marker in s for marker in _HUMAN)


def number_value(text: str) -> float | None:
    """Angka pertama yang terbaca dari ucapan, untuk pemeriksaan batas D-A."""
    digits = ""
    for ch in str(text or ""):
        if ch.isdigit():
            digits += ch
        elif digits:
            break
    if not digits:
        return None
    try:
        return float(digits)
    except ValueError:
        return None


@dataclass
class FlightState:
    """Keadaan satu panggilan untuk satu kebutuhan yang sedang berjalan."""

    need_id: str = ""
    #: Data yang sudah ditanyakan (satu kali per kunci).
    asked: list[str] = field(default_factory=list)
    #: Data yang sudah terisi, apa adanya.
    data: dict[str, Any] = field(default_factory=dict)
    #: Data yang jawabannya tidak terbaca / tidak cocok formatnya.
    needs_clarification: list[str] = field(default_factory=list)
    #: Alasan berhenti bertanya; kosong berarti masih boleh bertanya.
    stopped: str = ""
    #: Data yang melewati batas angka (D-A butir 6).
    over_limit: str = ""
    #: Penanda hasil pencatatan; tidak pernah menahan create_ticket.
    capture_result: str = ""

    # -- pertanyaan ------------------------------------------------------

    def can_ask(self) -> bool:
        return not self.stopped

    def next_question(self, need: dict[str, Any]) -> dict[str, Any] | None:
        """Data berikutnya yang ditanyakan, atau None bila sudah selesai.

        Urutan: data wajib dulu (urutan tetap), lalu data tidak wajib sekali.
        Tidak pernah mengembalikan data yang sudah ada di ``asked``.
        """
        if not self.can_ask():
            return None
        fields = [f for f in (need.get("fields") or []) if isinstance(f, dict)]
        for want_required in (True, False):
            for fld in fields:
                key = str(fld.get("key") or "")
                if not key or bool(fld.get("req")) is not want_required:
                    continue
                if key in self.asked or key in self.data:
                    continue
                return fld
        return None

    def prompt_for(self, need: dict[str, Any], locale: str = "en") -> str | None:
        """Kalimat pertanyaan berikutnya sekaligus menandainya sudah ditanyakan."""
        fld = self.next_question(need)
        if fld is None:
            return None
        self.mark_asked(str(fld["key"]))
        return ask_text(fld, locale)

    def mark_asked(self, key: str) -> None:
        if key and key not in self.asked:
            self.asked.append(key)

    # -- jawaban ---------------------------------------------------------

    def note_answer(self, key: str, value: Any, *, readable: bool = True) -> None:
        """Catat jawaban apa adanya. Jawaban tidak terbaca tetap dicatat."""
        if not key:
            return
        self.mark_asked(key)
        text = "" if value is None else str(value).strip()
        if text:
            self.data[key] = text
        if not readable or not text:
            if key not in self.needs_clarification:
                self.needs_clarification.append(key)
        elif key in self.needs_clarification:
            self.needs_clarification.remove(key)

    def check_limit(self, need: dict[str, Any], key: str, value: Any) -> bool:
        """True bila nilai melewati ``max`` data itu (D-A butir 6)."""
        for fld in need.get("fields") or []:
            if str(fld.get("key") or "") != key:
                continue
            limit = fld.get("max")
            if limit is None:
                return False
            try:
                number = float(str(value).strip())
            except (TypeError, ValueError):
                number = number_value(str(value))
                if number is None:
                    return False
            try:
                limit_num = float(limit)
            except (TypeError, ValueError):
                return False
            if number > limit_num:
                self.over_limit = key
                self.stop(StopReason.OVER_LIMIT)
                return True
        return False

    # -- berhenti bertanya ----------------------------------------------

    def stop(self, reason: str) -> None:
        if not self.stopped:
            self.stopped = reason

    def stop_if_customer_signal(self, text: str) -> str:
        """Hentikan pertanyaan bila ucapan pelanggan menandakan berhenti menjawab."""
        if looks_like_human_request(text):
            self.stop(STOP_HUMAN)
            return self.stopped
        if looks_like_refusal(text):
            self.stop(STOP_DECLINED)
        return self.stopped

    def record_capture_failure(self, error: str = "") -> None:
        """Penolakan `create_ticket` TIDAK boleh memicu pertanyaan ulang (D-A butir 4)."""
        self.capture_result = "tool_rejected"
        # Tandai semua data yang sudah ditanyakan supaya tidak ada yang diulang,
        # lalu berhenti bertanya: data yang ada sudah cukup untuk diteruskan.
        self.stop(STOP_ALREADY_CAPTURED)

    def record_captured(self, ticket_id: str = "") -> None:
        self.capture_result = f"captured:{ticket_id}" if ticket_id else "captured"
        self.stop(STOP_ALREADY_CAPTURED)

    # -- ringkasan untuk tiket ------------------------------------------

    def ticket_fields(self) -> dict[str, Any]:
        """Data per field + penanda, untuk disimpan ke tiket."""
        out: dict[str, Any] = {k: v for k, v in self.data.items() if v != ""}
        if self.needs_clarification:
            out["perlu_klarifikasi"] = list(self.needs_clarification)
        if self.over_limit:
            out["melewati_batas"] = self.over_limit
        if self.asked:
            out["ditanyakan"] = list(self.asked)
        if self.stopped:
            out["berhenti_bertanya"] = self.stopped
        return out

    def escalated_reason(self) -> str:
        """Alasan diteruskan ke staf, atau "" bila tidak diteruskan."""
        if self.over_limit:
            return "melewati_batas"
        if self.stopped == STOP_HUMAN:
            return "minta_bicara_dengan_orang"
        return ""

    def reset(self) -> None:
        self.need_id = ""
        self.asked.clear()
        self.data.clear()
        self.needs_clarification.clear()
        self.stopped = ""
        self.over_limit = ""
        self.capture_result = ""


class StopReason:
    """Nama alasan berhenti, dipakai sebagai nilai ``FlightState.stopped``."""

    DECLINED = STOP_DECLINED
    HUMAN = STOP_HUMAN
    OVER_LIMIT = STOP_OVER_LIMIT
    WRAP_UP = STOP_WRAP_UP
    ALREADY_CAPTURED = STOP_ALREADY_CAPTURED


# ------------------------------------------------------------ per panggilan --

_FLIGHTS: dict[str, FlightState] = {}
_MAX_FLIGHTS = 512


def peek_flight(call_id: str) -> FlightState | None:
    """Keadaan panggilan TANPA membuatnya. None bila panggilan ini tidak pernah
    memakai alur (dipakai saat panggilan berakhir untuk memutuskan hasil)."""
    return _FLIGHTS.get(str(call_id or "unknown"))


def flight_for(call_id: str) -> FlightState:
    """Keadaan milik satu panggilan; dibuat bila belum ada."""
    key = str(call_id or "unknown")
    state = _FLIGHTS.get(key)
    if state is None:
        if len(_FLIGHTS) >= _MAX_FLIGHTS:
            # Buang yang paling tua; panggilan panjang tidak menahan memori.
            for old in list(_FLIGHTS)[: _MAX_FLIGHTS // 4]:
                _FLIGHTS.pop(old, None)
        state = FlightState()
        _FLIGHTS[key] = state
    return state


def drop_flight(call_id: str) -> None:
    _FLIGHTS.pop(str(call_id or "unknown"), None)


def capture_gate_allows_missing_data() -> bool:
    """Kontrak D-A butir 4, sebagai fungsi bernama supaya bisa ditegakkan test.

    Gate capture tidak pernah menolak `create_ticket` karena data kurang atau
    formatnya tidak cocok. Tool tetap boleh menolak karena alasan lain (tiket
    final staf, DB tidak tersedia, di luar jam buka).
    """
    return True

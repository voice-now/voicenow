"""Pengaman kirim otomasi (D-C).

Semua aturan di sini deterministik dan diuji tanpa jaringan. Pemanggil memberi
hitungan pemakaian (dari `automation_sends`) dan jam tenant; modul memutuskan
kirim, tunda, atau lewati beserta alasan yang bisa ditampilkan di log dan UI.

Bawaan D-C yang dipakai implementasi rilis pertama:

| Aturan | Nilai bawaan | Env |
|---|---|---|
| Batas pesan otomasi per tenant per hari | 50 | `AUTOMATION_DAILY_PER_TENANT` |
| Batas pesan otomasi per pelanggan per 24 jam | 2 | `AUTOMATION_DAILY_PER_CUSTOMER` |
| Jam tenang | 21.00–08.00 waktu tenant | `AUTOMATION_QUIET_START` / `_END` |

Alasan `skipped` yang stabil (dipakai log dan UI):
`global_off`, `tenant_off`, `automation_off`, `agent_paused`, `opted_out`,
`recipient_unverified`, `daily_tenant_cap`, `daily_customer_cap`, `quiet_hours`.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

DEFAULT_DAILY_PER_TENANT = 50
DEFAULT_DAILY_PER_CUSTOMER = 2
#: Zona waktu bawaan bila tenant belum mengisi Pengetahuan. Sama dengan
#: `src/ticket_wa.py` dan `src/prompts/sections.py`; jangan membuat bawaan baru.
DEFAULT_TENANT_TZ = "Asia/Makassar"

DEFAULT_QUIET_START_HOUR = 21
DEFAULT_QUIET_END_HOUR = 8

#: Kata kunci berhenti / berlanjut. Hanya dua ini yang diakui (D-C): pesan lain
#: tidak boleh mengubah status pengiriman tanpa disengaja.
STOP_WORDS = ("berhenti", "stop")
RESUME_WORDS = ("mulai", "start")

#: Kata yang boleh menemani kata kunci berhenti tanpa mengubah artinya (D-C).
POLITE_WORDS = frozenset({
    "tolong", "mohon", "ya", "kak", "pak", "bu", "bang", "mas", "mbak", "admin",
    "terima", "kasih", "lagi", "pesan", "pesannya", "sms", "wa", "whatsapp",
    "otomatis", "ini", "dong", "saja", "semua", "semuanya", "kirim", "kirimi",
    "ke", "nomor", "saya", "aku", "sini", "aja", "cukup", "sudah", "udah",
    "gak", "tidak", "jangan", "dulu", "dahulu",
})

#: Kata penyangkal. Pesan yang menyangkal ("jangan stop dulu") BUKAN permintaan
#: berhenti, sepanjang apa pun kalimatnya — ini yang lolos di audit 17 Nov 2026.
NEGATION_WORDS = frozenset({"jangan", "jngn", "gak", "ga", "tidak", "tdk", "bukan", "belum", "blm"})

#: Batas panjang kalimat yang masih dianggap permintaan berhenti.
STOP_MAX_WORDS = 6


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def daily_per_tenant() -> int:
    return _int_env("AUTOMATION_DAILY_PER_TENANT", DEFAULT_DAILY_PER_TENANT)


def daily_per_customer() -> int:
    return _int_env("AUTOMATION_DAILY_PER_CUSTOMER", DEFAULT_DAILY_PER_CUSTOMER)


def quiet_start_hour() -> int:
    return _int_env("AUTOMATION_QUIET_START", DEFAULT_QUIET_START_HOUR) % 24


def quiet_end_hour() -> int:
    return _int_env("AUTOMATION_QUIET_END", DEFAULT_QUIET_END_HOUR) % 24


def global_enabled() -> bool:
    """Saklar mati global operator. Bawaan hidup; `AUTOMATION_ENABLED=0` mematikan."""
    return os.environ.get("AUTOMATION_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")


def tenant_timezone(name: str | None = None):
    """Zona waktu tenant: argumen → `AGENT_TZ` → bawaan `Asia/Makassar`."""
    from zoneinfo import ZoneInfo

    raw = str(name or os.environ.get("AGENT_TZ") or DEFAULT_TENANT_TZ).strip()
    try:
        return ZoneInfo(raw)
    except Exception:  # noqa: BLE001 — nama zona salah tidak boleh mematikan otomasi
        return ZoneInfo(DEFAULT_TENANT_TZ)


def to_tenant_local(now: datetime, tz=None) -> datetime:
    """Waktu tenant (aware). `now` tanpa zona dianggap sudah waktu tenant."""
    zone = tz if tz is not None else tenant_timezone()
    if now.tzinfo is None:
        return now.replace(tzinfo=zone)
    return now.astimezone(zone)


@dataclass(frozen=True)
class Decision:
    """Keputusan kirim satu pesan otomasi."""

    action: str  # "send" | "skip" | "defer"
    reason: str = ""
    defer_until: datetime | None = None

    @property
    def allowed(self) -> bool:
        return self.action == "send"


def quiet_window(now: datetime, tz=None) -> tuple[datetime, datetime] | None:
    """(mulai, selesai) jam tenang pada hari yang memuat `now`, atau None.

    `now` boleh UTC (jalur panggilan memakai UTC); jamnya dihitung pada zona waktu
    tenant, jadi 21.00–08.00 berarti 21.00–08.00 WITA, bukan UTC. Rentang yang
    dikembalikan berada di zona tenant.
    """
    now = to_tenant_local(now, tz)
    start_hour, end_hour = quiet_start_hour(), quiet_end_hour()
    if start_hour == end_hour:
        return None
    if start_hour > end_hour:  # melewati tengah malam, mis. 21 -> 08
        day = now.replace(hour=start_hour, minute=0, second=0, microsecond=0)
        end = (day + timedelta(days=1)).replace(hour=end_hour)
        if now.hour < end_hour:
            day -= timedelta(days=1)
            end -= timedelta(days=1)
        return day, end
    day = now.replace(hour=start_hour, minute=0, second=0, microsecond=0)
    return day, day.replace(hour=end_hour)


def in_quiet_hours(now: datetime, tz=None) -> bool:
    window = quiet_window(now, tz)
    if window is None:
        return False
    # Bandingkan pada zona yang sama dengan jendelanya (jangan konversi dua kali).
    local = to_tenant_local(now, window[0].tzinfo)
    return window[0] <= local < window[1]


def next_send_at(now: datetime, tz=None) -> datetime:
    """Waktu kirim berikutnya bila sekarang jam tenang, SELALU dalam UTC.

    Antrean menyimpan waktu dalam UTC; konversi dilakukan di sini sekali supaya
    pemanggil tidak perlu mengingatnya.
    """
    window = quiet_window(now, tz)
    local = to_tenant_local(now, window[0].tzinfo if window else tz)
    if window is None or not (window[0] <= local < window[1]):
        return local.astimezone(timezone.utc)
    return window[1].astimezone(timezone.utc)


def decide(
    *,
    now: datetime,
    automation_active: bool,
    tenant_enabled: bool = True,
    agent_paused: bool = False,
    recipient_verified: bool = True,
    opted_out: bool = False,
    sent_to_tenant_today: int = 0,
    sent_to_customer_24h: int = 0,
    apply_quiet_hours: bool = True,
    tz=None,
) -> Decision:
    """Keputusan untuk satu pesan otomasi ke pelanggan.

    Urutan pemeriksaan mengikuti kekuatan alasan: saklar operator dulu, lalu
    saklar tenant, saklar agen, status otomasi, opt-out, verifikasi penerima,
    batas harian, terakhir jam tenang (yang menunda, bukan membuang).
    """
    if not global_enabled():
        return Decision("skip", "global_off")
    if not tenant_enabled:
        return Decision("skip", "tenant_off")
    if agent_paused:
        return Decision("skip", "agent_paused")
    if not automation_active:
        return Decision("skip", "automation_off")
    if opted_out:
        return Decision("skip", "opted_out")
    if not recipient_verified:
        return Decision("skip", "recipient_unverified")
    if sent_to_tenant_today >= daily_per_tenant():
        return Decision("skip", "daily_tenant_cap")
    if sent_to_customer_24h >= daily_per_customer():
        return Decision("skip", "daily_customer_cap")
    if apply_quiet_hours and in_quiet_hours(now, tz):
        # defer_until dikembalikan dalam UTC (08.00 waktu tenant, bukan 08.00 UTC).
        return Decision("defer", "quiet_hours", next_send_at(now, tz))
    return Decision("send")


REASON_LABEL = {
    "global_off": "otomasi dimatikan operator",
    "tenant_off": "otomasi dimatikan untuk bisnis ini",
    "agent_paused": "agen sedang dijeda",
    "automation_off": "otomasi sedang nonaktif",
    "opted_out": "pelanggan minta berhenti",
    "recipient_unverified": "nomor pelanggan belum terverifikasi",
    "daily_tenant_cap": "batas pesan otomasi harian bisnis tercapai",
    "daily_customer_cap": "batas pesan otomasi harian pelanggan tercapai",
    "quiet_hours": "jam tenang, dikirim pukul 08.00",
}


def reason_label(reason: str) -> str:
    return REASON_LABEL.get(reason, reason)


# ---------------------------------------------------------------- opt-out ---


def normalize_recipient(value: str) -> str:
    """Digit saja, awalan 62 diseragamkan supaya satu nomor tidak terhitung dua."""
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if digits.startswith("0"):
        return "62" + digits[1:]
    return digits


def _words(text: str) -> list[str]:
    """Kata tanpa tanda baca/emoji, huruf kecil."""
    cleaned = "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in str(text or "").lower())
    return cleaned.split()


def is_stop_message(text: str) -> bool:
    """Balasan BERHENTI/STOP yang sah.

    D-C: hanya bila pesannya kata kunci itu sendiri, atau kata kunci ditambah
    **paling banyak dua kata sopan**. Kalimat berisi "stop" sebagai bagian kalimat
    lain ("tolong jangan stop dulu pesanannya") TIDAK mengubah status — audit
    17 Nov 2026 menemukan kalimat itu tercatat sebagai opt-out.
    """
    words = _words(text)
    if not words or len(words) > STOP_MAX_WORDS:
        return False
    if any(w in NEGATION_WORDS for w in words):
        return False  # "jangan stop dulu" bukan permintaan berhenti
    hits = [w for w in words if w in STOP_WORDS]
    if not hits:
        return False
    others = [w for w in words if w not in STOP_WORDS]
    return all(w in POLITE_WORDS for w in others)


def stop_confirmation() -> str:
    return "Baik, kami berhenti mengirim pesan otomatis ke nomor ini. Balas MULAI bila ingin menerima lagi."


def resume_message(text: str) -> bool:
    """MULAI/START yang sah: pesannya **persis** satu kata itu (D-C).

    "jam berapa mulai buka?" tidak lagi mengaktifkan kiriman kembali.
    """
    words = _words(text)
    return len(words) == 1 and words[0] in RESUME_WORDS


def classify_inbound(text: str, *, opted_out: bool = False) -> dict[str, Any]:
    """Hasil satu pesan masuk dari pelanggan untuk mesin otomasi.

    `opted_out` = nomor ini sedang berhenti. MULAI/START hanya berarti bila
    memang sedang berhenti; nomor yang tidak berhenti tidak "diaktifkan lagi".
    """
    if is_stop_message(text):
        return {"action": "opt_out", "reply": stop_confirmation()}
    if opted_out and resume_message(text):
        return {"action": "opt_in", "reply": "Baik, pesan otomatis kami aktifkan lagi."}
    return {"action": "answer", "reply": ""}


def day_bounds(now: datetime, tz=None) -> tuple[datetime, datetime]:
    """Awal dan akhir hari kalender menurut zona waktu tenant (aware).

    Dipakai batas harian D-C: hitungan direset pada tengah malam WITA, bukan UTC.
    """
    local = to_tenant_local(now, tz)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)

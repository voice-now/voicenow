"""Ticket WhatsApp — spoken date/time normalisation and message drafting.

Part of the :mod:`src.ticket_wa` split; the facade re-exports every name here.
"""
from __future__ import annotations

import os
import re

from src.prompts.locales import normalize_locale


MAX_MESSAGE_LEN = 1000


# ---------------------------------------------------------------------------
# Drafting (server-side; staf meninjau sebelum kirim)
# ---------------------------------------------------------------------------


def _slot_str(slots: dict, key: str) -> str:
    val = slots.get(key)
    if val is None:
        return ""
    return str(val).strip()


_RELATIVE_DAYS = {"hari ini": 0, "today": 0, "malam ini": 0, "nanti malam": 0, "sore ini": 0,
                  "besok": 1, "besok malam": 1, "besok sore": 1, "tomorrow": 1, "lusa": 2}
_UNIT = {"satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7,
         "delapan": 8, "sembilan": 9}
_U = "(" + "|".join(_UNIT) + ")"
_NUM_WORDS = re.compile(rf"\b(?:{_U} puluh(?: {_U})?|{_U} belas|(sepuluh)|(sebelas)|{_U})\b")


def _words_to_digits(text: str) -> str:
    """'dua puluh satu' → '21', 'sepuluh' → '10' (LF-075: spoken dates)."""
    def num(m):
        tens, ones, teen, ten, eleven, unit = m.groups()
        if tens:
            return str(_UNIT[tens] * 10 + _UNIT.get(ones or "", 0))
        if teen:
            return str(10 + _UNIT[teen])
        return "10" if ten else "11" if eleven else str(_UNIT[unit])
    return _NUM_WORDS.sub(num, text)


_TZ_LABEL = {"Asia/Jakarta": "WIB", "Asia/Makassar": "WITA", "Asia/Jayapura": "WIT"}
_HARI = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_BULAN = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
          "September", "Oktober", "November", "Desember")
_WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July",
              "August", "September", "October", "November", "December")


def date_passed(when: dict) -> bool:
    """LF-074: the resolved request date is before today in the agent's zone."""
    from datetime import datetime

    return bool(when.get("date")) and when["date"] < datetime.now(agent_tz()[0]).date().isoformat()


def agent_tz() -> tuple:
    """(ZoneInfo, label) zona agen — sama dgn yang dipakai agen saat panggilan
    (AGENT_TZ, default Asia/Makassar) agar 'besok' dibaca seperti agen membacanya."""
    from zoneinfo import ZoneInfo

    name = os.environ.get("AGENT_TZ", "").strip() or "Asia/Makassar"
    try:
        return ZoneInfo(name), _TZ_LABEL.get(name, name)
    except Exception:
        return ZoneInfo("Asia/Makassar"), "WITA"


def _anchor(created_at):
    from datetime import datetime, timezone

    try:
        d = datetime.fromisoformat(str(created_at).strip().replace("Z", "+00:00").replace(" ", "T"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)  # SQLite datetime('now') = UTC


def resolve_request_date(tanggal, created_at=None) -> dict:
    """Tanggal permintaan → {'date': ISO|None, 'said': teks asli, 'basis'}.

    basis: explicit (YYYY-MM-DD / tgl+bulan+tahun), relative (hari ini/besok/
    lusa, atau tgl+bulan tanpa tahun — dihitung dari waktu permintaan DICATAT
    di zona agen), unclear (tidak dapat dipastikan → klarifikasi), missing.
    Tengah malam–04.00 'besok' ambigu ("besok" = setelah tidur?) → unclear."""
    from datetime import date, timedelta

    from src.prompts.hours import _MONTH_PAT, _MONTHS

    raw = str(tanggal or "").strip()
    if not raw:
        return {"date": None, "said": None, "basis": "missing"}
    low = _words_to_digits(raw.casefold().strip(" .,!?"))
    try:
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", low)
        if m:
            return {"date": date(*map(int, m.groups())).isoformat(), "said": raw, "basis": "explicit"}
        anchor = _anchor(created_at)
        tz, _label = agent_tz()
        local = anchor.astimezone(tz) if anchor else None
        if low in _RELATIVE_DAYS and local is not None:
            if local.hour < 4 and _RELATIVE_DAYS[low]:
                return {"date": None, "said": raw, "basis": "unclear"}
            day = local.date() + timedelta(days=_RELATIVE_DAYS[low])
            return {"date": day.isoformat(), "said": raw, "basis": "relative"}
        m = re.search(rf"\b(\d{{1,2}})\s+{_MONTH_PAT}\b(?:\s+(\d{{4}}))?", low)
        if m:
            day_n, mon, year = int(m.group(1)), _MONTHS[m.group(2)], m.group(3)
            if year:
                return {"date": date(int(year), mon, day_n).isoformat(), "said": raw, "basis": "explicit"}
            if local is not None:
                d = date(local.year, mon, day_n)
                if d < local.date():
                    d = date(local.year + 1, mon, day_n)
                return {"date": d.isoformat(), "said": raw, "basis": "relative"}
        # LF-075: "tanggal 10" without a month = the next 10th on or after the request.
        m = re.fullmatch(r"(?:tanggal|tgl\.?)\s*(\d{1,2})", low)
        if m and local is not None:
            n, today = int(m.group(1)), local.date()
            y, mo = (today.year, today.month) if n >= today.day else \
                (today.year + today.month // 12, today.month % 12 + 1)
            return {"date": date(y, mo, n).isoformat(), "said": raw, "basis": "relative"}
    except ValueError:
        pass
    return {"date": None, "said": raw, "basis": "unclear"}


def normalize_time(jam) -> str | None:
    """'18.00' / '7:30' / 'jam 7 malam' → 'HH.MM'; None bila tak terbaca."""
    from src.prompts.hours import _requested_minutes

    raw = str(jam or "").strip()
    if not raw:
        return None
    try:
        mins = _requested_minutes(raw)
    except Exception:
        mins = None
    return None if mins is None else f"{mins // 60:02d}.{mins % 60:02d}"


def customer_name(slots: dict) -> str:
    """Nama untuk sapaan: hanya slot `nama` yang BUKAN salinan label penelepon
    (relay NR-17 mengisi nama=label layar panggilan, mis. '~Nama' = nama profil
    WhatsApp, bukan nama yang disebut pelanggan)."""
    nama = _slot_str(slots, "nama")
    if not nama or nama == _slot_str(slots, "penelepon") or nama.startswith("~"):
        return ""
    return nama


def human_date(iso: str, locale: str = "id") -> str:
    from datetime import date

    d = date.fromisoformat(iso)
    if normalize_locale(locale) == "en":
        return f"{_WEEKDAYS_EN[d.weekday()]}, {_MONTHS_EN[d.month - 1]} {d.day}, {d.year}"
    return f"{_HARI[d.weekday()]}, {d.day} {_BULAN[d.month - 1]} {d.year}"


def build_draft(
    action: str,
    slots: dict,
    body: str = "",
    business_hours: str | None = None,
    outside: bool = False,
    hours_state: str = "inside",
    created_at=None,
    locale: str = "id",
) -> dict:
    """Susun draft pesan dari data TERSTRUKTUR tiket; staf meninjau/mengedit.

    Return {"message", "clarification", "needs_body", "missing"}.
    `clarification=True` = pesan meminta info (bukan konfirmasi final) — status
    tiket TIDAK boleh naik ke confirmed. REVIEW-01 R4: `hours_state` unknown
    (authority gagal) TIDAK menjadi final (fail-closed). Teks bebas
    `kebutuhan` (bisa berisi transkrip berulang) tidak pernah disalin ke pesan.
    """
    loc = normalize_locale(locale)
    en = loc == "en"
    nama = customer_name(slots)
    sapa = f"Hello {nama}," if nama and en else f"Halo {nama}," if nama else ("Hello," if en else "Halo,")
    when = resolve_request_date(slots.get("tanggal"), created_at)
    jam = normalize_time(slots.get("jam"))
    _tz, tz_label = agent_tz()
    pax = _slot_str(slots, "pax")
    pax_part = (f" for {pax} people" if en else f" untuk {pax} orang") if pax else ""
    date_part = (
        f" on {human_date(when['date'], loc)}" if en else f" pada {human_date(when['date'], loc)}"
    ) if when["date"] else ""
    time_part = (f" at {jam} {tz_label}" if en else f" pukul {jam} {tz_label}") if jam else ""
    if action == "follow_up":
        text = (
            f"{sapa} thank you for contacting us. About your reservation request"
            f"{pax_part}{date_part}{time_part}:"
            if en else
            f"{sapa} terima kasih sudah menghubungi kami. Terkait permintaan reservasi Anda"
            f"{pax_part}{date_part}{time_part}:"
        )
        body_clean = (body or "").strip()
        if body_clean:
            return {"message": f"{text} {body_clean}"[:MAX_MESSAGE_LEN], "clarification": False,
                    "needs_body": False, "missing": []}
        return {"message": text[:MAX_MESSAGE_LEN], "clarification": True, "needs_body": True, "missing": []}

    missing = [k for k, ok in (("tanggal", when["basis"] in ("explicit", "relative")), ("jam", bool(jam))) if not ok]
    is_outside = outside or hours_state == "outside"
    # LF-074: "besok" recorded three days ago resolves to a date that is already over —
    # never a final confirmation; ask for a new date instead.
    past = date_passed(when)
    if missing or is_outside or hours_state == "unknown" or past:
        # Booking negatif: minta klarifikasi — BUKAN klaim tersedia/final.
        intro = (
            f"{sapa} thank you for contacting us. We have noted your reservation request"
            f"{pax_part}{date_part}{time_part}."
            if en else
            f"{sapa} terima kasih sudah menghubungi kami. Permintaan reservasi Anda"
            f"{pax_part}{date_part}{time_part} sudah kami catat."
        )
        if past:
            ask = (
                " That date has passed. May we know the new date you would like?"
                if en else
                " Tanggal tersebut sudah lewat. Boleh kami tahu tanggal baru yang Anda inginkan?"
            )
        elif is_outside and business_hours:
            ask = (
                f" That time is outside our business hours ({business_hours})."
                " Could you choose another time?"
                if en else
                f" Waktu tersebut di luar jam operasional kami ({business_hours}). Boleh pilih waktu lain?"
            )
        elif is_outside:
            ask = (
                " That time is outside our business hours. Could you choose another time?"
                if en else
                " Waktu tersebut di luar jam operasional kami. Boleh pilih waktu lain?"
            )
        elif missing == ["tanggal", "jam"]:
            ask = (
                " May we know the date and time you would like?"
                if en else
                " Boleh kami tahu tanggal dan jam yang Anda inginkan?"
            )
        elif missing == ["tanggal"]:
            ask = (
                " Could you confirm the date you would like?"
                if en else
                " Boleh dikonfirmasi tanggal yang Anda inginkan?"
            )
        elif missing == ["jam"]:
            ask = (
                " May we know the arrival time you would like?"
                if en else
                " Boleh kami tahu jam kedatangan yang Anda inginkan?"
            )
        else:
            ask = (
                " Please reply to this message to confirm the time; our team will"
                " confirm shortly."
                if en else
                " Mohon balas pesan ini untuk memastikan waktunya; tim kami akan segera mengonfirmasi."
            )
        return {"message": (intro + ask)[:MAX_MESSAGE_LEN], "clarification": True,
                "needs_body": False, "missing": missing + (["lewat"] if past else [])}

    text = (
        f"{sapa} thank you for contacting us. Your reservation"
        f"{pax_part}{date_part}{time_part} is confirmed. See you!"
        if en else
        f"{sapa} terima kasih sudah menghubungi kami. Reservasi Anda{pax_part}{date_part}{time_part} "
        "sudah kami konfirmasi. Sampai jumpa!"
    )
    return {"message": text[:MAX_MESSAGE_LEN], "clarification": False, "needs_body": False, "missing": []}


def slots_for_hours_check(slots: dict, created_at=None) -> dict:
    """Salinan slot dgn tanggal relatif sudah di-resolve (cek jam buka memakai
    tanggal saat permintaan dicatat, bukan 'besok' relatif terhadap hari ini)."""
    when = resolve_request_date(slots.get("tanggal"), created_at)
    return {**slots, "tanggal": when["date"] or slots.get("tanggal")}

"""Clock blocks: current time, spoken date and the S2S now-line.

Produces the WAKTU/TANGGAL sections and the rotating S2S time line. ``locale``
selects the wording and ``AGENT_TZ`` determines the local time; ``_now`` is the
single test seam for the clock.
"""

from __future__ import annotations

import os

from src.prompts.locales import normalize_locale

_ID_HARI = {0: "Senin", 1: "Selasa", 2: "Rabu", 3: "Kamis",
            4: "Jumat", 5: "Sabtu", 6: "Minggu"}
_ID_BULAN = {1: "Januari", 2: "Februari", 3: "Maret", 4: "April", 5: "Mei",
             6: "Juni", 7: "Juli", 8: "Agustus", 9: "September",
             10: "Oktober", 11: "November", 12: "Desember"}
_EN_HARI = {0: "Monday", 1: "Tuesday", 2: "Wednesday", 3: "Thursday",
            4: "Friday", 5: "Saturday", 6: "Sunday"}
_EN_BULAN = {1: "January", 2: "February", 3: "March", 4: "April", 5: "May",
             6: "June", 7: "July", 8: "August", 9: "September",
             10: "October", 11: "November", 12: "December"}

def _now(tz):
    """Seam untuk testability — test monkeypatch ini, bukan jam sistem."""
    from datetime import datetime
    return datetime.now(tz)

def _render_waktu(locale: str = "en") -> str:
    from zoneinfo import ZoneInfo
    import os
    # label = tz.key mentah, bukan "WITA" — benar otomatis saat AGENT_TZ override.
    tz = ZoneInfo(os.environ.get("AGENT_TZ", "Asia/Makassar"))
    now = _now(tz)
    if normalize_locale(locale) == "en":
        hari = _EN_HARI[now.weekday()]
        bulan = _EN_BULAN[now.month]
        return (
            "CURRENT TIME\n"
            f"- Right now it is {hari}, {now.day} {bulan} {now.year}, "
            f"{now.hour:02d}.{now.minute:02d} ({tz.key}).\n"
            "- Use this as the reference for 'today', 'tomorrow', 'this weekend', directly, "
            "without asking the caller to repeat a date that is already clear."
        )
    hari = _ID_HARI[now.weekday()]
    bulan = _ID_BULAN[now.month]
    return (
        "WAKTU SAAT INI\n"
        f"- Sekarang {hari}, {now.day} {bulan} {now.year}, "
        f"jam {now.hour:02d}.{now.minute:02d} ({tz.key}).\n"
        "- Pakai ini sebagai acuan 'hari ini', 'besok', 'akhir pekan', langsung tanpa "
        "meminta penelepon mengulang tanggal yang sudah jelas."
    )

def _tz_wib_label(tz, cur) -> str:
    """Label zona lokal Indonesia dari offset: +7 WIB, +8 WITA, +9 WIT.
    Di luar itu kunci tz mentah — jangan mengarang label."""
    try:
        off = tz.utcoffset(cur.replace(tzinfo=tz))
        hours = int((off.total_seconds() if off else 0) // 3600)
        return {7: "WIB", 8: "WITA", 9: "WIT"}.get(hours, tz.key)
    except Exception:
        return tz.key

def _render_tanggal_s2s(now=None, locale: str = "en") -> str:
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(os.environ.get("AGENT_TZ", "Asia/Makassar"))
    if now is None:
        cur = _now(tz)
    elif isinstance(now, datetime):
        cur = now if now.tzinfo is None else now.astimezone(tz)
        cur = cur.replace(tzinfo=None)
    else:
        cur = now
    besok = cur + timedelta(days=1)
    # WA-TIME (3 Nov): jam saat ini ikut — dulu hanya tanggal sehingga "apakah
    # buka sekarang?" (01.18 WITA) dijawab tanpa acuan jam. English keeps the
    # same clock format as `_render_waktu` (digits); Indonesian keeps the S2S
    # ticketing contract words (`tts.time_words_id`, "jam tiga sore").
    if normalize_locale(locale) == "en":
        return (
            f"Today is {_EN_HARI[cur.weekday()]}, {cur.day} {_EN_BULAN[cur.month]} {cur.year} "
            f"({_tz_wib_label(tz, cur)}); it is now {cur.hour:02d}.{cur.minute:02d}; "
            f"'tomorrow' = {besok.day} {_EN_BULAN[besok.month]} {besok.year}."
        )
    from src.prompts.tts import time_words_id

    return (
        f"Hari ini {_ID_HARI[cur.weekday()]}, {cur.day} {_ID_BULAN[cur.month]} {cur.year} "
        f"({_tz_wib_label(tz, cur)}); sekarang pukul {time_words_id(cur.hour, cur.minute)}; "
        f"'besok' = {besok.day} {_ID_BULAN[besok.month]} {besok.year}."
    )

def render_s2s_now_line(locale: str = "en") -> str:
    """Baris waktu segar untuk digest rotasi S2S (WA-TIME): dipanggil ulang
    tiap giliran/rotasi supaya konteks jam tidak basi di panggilan panjang."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(os.environ.get("AGENT_TZ", "Asia/Makassar"))
    cur = _now(tz)
    if normalize_locale(locale) == "en":
        return (
            f"Current time: {_EN_HARI[cur.weekday()]}, "
            f"{cur.hour:02d}.{cur.minute:02d} ({_tz_wib_label(tz, cur)})."
        )
    from src.prompts.tts import time_words_id

    return (
        f"Waktu sekarang: {_ID_HARI[cur.weekday()]}, "
        f"pukul {time_words_id(cur.hour, cur.minute)} ({_tz_wib_label(tz, cur)})."
    )

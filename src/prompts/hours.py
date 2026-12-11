"""Evaluator jam-operasional-vs-waktu (NFX-11, tutup G-11).

Format nyata yg didukung: "HH:MM-HH:MM" (toleran . vs :, spasi, label WITA/
setiap hari), "24 jam", rentang lintas tengah malam ("22:00-02:00").
Tak ter-parse/kosong → "unknown" (fail-open ke aturan lama).

Handset UAT 20 Okt: `requested_slot_status` — waktu kunjungan YANG DIMINTA
penelepon (tanggal/jam apa adanya dari create_ticket) vs jam buka terbit
tenant, termasuk hari ("Selasa-Minggu", "tutup Senin").
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

_HM_RE = re.compile(r"(\d{1,2})[.:](\d{2})")
_24_RE = re.compile(r"24\s*jam", re.IGNORECASE)


def _window(text: str) -> tuple[int, int] | str | None:
    """Jam buka → (buka, tutup) dalam menit, "24h", atau None (tak terbaca)."""
    if _24_RE.search(text):
        return "24h"
    spans = _HM_RE.findall(text)
    if len(spans) < 2:
        return None
    try:
        open_h, open_m = int(spans[0][0]), int(spans[0][1])
        close_h, close_m = int(spans[1][0]), int(spans[1][1])
    except ValueError:
        return None
    if not (open_h < 24 and close_h < 24 and open_m < 60 and close_m < 60):
        return None
    return open_h * 60 + open_m, close_h * 60 + close_m


def _in_window(win: tuple[int, int] | str, mins: int) -> bool:
    if win == "24h":
        return True
    o, c = win
    if o == c:
        return True
    if o < c:
        return o <= mins < c
    return mins >= o or mins < c


_ZONE_TZ = {"WIB": "Asia/Jakarta", "WITA": "Asia/Makassar", "WIT": "Asia/Jayapura"}


def tz_for_zone(zone: str | None, business_hours: str | None = None) -> str | None:
    """IANA zone for a tenant: agent_config.zone label (WIB/WITA/WIT), else the
    label written into the hours text by the onboarding hours field (LF-065).
    None = unknown (caller keeps the AGENT_TZ default)."""
    label = str(zone or "").strip().upper()
    if label in _ZONE_TZ:
        return _ZONE_TZ[label]
    m = re.search(r"\b(WITA|WIB|WIT)\b", str(business_hours or "").upper())
    return _ZONE_TZ[m.group(1)] if m else None


def evaluate_hours(business_hours: str | None, now: datetime | None = None) -> str:
    """jam buka vs waktu → "open" | "closed" | "unknown"."""
    from zoneinfo import ZoneInfo
    import os

    tz = ZoneInfo(os.environ.get("AGENT_TZ", "Asia/Makassar"))
    text = (business_hours or "").strip()
    if not text:
        return "unknown"
    win = _window(text)
    if win is None:
        return "unknown"
    cur = now.astimezone(tz) if isinstance(now, datetime) and now.tzinfo else now
    if not isinstance(cur, datetime):
        from src.prompts.sections import _now

        cur = _now(tz)
    return "open" if _in_window(win, cur.hour * 60 + cur.minute) else "closed"


def evaluate_now(business_hours: str | None, now: datetime | None = None) -> str:
    """Status buka/tutup SEKARANG untuk baris INFO INTI S2S (WA-TIME): window
    JAM BUKA + hari buka (evaluate_hours tidak cek hari dan tax dipakai jalur
    lain tanpa perubahan). Multi-rentang per hari / tak ter-parse → "unknown"
    (jangan menebak — _open_days memang menolak jadwal multi-rentang)."""
    from zoneinfo import ZoneInfo
    import os

    text = (business_hours or "").strip()
    if not text:
        return "unknown"
    days = _open_days(text.casefold())
    if days is None:
        return "unknown"
    win = _window(text)
    if win is None:
        return "unknown"
    tz = ZoneInfo(os.environ.get("AGENT_TZ", "Asia/Makassar"))
    if not isinstance(now, datetime):
        from src.prompts.sections import _now

        now = _now(tz)
    cur = now.astimezone(tz) if now.tzinfo else now
    if cur.weekday() not in days:
        return "closed"
    if win == "24h":
        return "open"
    return "open" if _in_window(win, cur.hour * 60 + cur.minute) else "closed"


# ----------------------------------------------------- waktu yang diminta

_DAYS = {
    "senin": 0, "monday": 0, "selasa": 1, "tuesday": 1, "rabu": 2, "wednesday": 2,
    "kamis": 3, "thursday": 3, "jumat": 4, "jum'at": 4, "friday": 4,
    "sabtu": 5, "saturday": 5, "minggu": 6, "ahad": 6, "sunday": 6,
}
_DAY_PAT = "(" + "|".join(sorted(map(re.escape, _DAYS), key=len, reverse=True)) + ")"
_DAY_RE = re.compile(rf"\b{_DAY_PAT}\b")
_DAY_RANGE_RE = re.compile(rf"\b{_DAY_PAT}\s*(?:-|–|—|s/d|sampai|hingga|to)\s*{_DAY_PAT}\b")
_CLOSED_RE = re.compile(r"\b(tutup|libur|kecuali|closed|except)\b")
# "minggu depan/ini/lalu" = pekan, bukan hari Minggu (kecuali "hari minggu ...").
_WEEK_RE = re.compile(r"(?<!hari )\bminggu\s+(?:depan|ini|lalu|kemarin)\b")
_MONTHS = {
    "januari": 1, "january": 1, "jan": 1, "februari": 2, "february": 2, "feb": 2,
    "maret": 3, "march": 3, "mar": 3, "april": 4, "apr": 4, "mei": 5, "may": 5,
    "juni": 6, "june": 6, "jun": 6, "juli": 7, "july": 7, "jul": 7,
    "agustus": 8, "august": 8, "agu": 8, "agt": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9, "oktober": 10, "october": 10, "okt": 10, "oct": 10,
    "november": 11, "nov": 11, "desember": 12, "december": 12, "des": 12, "dec": 12,
}
_MONTH_PAT = "(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + ")"
_NUM_WORDS = {
    "dua belas": 12, "sebelas": 11, "sepuluh": 10, "sembilan": 9, "delapan": 8,
    "tujuh": 7, "enam": 6, "lima": 5, "empat": 4, "tiga": 3, "dua": 2, "satu": 1,
    "twelve": 12, "eleven": 11, "ten": 10, "nine": 9, "eight": 8, "seven": 7,
    "six": 6, "five": 5, "four": 4, "three": 3, "two": 2, "one": 1,
}


def _open_days(low: str) -> set[int] | None:
    """Hari buka dari teks jam buka; tanpa nama hari = setiap hari; None = tak pasti."""
    found = _DAY_RE.findall(low)
    if not found:
        return set(range(7))
    rng = _DAY_RANGE_RE.search(low)
    if rng and len(found) == 2:
        a, b = _DAYS[rng.group(1)], _DAYS[rng.group(2)]
        days = {(a + i) % 7 for i in range((b - a) % 7 + 1)}
    elif not rng:
        days = {_DAYS[d] for d in found}
    else:
        # ponytail: jadwal multi-rentang ("Senin-Jumat …, Sabtu …") tidak ditebak;
        # upgrade = jam buka terstruktur per hari di agent_config.
        return None
    if _CLOSED_RE.search(low):
        days = set(range(7)) - days
    return days


_DAY_NAMES_ID = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_DAY_NAMES_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def closed_days_note(business_hours: str | None, locale: str = "id") -> str:
    """'Selasa-Minggu 09.00-17.00' → 'Senin tutup' (prompt: model tak perlu
    menyimpulkan hari tutup dari rentang). '' bila setiap hari / tak pasti /
    teks sudah menyebut tutup.

    Default stays ``id`` because the only caller is the KB data renderer
    (``knowledge.render_info_inti``); a prompt builder that renders an English
    section passes ``locale="en"`` and gets "closed on Monday"."""
    low = (business_hours or "").strip().casefold()
    days = _open_days(low) if low else None
    if not days or len(days) == 7 or _CLOSED_RE.search(low):
        return ""
    names = _DAY_NAMES_ID if locale == "id" else _DAY_NAMES_EN
    days_text = ", ".join(names[d] for d in sorted(set(range(7)) - days))
    return days_text + " tutup" if locale == "id" else f"closed on {days_text}"


_NUM_WORD_PAT = "|".join(sorted(map(re.escape, _NUM_WORDS), key=len, reverse=True))
# Penanda waktu boleh mendahului jam ("besok malam pukul delapan", "malam ini jam
# tujuh"); salam "selamat malam jam …" (transkrip sering tanpa koma) tidak ikut.
# Penanda SETELAH angka tetap menang — lihat _requested_minutes.
_JAM_TEXT_RE = re.compile(
    rf"\b(?:(?<!selamat )(?:pagi|siang|sore|malam)(?:\s+ini)?\s+)?(?:jam|pukul)\s+(?:\d{{1,2}}(?:[.:]\d{{2}})?|{_NUM_WORD_PAT})\b(?:\s+(?:pagi|siang|sore|malam))?"
    r"|\b\d{1,2}[.:]\d{2}\b(?:\s+(?:pagi|siang|sore|malam))?"
)
_TANGGAL_TEXT_RE = re.compile(
    rf"\b\d{{4}}-\d{{2}}-\d{{2}}\b|\b\d{{1,2}}\s+{_MONTH_PAT}\b(?:\s+\d{{4}})?|\b\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?\b"
    r"|\b(?:lusa|besok|hari ini|malam ini|sore ini|today|tomorrow|tonight)\b"
    rf"|\b(?:hari\s+)?{_DAY_PAT}\b"
)


def slot_phrases_from_text(text: str | None) -> tuple[str | None, str | None]:
    """Ucapan bebas penelepon → (tanggal, jam) apa adanya, untuk jaring lapis 2
    (agen bilang 'dicatat' tanpa tool). Jam wajib berjangkar "jam/pukul" atau
    HH.MM supaya "empat orang" tak terbaca sebagai jam empat."""
    low = _WEEK_RE.sub(" ", (text or "").casefold())
    t = _TANGGAL_TEXT_RE.search(low)
    j = _JAM_TEXT_RE.search(low)
    return (t.group(0) if t else None, j.group(0) if j else None)


def separate_chat_datetime(slots: dict, messages: list[dict], local_zone: str) -> None:
    """Split one combined date/time only when the customer's latest dated turn agrees."""
    raw = slots.get("tanggal")
    if slots.get("jam") or not isinstance(raw, str):
        return
    combined = re.fullmatch(
        rf"\s*(?P<day>{_TANGGAL_TEXT_RE.pattern})\s*(?:,|@|at)?\s+"
        rf"(?P<clock>{_JAM_TEXT_RE.pattern})(?:\s*(?P<period>[ap]\.?m\.?))?"
        r"(?:\s+(?P<zone>WITA|WIB|WIT|UTC|GMT))?\s*",
        raw, flags=re.I,
    )
    if not combined:
        return
    for message in reversed(messages):
        if message.get("role") != "user" or not isinstance(message.get("content"), str):
            continue
        text = message["content"].casefold()
        days = [match[0] for match in _TANGGAL_TEXT_RE.finditer(text)]
        clocks = list(_JAM_TEXT_RE.finditer(text))
        if not days and not clocks:
            continue
        if days != [combined["day"].casefold()] or len(clocks) != 1:
            return
        suffix = re.match(r"\s*([ap]\.?m\.?)?\s*(wita|wib|wit|utc|gmt)?\b", text[clocks[0].end():])
        period, zone = suffix.groups() if suffix else (None, None)
        minutes = _requested_minutes(clocks[0][0] + " " + (period or "").replace(".", ""))
        modeled = _requested_minutes(combined["clock"] + " " + (combined["period"] or "").replace(".", ""))
        if minutes is None or minutes != modeled or (zone and combined["zone"] and zone != combined["zone"].lower()):
            return
        if zone and zone.upper() != local_zone:
            return  # Staff confirmation interprets the clock in the agent's local zone.
        slots["tanggal"] = combined["day"]
        slots["jam"] = f"{minutes // 60:02d}.{minutes % 60:02d}" + (f" {zone.upper()}" if zone else "")
        return


_PAX_TEXT_RE = re.compile(
    rf"\b(\d{{1,3}}|{_NUM_WORD_PAT})\s+(?:orang|people|persons|pax|guests)\b|\bfor\s+(\d{{1,3}}|{_NUM_WORD_PAT})\b"
)


def pax_from_text(text: str | None) -> int | None:
    """'untuk empat orang' / '4 orang' / 'for four' → 4 (jaring lapis 2)."""
    m = _PAX_TEXT_RE.search((text or "").casefold())
    if not m:
        return None
    raw = m.group(1) or m.group(2)
    return int(raw) if raw.isdigit() else _NUM_WORDS.get(raw)


def net_slots(texts: list[str]) -> dict:
    """Slot jaring lapis 2/3 dari teks berurutan prioritas (yang pertama menyebut
    menang per slot): tanggal & jam apa adanya (jam dinormalkan HH.MM bila
    terbaca), pax. Lapis 2 = [klaim agen, ucapan terakhir, permintaan awal];
    lapis 3 = giliran penelepon terbaru dulu."""
    out: dict = {}
    for t in texts:
        tgl, jam = slot_phrases_from_text(t)
        if tgl and "tanggal" not in out:
            out["tanggal"] = tgl
        if jam and "jam" not in out:
            mins = _requested_minutes(jam)
            out["jam"] = f"{mins // 60:02d}.{mins % 60:02d}" if mins is not None else jam
        pax = pax_from_text(t)
        if pax and "pax" not in out:
            out["pax"] = pax
    return out


def _requested_minutes(jam: str) -> int | None:
    """'19.00' / 'jam 7 malam' / 'tujuh malam' / '3 pm' → menit sejak 00:00."""
    low = jam.casefold()
    if re.search(r"\b(?:jam|pukul)\b.*\b(?:pagi|siang|sore|malam)\b", low):
        low = low[re.search(r"\b(?:jam|pukul)\b", low).start():]  # "sore jam 3 pagi" = 03.00
    m = _HM_RE.search(low)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
    else:
        d = re.search(r"\b(\d{1,2})\b", low)
        if d:
            h, mi = int(d.group(1)), 0
        else:
            w = next((v for k, v in _NUM_WORDS.items() if re.search(rf"\b{k}\b", low)), None)
            if w is None:
                return None
            h, mi = w, 0
    if h < 12 and (re.search(r"\b(sore|pm|evening|afternoon|tonight)\b", low)
                   or (h >= 5 and re.search(r"\b(malam|night)\b", low))
                   or (h <= 3 and re.search(r"\bsiang\b", low))):
        h += 12
    elif h == 12 and re.search(r"\b(malam|midnight|am)\b", low):
        h = 0
    if not (0 <= h < 24 and 0 <= mi < 60):
        return None
    return h * 60 + mi


def _requested_weekday(tanggal: str, today: date) -> int | None:
    """Hari (0=Senin) dari tanggal apa adanya; None bila tak pasti."""
    low = tanggal.casefold().strip()
    if not low:
        return None
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", low)
    try:
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).weekday()
        m = (re.search(rf"\b(\d{{1,2}})\s+{_MONTH_PAT}\b(?:\s+(\d{{4}}))?", low)
             or re.search(rf"\b{_MONTH_PAT}\s+(\d{{1,2}})\b(?:,?\s+(\d{{4}}))?", low))
        if m:
            g = m.groups()
            day, mon = (int(g[0]), _MONTHS[g[1]]) if g[0].isdigit() else (int(g[1]), _MONTHS[g[0]])
            year = int(g[2]) if g[2] else today.year
            d = date(year, mon, day)
            if not g[2] and d < today:
                d = date(year + 1, mon, day)
            return d.weekday()
        m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", low)
        if m:
            year = int(m.group(3)) if m.group(3) else today.year
            year += 2000 if year < 100 else 0
            return date(year, int(m.group(2)), int(m.group(1))).weekday()
    except ValueError:
        return None
    if re.search(r"\b(lusa|day after tomorrow)\b", low):
        return (today + timedelta(days=2)).weekday()
    if re.search(r"\b(besok|tomorrow)\b", low):
        return (today + timedelta(days=1)).weekday()
    if re.search(r"\b(hari ini|today|tonight|malam ini|sore ini|siang ini|nanti)\b", low):
        return today.weekday()
    days = {_DAYS[d] for d in _DAY_RE.findall(_WEEK_RE.sub(" ", low))}
    return days.pop() if len(days) == 1 else None


def requested_slot_status(
    business_hours: str | None, tanggal: str | None, jam: str | None, now: datetime | None = None,
) -> str:
    """Waktu kunjungan yang diminta vs jam buka → "open" | "closed" | "unknown".

    "closed" HANYA bila pasti (hari tutup, atau jam di luar rentang). Jam buka /
    jam diminta tak terbaca → "unknown" (pemanggil mencatat seperti biasa).
    Hari tak pasti ("minggu depan") → cek jam saja.
    """
    from zoneinfo import ZoneInfo
    import os

    text = (business_hours or "").strip().casefold()
    if not text or not str(jam or "").strip():
        return "unknown"
    win = _window(text)
    days = _open_days(text)
    mins = _requested_minutes(str(jam))
    if win is None or days is None or mins is None:
        return "unknown"
    tz = ZoneInfo(os.environ.get("AGENT_TZ", "Asia/Makassar"))
    if not isinstance(now, datetime):
        from src.prompts.sections import _now

        now = _now(tz)
    today = (now.astimezone(tz) if now.tzinfo else now).date()
    wd = _requested_weekday(str(tanggal or ""), today)
    if wd is not None and wd not in days:
        return "closed"
    return "open" if _in_window(win, mins) else "closed"

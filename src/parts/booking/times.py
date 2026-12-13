"""Booking — the loose date/time readers the availability verbs rely on.

Part of the :mod:`src.booking` split; the facade re-exports every name here.
"""

from __future__ import annotations

import re

# ----- helpers availability -----------------------------------------------------

_HOURS_RE = re.compile(r"(\d{1,2})[:.]\d{2}\s*-\s*(\d{1,2})[:.]\d{2}")
_HOUR_RE = re.compile(r"\d{1,2}")


def _hours_window(hours: str) -> tuple[int, int] | None:
    m = _HOURS_RE.search(hours or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def _hour_of(jam) -> int | None:
    """Jam pertama yang muncul di ucapan caller ('19.00', 'jam 7 malam') → int."""
    m = _HOUR_RE.search(str(jam or ""))
    return int(m.group()) if m else None


_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _iso_date(tanggal) -> str | None:
    """Return ISO YYYY-MM-DD kalau pattern cocok, else None. Caller stores
    tanggal APA ADANYA — kita cuma lookup DB kalau caller mengirim ISO."""
    if not tanggal:
        return None
    return tanggal if _ISO_DATE_RE.match(str(tanggal).strip()) else None


def _jam_normalized(jam: str | None) -> str | None:
    """Normalisasi '19.00' / 'jam 7 malam' → '19:00' / '07:00' untuk match
    slot_label. Return None kalau tak ada jam numeric."""
    if not jam:
        return None
    h = _hour_of(jam)
    return f"{h:02d}:00" if h is not None else None

"""B2B-06 — Booking engine generik: profil per vertikal + 5 verb.

Satu engine untuk SEMUA vertikal. Slot, resource noun, dan sumber availability
datang dari ``data/profiles/<vertical>.yaml``; verb-nya fungsi polos
``(args, profile) -> dict`` dengan ``{"ok": bool, ...}`` (guardrails §2.1 —
tanpa class/framework). Confirm gate ``create_booking`` DITEGAKKAN di sini
(kode), bukan lewat disiplin LLM: tanpa ``confirmed is True`` atau dengan slot
kurang → tidak ada tulis DB.

Split layout (``src/parts/booking/``), imported in this order:

  profile       vertical profiles, slot coercion and validation
  context       server-side vertical pinning and the per-tenant calendar
  times         the loose date/time readers
  availability  the availability dispatcher and its per-vertical helpers
  bookings      the find/create/update/escalate verbs
  selftest      the offline selftest (``python -m src.booking --selftest``)

Every name the parts define is re-exported here unchanged, so
``from src.booking import ...`` and ``dir()`` keep working.

This module is a monkeypatch seam: ``tests/test_tenant_calendar.py`` patches
``_gcal_client`` and callers patch ``load_profile`` on this path, so the parts
resolve both through this module at call time instead of binding them at
import time.
"""

from __future__ import annotations

# profile
from src.parts.booking.profile import (
    PROFILES_PATH,
    _OPTION_STRIP_TOKENS,
    _canonical_option,
    _coerce,
    _option_tokens,
    load_profile,
    missing_required_slots,
    slot_errors,
)

# context
from src.parts.booking.context import (
    _gcal_client,
    active_vertical,
    pinned_vertical,
    tenant_calendar_cfg,
    tenant_calendar_var,
    vertical_var,
)

# times
from src.parts.booking.times import (
    _HOURS_RE,
    _HOUR_RE,
    _ISO_DATE_RE,
    _hour_of,
    _hours_window,
    _iso_date,
    _jam_normalized,
)

# availability
from src.parts.booking.availability import (
    _availability_gcal,
    _availability_hours,
    _availability_pax,
    check_availability,
)

# bookings
from src.parts.booking.bookings import create_booking, escalate, find_bookings, update_booking

# selftest
from src.parts.booking.selftest import _booking_rows, _call_id, _call_id_reset, _selftest, main

__all__ = [
    "PROFILES_PATH",
    "_HOURS_RE",
    "_HOUR_RE",
    "_ISO_DATE_RE",
    "_OPTION_STRIP_TOKENS",
    "_availability_gcal",
    "_availability_hours",
    "_availability_pax",
    "_booking_rows",
    "_call_id",
    "_call_id_reset",
    "_canonical_option",
    "_coerce",
    "_gcal_client",
    "_hour_of",
    "_hours_window",
    "_iso_date",
    "_jam_normalized",
    "_option_tokens",
    "_selftest",
    "active_vertical",
    "check_availability",
    "create_booking",
    "escalate",
    "find_bookings",
    "load_profile",
    "main",
    "missing_required_slots",
    "pinned_vertical",
    "slot_errors",
    "tenant_calendar_cfg",
    "tenant_calendar_var",
    "update_booking",
    "vertical_var",
]

if __name__ == "__main__":  # python -m src.booking --selftest
    raise SystemExit(main())

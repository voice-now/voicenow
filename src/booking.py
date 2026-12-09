"""B2B-06 — Booking engine generik: profil per vertikal + 5 verb.

Satu engine untuk SEMUA vertikal. Slot, resource noun, dan sumber availability
datang dari ``data/profiles/<vertical>.yaml``; verb-nya fungsi polos
``(args, profile) -> dict`` dengan ``{"ok": bool, ...}`` (guardrails §2.1 —
tanpa class/framework). Confirm gate ``create_booking`` DITEGAKKAN di sini
(kode), bukan lewat disiplin LLM: tanpa ``confirmed is True`` atau dengan slot
kurang → tidak ada tulis DB.

Split layout (``src/parts/booking/``), loaded in this order by
``src/_source_parts.py``:

  profile       vertical profiles, slot coercion and validation
  context       server-side vertical pinning and the per-tenant calendar
  times         the loose date/time readers
  availability  the availability dispatcher and its per-vertical helpers
  bookings      the find/create/update/escalate verbs
  selftest      the offline selftest (``python -m src.booking --selftest``)

This module is a monkeypatch seam: ``tests/test_tenant_calendar.py`` and the
booking tests patch ``_gcal_client`` (and callers patch ``load_profile``) on
this path. The parts are executed into this module's namespace, not imported as
submodules, so every call site keeps reading the patched name and
``from src.booking import ...`` stays unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/booking",
    ("profile", "context", "times", "availability", "bookings", "selftest"),
)

del load_parts

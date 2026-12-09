"""N02 — penyimpanan intent pesan WhatsApp tiket (SQLite lokal, additive).

Tiket → keputusan staf (Confirm/Follow-up) → antrean pengiriman via sesi WA
tenant. Tabel dibuat lewat MIGRATIONS (src/storage.py, user_version = 7) dengan
schema di modul ini (pola DQ-02: schema modular, migrasi append-only).

Status transport per intent: pending → sent | failed | unknown. `sent` = klik
kirim WA Web selesai — BUKAN bukti diterima handset. `unknown` tidak pernah
di-resend otomatis (rekonsiliasi = keputusan staf).

Catatan keamanan (Mimosa): SQL selalu literal inline pada tiap execute(),
seluruh nilai eksternal lewat parameter binding (?).

Split layout (``src/storage/parts/ticket_wa/``), loaded in this order by
``src/_source_parts.py``:

  schema    additive schema/upgrade SQL, lazy connection, dispatch lock
  intents   intent reads and the atomic enqueue transaction
  attempts  claim/heartbeat/fence/complete and staff reconciliation
  tickets   local ticket addressing and per-source resolution

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.storage.ticket_wa import ...``, ``dir()`` and every
monkeypatched name on this path keep working unchanged.
"""
from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/ticket_wa",
    ("schema", "intents", "attempts", "tickets"),
)

del load_parts

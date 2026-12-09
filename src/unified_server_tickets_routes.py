# src/unified_server_tickets_routes.py
"""PR-1: /api/tickets/* FastAPI routes. Extracted to avoid bloating unified_server.

N02 (24 Okt 2026): tindakan staf Confirm/Follow-up → intent pesan WhatsApp
durable+idempotent → dikirim worker sender via sesi WA tenant. Kontrak:
runs/N02-TICKET-WHATSAPP/contracts.md. Host = jalur staf (proxy ke container
bila termap); container = pelaksana (addressing by call_id — id tiket host ≠
container). Status transport: pending → sent | failed | unknown; `sent` = klik
kirim WA Web selesai (bukan bukti diterima handset); `unknown` tidak pernah
di-resend otomatis.

Split layout (``src/routes/tickets/``), loaded in this order by
``src/_source_parts.py``:

  common    tenant/locale helpers, ops events, staff proxy seams
  schemas   request bodies
  crud      /api/tickets list, create, detail, replay, delete, follow-ups
  intents   WhatsApp intent creation and draft payloads (N02)
  actions   container-addressed /actions/* endpoints
  staff     staff-facing /{ticket_id}/wa-* endpoints

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.unified_server_tickets_routes import ...`` and
every monkeypatched name on this path keep working unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "routes/tickets",
    ("common", "schemas", "crud", "intents", "actions", "staff"),
)

del load_parts

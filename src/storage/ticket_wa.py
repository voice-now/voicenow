"""N02 — penyimpanan intent pesan WhatsApp tiket (SQLite lokal, additive).

Tiket → keputusan staf (Confirm/Follow-up) → antrean pengiriman via sesi WA
tenant. Tabel dibuat lewat MIGRATIONS (src/storage.py, user_version = 7) dengan
schema di modul ini (pola DQ-02: schema modular, migrasi append-only).

Status transport per intent: pending → sent | failed | unknown. `sent` = klik
kirim WA Web selesai — BUKAN bukti diterima handset. `unknown` tidak pernah
di-resend otomatis (rekonsiliasi = keputusan staf).

Catatan keamanan (Mimosa): SQL selalu literal inline pada tiap execute(),
seluruh nilai eksternal lewat parameter binding (?).

Split layout (``src/storage/parts/ticket_wa/``), imported in this order:

  schema    additive schema/upgrade SQL, lazy connection, dispatch lock
  intents   intent reads and the atomic enqueue transaction
  attempts  claim/heartbeat/fence/complete and staff reconciliation
  tickets   local ticket addressing and per-source resolution

Every name the parts define is re-exported here unchanged, so
``from src.storage.ticket_wa import ...`` and ``dir()`` keep working unchanged.
"""

from __future__ import annotations

# schema
from src.storage.parts.ticket_wa.schema import (
    INTENT_STATUSES,
    REVIEW01_SCHEMA,
    SCHEMA,
    _conn,
    attempt_lease_seconds,
    dispatch_ownership,
)

# intents
from src.storage.parts.ticket_wa.intents import (
    _atomic_conn,
    _intent_row_to_dict,
    _now,
    add_intent_event,
    enqueue_intent,
    get_active_intent,
    get_intent,
    get_intent_by_idempotency_key,
    insert_intent,
    list_intents,
    list_pending_intents,
)

# attempts
from src.storage.parts.ticket_wa.attempts import (
    claim_intent,
    complete_attempt,
    complete_intent,
    hold_before_submit,
    intent_owned_by,
    list_intent_events,
    resolve_intent,
    revise_intent,
    set_intent_status,
    touch_attempt,
)

# tickets
from src.storage.parts.ticket_wa.tickets import (
    get_ticket_by_call,
    get_ticket_by_source,
    resolve_ticket_status,
    ticket_source,
)

__all__ = [
    "INTENT_STATUSES",
    "REVIEW01_SCHEMA",
    "SCHEMA",
    "_atomic_conn",
    "_conn",
    "_intent_row_to_dict",
    "_now",
    "add_intent_event",
    "attempt_lease_seconds",
    "claim_intent",
    "complete_attempt",
    "complete_intent",
    "dispatch_ownership",
    "enqueue_intent",
    "get_active_intent",
    "get_intent",
    "get_intent_by_idempotency_key",
    "get_ticket_by_call",
    "get_ticket_by_source",
    "hold_before_submit",
    "insert_intent",
    "intent_owned_by",
    "list_intent_events",
    "list_intents",
    "list_pending_intents",
    "resolve_intent",
    "resolve_ticket_status",
    "revise_intent",
    "set_intent_status",
    "ticket_source",
    "touch_attempt",
]

"""Human Inbox stateless (Supabase + Meta Cloud API) — satu-satunya inbox resmi D-24.

Tidak ada SQLite container, tidak ada jembatan ke container tenant, tidak ada
Playwright/DOM, tidak ada `wa_identity`. Semua data thread/pesan hidup di
Supabase dan semua pengiriman keluar lewat
:mod:`src.channels.whatsapp_meta`.

Perilaku kunci:

* Idempotensi pesan masuk: ``unique (tenant_id, channel, idempotency_key)`` —
  retry webhook tidak menggandakan baris (dan tidak menggandakan baris usage).
* Isolasi tenant: **setiap** query menyertakan ``tenant_id`` eksplisit.
* Jendela 24 jam: staf yang membalas di luar jendela mendapat status
  ``template_required`` (bukan kegagalan senyap); pesan tidak dikirim.
* Opt-out pelanggan (STOP) mengunci thread ke mode ``human`` dan memblokir
  balasan otomatis maupun staf berikutnya sampai dipulihkan.

DDL tabel inbox ada di :data:`INBOX_SCHEMA_SQL`. Migrasi D-24 dimiliki sub-agen
lain, jadi konstanta ini diekspor untuk ditempel ke
``migrations/0001_init.sql`` (lihat laporan).

Bagian "kompatibilitas legacy" di bawah mempertahankan simbol yang masih
di-import modul lain (tiket/promise/automation) tetapi **fail-closed**: jalur QR
dan pengirim lama sudah tidak ada.
"""

from __future__ import annotations

# Re-exported stdlib names: ``src.inbox_wa.X`` was importable before the split.
import json  # noqa: F401
import os  # noqa: F401
import re  # noqa: F401
from dataclasses import dataclass  # noqa: F401
from datetime import datetime, timezone  # noqa: F401
from typing import Any, Iterable, Mapping  # noqa: F401
from uuid import UUID  # noqa: F401

from src import inbox_lifecycle as lifecycle  # noqa: F401
from src.inbox_text import is_stop, norm_text, number_digits  # noqa: F401

# One responsibility per module; every name below is re-exported unchanged.
from src.inbox_wa_schema import (  # noqa: F401
    CHANNEL,
    INBOX_SCHEMA_SQL,
    MAX_BODY,
    MEDIA_TEXT,
    OUTBOUND_STATUSES,
    STOP_REPLY,
    _UUID_RE,
)
from src.inbox_wa_errors import (  # noqa: F401
    InboundRecord,
    InboxError,
    InboxStoreUnavailable,
)
from src.inbox_wa_store import (  # noqa: F401
    _actor_uuid,
    _json,
    _parse_ts,
    _query,
    conversation_id_of,
    jsonb,
    literal,
    tenant_uuid,
    timestamp,
)
from src.inbox_wa_records import (  # noqa: F401
    mark_receipt,
    record_ai_reply,
    record_inbound,
    record_outbound,
)
from src.inbox_wa_reads import (  # noqa: F401
    _initials,
    first_inbound_text,
    has_ai_reply,
    last_inbound_at,
    list_messages,
    list_threads,
    staff_directory,
    thread,
    thread_any,
)
from src.inbox_wa_transitions import (  # noqa: F401
    assign,
    hand_back,
    handoff,
    pending_threads,
    set_ai_disabled,
    set_lead_tag,
    set_mode,
    set_state,
)
from src.inbox_wa_dispatch import (  # noqa: F401
    _existing_outbound,
    ai_allowed,
    send_staff_reply,
)
from src.inbox_wa_readiness import (  # noqa: F401
    FIRST_CLASS_CHANNELS,
    channel_statuses,
    linked_ticket,
    readiness,
    readiness_any,
)
from src.inbox_wa_legacy import (  # noqa: F401
    _fetch_activation,
    _notice,
    _vertical,
    activation,
    admitted,
    conversation_key,
    mode,
    queue_staff_reply,
    queue_workflow_reply,
    reset_activation,
    send_followup,
    sends_enabled,
    staff_verified_conversation,
    tick,
)


__all__ = [
    "CHANNEL",
    "FIRST_CLASS_CHANNELS",
    "INBOX_SCHEMA_SQL",
    "InboundRecord",
    "InboxError",
    "InboxStoreUnavailable",
    "MEDIA_TEXT",
    "OUTBOUND_STATUSES",
    "STOP_REPLY",
    "activation",
    "admitted",
    "ai_allowed",
    "assign",
    "channel_statuses",
    "conversation_id_of",
    "conversation_key",
    "first_inbound_text",
    "hand_back",
    "handoff",
    "jsonb",
    "last_inbound_at",
    "linked_ticket",
    "list_messages",
    "list_threads",
    "literal",
    "mark_receipt",
    "mode",
    "readiness",
    "readiness_any",
    "record_ai_reply",
    "record_inbound",
    "record_outbound",
    "send_staff_reply",
    "set_lead_tag",
    "sends_enabled",
    "set_mode",
    "set_state",
    "staff_directory",
    "thread",
    "thread_any",
    "tenant_uuid",
    "timestamp",
]

"""Storage facade — one package, one import name (`src.storage`).

This package replaces the former `src/storage.py` / `src/storage/` collision.
Every name the single module exposed is re-exported here unchanged, so
`from src import storage; storage.foo(...)` and `from src.storage import foo`
keep working. Responsibilities live in one module each:

  connections    DB path, `_connect`, `_conn`, `_ticket_write_txn`
  schema         DDL constants and the append-only MIGRATIONS registry
  migrate        `init_db` / `bootstrap_db` (schema application + seeding)
  calls          call metering, analytics, entry-context counts
  schedule       resource schedule (slots, blackout)
  kb             local FTS5 knowledge-base index
  reservations   reservations and bookings (incl. read-only ticket projection)
  tickets        ticket create/update/find/delete + request tombstones
  demo           anonymous demo sessions, events, page views
  demo_reports   demo traffic/funnel/CSV aggregations
  chat_events    WhatsApp chat event log for the dashboard
  followups      manual call-followup ledger
  demo_transcripts  consented demo transcript capture
  ticket_wa      WhatsApp ticket intent queue
  message_templates  message template DDL
  cli            `--selftest`, `--list`, `--dump-calls` entry points

`DB_PATH` is a property forwarding to `connections.DB_PATH`, so the historical
`storage.DB_PATH = ...` switch (and monkeypatching) still points every module at
one store.
"""

from __future__ import annotations

from pathlib import Path

from . import connections  # noqa: F401  (submodule attribute preserved)
from .connections import _connect, _conn, _ticket_write_txn  # noqa: F401
from . import schema  # noqa: F401
from .schema import (
    META_RUNTIME_SCHEMA,
    MIGRATIONS,
    SCHEMA,
    TICKETS_SCHEMA,
    TICKET_PROMISES_SCHEMA,
    TICKET_TOMBSTONES_SCHEMA,
    WORKFLOW_QUESTIONS_SCHEMA,
)
from . import migrate  # noqa: F401
from .migrate import PROFILES_PATH, _migrate, bootstrap_db, init_db  # noqa: F401
from . import calls  # noqa: F401
from .calls import (
    analytics_summary,
    end_call,
    entry_context_summary,
    get_call,
    list_calls,
    list_calls_page,
    start_call,
    upsert_call_record,
)
from . import schedule  # noqa: F401
from .schedule import (
    _seed_resource_schedule_from_profiles,  # noqa: F401
    find_schedule,
    save_schedule,
    set_blackout,
)
from . import kb  # noqa: F401
from .kb import (
    _KB_SCHEMA_FTS,  # noqa: F401
    _KB_SCHEMA_LIKE,  # noqa: F401
    _cap_hits,  # noqa: F401
    _raw_search_kb,  # noqa: F401
    index_kb_chunk,
    rebuild_kb_index,
    search_kb,
    search_kb_like,
)
from . import demo_transcripts  # noqa: F401
from . import message_templates  # noqa: F401
from . import ticket_wa  # noqa: F401
from . import reservations  # noqa: F401
from .reservations import (
    _shadow_tickets_enabled,  # noqa: F401
    find_bookings,
    has_reservation,
    list_reservations,
    save_booking,
    save_reservation,
    update_booking,
    update_reservation,
)
from . import tickets  # noqa: F401
from .tickets import (
    _delete_ticket_locked,  # noqa: F401
    _require_live_ticket_source,  # noqa: F401
    _ticket_deletion_hashes,  # noqa: F401
    create_followup_ticket,
    create_followup_ticket_with_snapshot,
    delete_ticket,
    escalate_call_ticket,
    find_tickets,
    get_ticket_by_id,
    insert_call_ticket_if_absent,
    insert_ticket,
    ticket_request_hashes,
    update_ticket,
    upsert_call_ticket,
    upsert_call_ticket_with_snapshot,
)
from . import demo  # noqa: F401
from .demo import (
    DEMO_WIB,
    add_demo_event,
    add_demo_page_view,
    bump_demo_turn,
    demo_period_days,
    demo_session_detail,
    end_demo_session,
    list_demo_sessions,
    start_demo_session,
)
from . import demo_reports  # noqa: F401
from .demo_reports import (
    demo_export_rows,
    demo_funnel_daily,
    demo_top_pages,
    demo_traffic_summary,
)
from . import chat_events  # noqa: F401
from .chat_events import (
    CHAT_CATEGORIES,
    CHAT_STATUSES,
    chat_events_summary,
    list_chat_events,
    log_chat_event,
    mark_chat_event,
)
from . import followups  # noqa: F401
from .followups import list_manual_call_followups, record_manual_call_followup
from . import cli  # noqa: F401
from .cli import _dump_calls_cli, _list, _selftest, _selftest_bookings, main  # noqa: F401

__all__ = [
    # connections / lifecycle
    "Path",
    "PROFILES_PATH",
    "bootstrap_db",
    "init_db",
    # schema
    "SCHEMA",
    "TICKETS_SCHEMA",
    "MIGRATIONS",
    "TICKET_TOMBSTONES_SCHEMA",
    "TICKET_PROMISES_SCHEMA",
    "META_RUNTIME_SCHEMA",
    "WORKFLOW_QUESTIONS_SCHEMA",
    # calls
    "analytics_summary",
    "end_call",
    "entry_context_summary",
    "get_call",
    "list_calls",
    "list_calls_page",
    "start_call",
    "upsert_call_record",
    # schedule
    "find_schedule",
    "save_schedule",
    "set_blackout",
    # kb
    "index_kb_chunk",
    "rebuild_kb_index",
    "search_kb",
    "search_kb_like",
    # reservations / bookings
    "find_bookings",
    "has_reservation",
    "list_reservations",
    "save_booking",
    "save_reservation",
    "update_booking",
    "update_reservation",
    # tickets
    "create_followup_ticket",
    "create_followup_ticket_with_snapshot",
    "delete_ticket",
    "escalate_call_ticket",
    "find_tickets",
    "get_ticket_by_id",
    "insert_call_ticket_if_absent",
    "insert_ticket",
    "ticket_request_hashes",
    "update_ticket",
    "upsert_call_ticket",
    "upsert_call_ticket_with_snapshot",
    # demo
    "DEMO_WIB",
    "add_demo_event",
    "add_demo_page_view",
    "bump_demo_turn",
    "demo_period_days",
    "demo_session_detail",
    "end_demo_session",
    "list_demo_sessions",
    "start_demo_session",
    "demo_export_rows",
    "demo_funnel_daily",
    "demo_top_pages",
    "demo_traffic_summary",
    # chat events
    "CHAT_CATEGORIES",
    "CHAT_STATUSES",
    "chat_events_summary",
    "list_chat_events",
    "log_chat_event",
    "mark_chat_event",
    # followups
    "list_manual_call_followups",
    "record_manual_call_followup",
    # cli
    "main",
]

# ---- DB_PATH: property forwarding to the single owner ----------------------
# Reads and WRITES of `src.storage.DB_PATH` (test monkeypatching, booking.py
# runtime redirection) reach src.storage.connections.DB_PATH — one store; every
# domain module reads that same value at call time.
import sys as _sys
import types as _types


class _StorageFacadeModule(_types.ModuleType):
    @property
    def DB_PATH(self) -> Path:  # type: ignore[override]
        return connections.DB_PATH

    @DB_PATH.setter
    def DB_PATH(self, v) -> None:  # type: ignore[override]
        connections.DB_PATH = Path(v)


_sys.modules[__name__].__class__ = _StorageFacadeModule

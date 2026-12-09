"""Offline inbox state foundation; no WhatsApp adapter or dispatcher.

Identifiers supplied here must be proven by a future transport adapter. The
legacy chat-list observer must not use this module: display names and previews
are not stable identity. The canonical tenant-deletion workflow journals inbox
erasure for restore replay; this fixture foundation is not ready for real ingress.
"""
from __future__ import annotations

# Re-exported stdlib names: ``src.inbox_state.X`` was importable before the split.
import contextlib  # noqa: F401
import fcntl  # noqa: F401
import hashlib  # noqa: F401
import json  # noqa: F401
import os  # noqa: F401
import sqlite3  # noqa: F401
import stat  # noqa: F401
from pathlib import Path  # noqa: F401

# One responsibility per module; every name below is re-exported unchanged.
from src.inbox_state.schema import (  # noqa: F401
    IDENTITY_SCHEMA,
    SCHEMA,
    WITHDRAW_PENDING,
)
from src.inbox_state.guards import (  # noqa: F401
    _require_live_inbox,
    _required,
    published_faq_evidence,
)
from src.inbox_state.locks import (  # noqa: F401
    _conversation_lock,
    _scope_lock,
    tenant_lock,
)
from src.inbox_state.conversations import (  # noqa: F401
    _record_incoming_locked,
    _set_mode_locked,
    delete_tenant_inbox,
    get_conversation,
    record_incoming,
    set_mode,
)
from src.inbox_state.escalation import handoff  # noqa: F401
from src.inbox_state.outbox import (  # noqa: F401
    _queue_ai_locked,
    cancel_outbox,
    dispatch_fixture,
    dispatch_verified,
    dispatchable,
    queue_ai,
    queue_evidenced_ai,
    reconcile_unknown,
)
from src.inbox_state.meta import (  # noqa: F401
    SEEN_KEEP,
    get_meta,
    latest_seen,
    link_ticket,
    mark_seen,
    note_foreign_text,
    seen_ids,
    set_flag,
    upsert_meta,
)
from src.inbox_state.staff import (  # noqa: F401
    prior_staff_reply,
    queue_staff,
)

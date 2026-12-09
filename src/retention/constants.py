from __future__ import annotations

import re

POLICY_VERSION = "DATA-PRIV-2026-10-14"
CATEGORIES = ("call-audio", "call-transcript", "demo-transcript", "tenant-records")
FILE_CATEGORIES = {
    "call-audio": re.compile(r"^[A-Za-z0-9._-]{1,128}_(far|near)\.wav$"),
    "call-transcript": re.compile(r"^[A-Za-z0-9._-]{1,128}_turns\.jsonl$"),
}
TEXT_KEYS = frozenset({"user_text", "agent_text", "text", "transcript"})
DEMO_TEXT_EVENTS = ("user_turn", "agent_turn")
TENANT_TABLES = ("ticket_wa_intent_events", "ticket_wa_intents", "call_followup_events", "reservations", "tickets", "chat_events", "calls", "message_templates")  # urutan hapus
ACTIVE_TICKET = ("open", "escalated")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
DEFAULT_GUARD_S = 900  # file/baris <15 menit = mungkin panggilan aktif / sedang ditulis
MIN_GUARD_S = 300
_INBOX_TARGET = {"id": "inbox:tenant", "identity": {"key": "tenant-inbox"}, "fp": ["tenant-inbox", "v1"]}
_INBOX_AUTHORITY = object()
_INBOX_TABLES = frozenset({"inbox_tenant_tombstones", "inbox_conversations", "inbox_incoming",
                           "inbox_outbox", "inbox_handoff_issues", "inbox_handoff_events"})


RETENTION_POLICY_VERSION = "DATA-POLICY-2026-10-16"


CANONICAL_CP_MODULE = "src.control_plane.data_policy"


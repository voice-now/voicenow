"""PR-1: Generic ticket engine. Schema driven by profile (vertical).

Split layout (``src/parts/ticket/``), imported in this order:

  common    honorific name guard, tenant/call scope, unsaved result, relay
  slots     availability, search, create and update of typed tickets
  capture   NR-16 "record as-is": merge, length gate, business-hours gate
  escalate  NR-04 ask-for-staff and the per-call duplicate guard
  intent    HUM-03 deterministic caller-intent keyword detector

Every name the parts define is re-exported here unchanged, so
``from src.ticket import ...`` and ``dir()`` keep working unchanged.
"""
from __future__ import annotations

# common
from src.parts.ticket.common import (
    UNSAVED_INSTRUKSI,
    _HONORIFIK_ONLY,
    _call_id_of,
    _forward,
    _nama_honorifik,
    _tenant_of,
    _unsaved,
)

# slots
from src.parts.ticket.slots import check_availability, create_ticket, find_tickets, update_ticket

# capture
from src.parts.ticket.capture import (
    _CAPTURE_FIELDS,
    _CaptureTooLong,
    _merge_capture,
    capture_request,
    outside_hours_result,
)

# escalate
from src.parts.ticket.escalate import escalate, has_ticket_for_call

# intent
from src.parts.ticket.intent import (
    _GENERIC_INTENT,
    _GENERIC_INTENT_RE,
    _HUMAN_NEGATION_RE,
    _HUMAN_REQUEST_RE,
    _INFO_QUESTION_EXEMPT_RE,
    _INFO_QUESTION_RE,
    _INTENT_KEYWORDS,
    _INTENT_RE,
    detect_caller_intent,
)

__all__ = [
    "UNSAVED_INSTRUKSI",
    "_CAPTURE_FIELDS",
    "_CaptureTooLong",
    "_GENERIC_INTENT",
    "_GENERIC_INTENT_RE",
    "_HONORIFIK_ONLY",
    "_HUMAN_NEGATION_RE",
    "_HUMAN_REQUEST_RE",
    "_INFO_QUESTION_EXEMPT_RE",
    "_INFO_QUESTION_RE",
    "_INTENT_KEYWORDS",
    "_INTENT_RE",
    "_call_id_of",
    "_forward",
    "_merge_capture",
    "_nama_honorifik",
    "_tenant_of",
    "_unsaved",
    "capture_request",
    "check_availability",
    "create_ticket",
    "detect_caller_intent",
    "escalate",
    "find_tickets",
    "has_ticket_for_call",
    "outside_hours_result",
    "update_ticket",
]

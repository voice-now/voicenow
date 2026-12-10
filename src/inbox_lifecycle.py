"""Explicit ownership state machine for the Human Inbox.

The inbox speaks one vocabulary on every channel:

``ai_handling``
    The agent answers new customer messages. Nobody has taken over.
``needs_human``
    The agent handed the conversation off and no staff member owns it yet.
    ``handoff_reason`` explains why (out of scope, usage limit, customer asked,
    error).
``human``
    A staff member owns the conversation and the AI stays silent until it is
    handed back.
``closed``
    Nobody is expected to reply. A new customer message reopens the thread.

The module is pure: no database, no network, no FastAPI. ``src.inbox_wa``
persists the result and ``src.unified_server_inbox_routes`` exposes it.
"""

from __future__ import annotations

from typing import Final, Iterable, Mapping

STATE_AI_HANDLING: Final = "ai_handling"
STATE_NEEDS_HUMAN: Final = "needs_human"
STATE_HUMAN: Final = "human"
STATE_CLOSED: Final = "closed"

STATES: Final[tuple[str, ...]] = (
    STATE_AI_HANDLING,
    STATE_NEEDS_HUMAN,
    STATE_HUMAN,
    STATE_CLOSED,
)

#: States where the AI turn is over: nobody expects the graph engine to resume
#: this conversation on its own. ``needs_human`` is a handoff (the agent gave
#: the thread to the team), ``human`` is a staff takeover, and ``closed`` is a
#: finished thread. Pending ``wait``/timeout timers must be cancelled when a
#: conversation enters one of these, or a graph could talk over a human; the
#: official close path (``inbox_wa_transitions.set_state``) is where that
#: cancellation happens. ``ai_handling`` is the only non-terminal state.
TERMINAL_STATES: Final[tuple[str, ...]] = (
    STATE_NEEDS_HUMAN,
    STATE_HUMAN,
    STATE_CLOSED,
)

# UI / API actions; the target state is derived, never supplied by the action.
ACTION_HANDOFF: Final = "handoff"
ACTION_TAKE_OVER: Final = "take_over"
ACTION_ASSIGN: Final = "assign"
ACTION_RETURN_TO_AI: Final = "return_to_ai"
ACTION_CLOSE: Final = "close"
ACTION_REOPEN: Final = "reopen"

ACTIONS: Final[tuple[str, ...]] = (
    ACTION_HANDOFF,
    ACTION_TAKE_OVER,
    ACTION_ASSIGN,
    ACTION_RETURN_TO_AI,
    ACTION_CLOSE,
    ACTION_REOPEN,
)

_TRANSITIONS: Mapping[tuple[str, str], str] = {
    (STATE_AI_HANDLING, ACTION_HANDOFF): STATE_NEEDS_HUMAN,
    (STATE_AI_HANDLING, ACTION_TAKE_OVER): STATE_HUMAN,
    (STATE_AI_HANDLING, ACTION_ASSIGN): STATE_HUMAN,
    (STATE_AI_HANDLING, ACTION_CLOSE): STATE_CLOSED,
    (STATE_NEEDS_HUMAN, ACTION_HANDOFF): STATE_NEEDS_HUMAN,
    (STATE_NEEDS_HUMAN, ACTION_TAKE_OVER): STATE_HUMAN,
    (STATE_NEEDS_HUMAN, ACTION_ASSIGN): STATE_HUMAN,
    (STATE_NEEDS_HUMAN, ACTION_RETURN_TO_AI): STATE_AI_HANDLING,
    (STATE_NEEDS_HUMAN, ACTION_CLOSE): STATE_CLOSED,
    (STATE_HUMAN, ACTION_TAKE_OVER): STATE_HUMAN,
    (STATE_HUMAN, ACTION_ASSIGN): STATE_HUMAN,
    (STATE_HUMAN, ACTION_RETURN_TO_AI): STATE_AI_HANDLING,
    (STATE_HUMAN, ACTION_CLOSE): STATE_CLOSED,
    (STATE_CLOSED, ACTION_REOPEN): STATE_AI_HANDLING,
}

# API callers send a target state; the machine maps it to the canonical action.
_TARGET_ACTIONS: Mapping[str, str] = {
    STATE_AI_HANDLING: ACTION_RETURN_TO_AI,
    STATE_NEEDS_HUMAN: ACTION_HANDOFF,
    STATE_HUMAN: ACTION_TAKE_OVER,
    STATE_CLOSED: ACTION_CLOSE,
}

HANDOFF_OUT_OF_SCOPE: Final = "out_of_scope"
HANDOFF_USAGE_LIMIT: Final = "usage_limit"
HANDOFF_CUSTOMER_ASKED: Final = "customer_asked"
HANDOFF_ERROR: Final = "error"

HANDOFF_CATEGORIES: Final[tuple[str, ...]] = (
    HANDOFF_OUT_OF_SCOPE,
    HANDOFF_USAGE_LIMIT,
    HANDOFF_CUSTOMER_ASKED,
    HANDOFF_ERROR,
)

# Every reason the shared runtime can persist, grouped into the four labels the
# Inbox shows. Unknown reasons are operational failures, not a fifth category.
_REASON_CATEGORY: Mapping[str, str] = {
    # The answer was not in scope / not safe to send.
    "ai_no_answer": HANDOFF_OUT_OF_SCOPE,
    "no_answer": HANDOFF_OUT_OF_SCOPE,
    "knowledge_unavailable": HANDOFF_OUT_OF_SCOPE,
    "published_voice_knowledge_unavailable": HANDOFF_OUT_OF_SCOPE,
    "context_unresolved": HANDOFF_OUT_OF_SCOPE,
    "unsupported_media": HANDOFF_OUT_OF_SCOPE,
    "media_received": HANDOFF_OUT_OF_SCOPE,
    "ai_unavailable": HANDOFF_OUT_OF_SCOPE,
    # Usage / concurrency guard stopped the AI.
    "ai_paused_usage_limit": HANDOFF_USAGE_LIMIT,
    "ai_paused_quota": HANDOFF_USAGE_LIMIT,
    "usage_limit": HANDOFF_USAGE_LIMIT,
    "concurrency_cap": HANDOFF_USAGE_LIMIT,
    "ledger_unavailable": HANDOFF_USAGE_LIMIT,
    # The customer asked for a person, or staff already promised a follow-up.
    "human_requested": HANDOFF_CUSTOMER_ASKED,
    "customer_requested": HANDOFF_CUSTOMER_ASKED,
    "customer_asked": HANDOFF_CUSTOMER_ASKED,
    "staff_promise": HANDOFF_CUSTOMER_ASKED,
    "manual_request": HANDOFF_CUSTOMER_ASKED,
    # Everything else is a transport / identity / store failure.
}


class InvalidTransition(ValueError):
    """The requested action is not valid from the current state."""


def is_state(value: object) -> bool:
    return isinstance(value, str) and value in STATES


def is_terminal_state(value: object) -> bool:
    """True when the AI must not resume this conversation by itself."""
    return isinstance(value, str) and value in TERMINAL_STATES


def state_for_mode(mode: str | None, handoff_reason: str | None = None) -> str:
    """Best-effort mapping for rows written before the ``state`` column existed."""
    if mode == "ai":
        return STATE_AI_HANDLING
    return STATE_NEEDS_HUMAN if handoff_reason else STATE_HUMAN


def derive_state(
    *,
    mode: str | None,
    handoff_reason: str | None = None,
    assignee_id: str | None = None,
    closed_at: object | None = None,
    stored: str | None = None,
) -> str:
    """Canonical state for a thread row.

    A stored ``state`` wins (it is the explicit machine); legacy rows without
    one are derived from ``mode`` + handoff evidence, and a ``closed_at`` marker
    always means closed.
    """
    if closed_at:
        return STATE_CLOSED
    if is_state(stored):
        return str(stored)
    if mode == "ai":
        return STATE_AI_HANDLING
    if handoff_reason and not assignee_id:
        return STATE_NEEDS_HUMAN
    return STATE_HUMAN


def action_for_state(target: str) -> str:
    """Canonical action for a requested target state (API shorthand)."""
    action = _TARGET_ACTIONS.get(str(target))
    if action is None:
        raise InvalidTransition(f"unknown state: {target}")
    return action


def transition(current: str, action: str, *, opted_out: bool = False) -> str:
    """Validate one ownership transition and return the next state.

    ``opted_out`` locks the thread away from the AI: a customer STOP can never
    be reversed by staff handing the conversation back.
    """
    if not is_state(current):
        raise InvalidTransition(f"unknown current state: {current}")
    if action not in ACTIONS:
        raise InvalidTransition(f"unknown action: {action}")
    if action in (ACTION_RETURN_TO_AI, ACTION_REOPEN) and opted_out:
        raise InvalidTransition("the customer opted out; the AI cannot resume")
    next_state = _TRANSITIONS.get((current, action))
    if next_state is None:
        raise InvalidTransition(f"{action} is not allowed from {current}")
    return next_state


def next_assignee(
    action: str,
    *,
    current: str | None,
    actor: str | None,
) -> str | None:
    """Assignee after an action. Taking over / assigning always names the actor."""
    if action in (ACTION_TAKE_OVER, ACTION_ASSIGN):
        return actor or current
    if action in (ACTION_HANDOFF, ACTION_RETURN_TO_AI, ACTION_REOPEN):
        return None
    return current


def should_clear_handoff(action: str) -> bool:
    """Only handing back to the AI erases the recorded reason."""
    return action in (ACTION_RETURN_TO_AI, ACTION_REOPEN)


def handoff_category(reason: str | None) -> str:
    """One of the four labels the Inbox shows for a handoff reason."""
    if not reason:
        return HANDOFF_ERROR
    return _REASON_CATEGORY.get(str(reason), HANDOFF_ERROR)


def normalize_state(value: object, fallback: str = STATE_AI_HANDLING) -> str:
    return str(value) if is_state(value) else fallback


def merge_channels(channels: Iterable[str]) -> tuple[str, ...]:
    """Stable channel order for API responses and the filter bar."""
    order = ("webchat", "whatsapp", "messenger", "instagram", "tiktok")
    present = {str(c) for c in channels if c}
    return tuple(channel for channel in order if channel in present)


__all__ = [
    "ACTIONS",
    "ACTION_ASSIGN",
    "ACTION_CLOSE",
    "ACTION_HANDOFF",
    "ACTION_REOPEN",
    "ACTION_RETURN_TO_AI",
    "ACTION_TAKE_OVER",
    "HANDOFF_CATEGORIES",
    "HANDOFF_CUSTOMER_ASKED",
    "HANDOFF_ERROR",
    "HANDOFF_OUT_OF_SCOPE",
    "HANDOFF_USAGE_LIMIT",
    "InvalidTransition",
    "STATES",
    "STATE_AI_HANDLING",
    "STATE_CLOSED",
    "STATE_HUMAN",
    "STATE_NEEDS_HUMAN",
    "TERMINAL_STATES",
    "action_for_state",
    "derive_state",
    "handoff_category",
    "is_state",
    "is_terminal_state",
    "merge_channels",
    "next_assignee",
    "normalize_state",
    "should_clear_handoff",
    "state_for_mode",
    "transition",
]

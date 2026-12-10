"""Human handoff: pending request inspection and guarded resume.

The node itself calls :func:`langgraph.types.interrupt` (see ``compile``).
This module is the caller's side of that contract:

* :func:`pending_handoff` returns the request a stopped conversation waits on.
* :func:`resume_handoff` accepts ``{"decision": "accept" | "close", "note": ...}``.
  The first resume runs the graph; resuming again with the *same* decision is a
  no-op that returns the finished state (no duplicated side effects), and a
  *different* decision is rejected with a plain message. LangGraph itself
  ignores a resume command on a finished thread, so the guard is explicit here.
"""
from __future__ import annotations

from typing import Any, Mapping

from langgraph.types import Command

from .timers import cancel_conversation
from .validate import HANDOFF_DECISIONS


class HandoffError(RuntimeError):
    """The thread is not waiting for a handoff decision."""


class HandoffDecisionError(HandoffError):
    """A different decision was already recorded for this handoff."""


def normalize_resume(decision: Any, note: str | None = None) -> dict[str, str]:
    """Validate the public resume input; messages are plain on purpose."""
    raw = decision
    if isinstance(decision, Mapping):
        value = str(decision.get("decision") or "").strip().lower()
        raw_note = decision.get("note") if note is None else note
        if raw_note is None:
            raw_note = ""
        if not isinstance(raw_note, str):
            raise HandoffError("The handoff note must be text.")
    else:
        value = str(decision or "").strip().lower()
        raw_note = note if note is not None else ""
        if not isinstance(raw_note, str):
            raise HandoffError("The handoff note must be text.")
    if value not in HANDOFF_DECISIONS:
        raise HandoffError(
            'The handoff decision must be "accept" or "close"; '
            f"got {raw!r}."
        )
    return {"decision": value, "note": raw_note[:1000]}


def _pending_task(graph: Any, config: dict[str, Any]) -> Any | None:
    snapshot = graph.get_state(config)
    for task in snapshot.tasks or ():
        if getattr(task, "interrupts", ()):
            return task
    return None


def pending_handoff(graph: Any, config: dict[str, Any]) -> dict[str, Any] | None:
    """The interrupt request waiting for a human, or ``None``."""
    task = _pending_task(graph, config)
    if task is None:
        return None
    interrupt = task.interrupts[0]
    value = getattr(interrupt, "value", None)
    return dict(value) if isinstance(value, Mapping) else {"value": value}


def _last_decision(values: Mapping[str, Any]) -> dict[str, Any] | None:
    record = values.get("handoff_decision")
    if isinstance(record, Mapping) and record.get("decision"):
        return dict(record)
    handoffs = values.get("handoffs")
    if isinstance(handoffs, Mapping) and handoffs:
        # Document order is insertion order: the last resumed node wins.
        last = list(handoffs.values())[-1]
        if isinstance(last, Mapping) and last.get("decision"):
            return dict(last)
    return None


def resume_handoff(
    graph: Any,
    config: dict[str, Any],
    decision: Any,
    note: str | None = None,
) -> dict[str, Any]:
    """Resume a stopped conversation and return the resulting state values.

    Raises :class:`HandoffError` when nothing is waiting, and
    :class:`HandoffDecisionError` when a different decision was already
    accepted. Repeating the same decision returns the settled state unchanged.
    """
    normalized = normalize_resume(decision, note)
    snapshot = graph.get_state(config)
    values = dict(snapshot.values or {})
    task = _pending_task(graph, config)

    if task is None:
        previous = _last_decision(values)
        if previous is None:
            raise HandoffError("This conversation is not waiting for a handoff decision.")
        if previous.get("decision") != normalized["decision"]:
            raise HandoffDecisionError(
                f"This conversation was already resumed with decision "
                f"{previous.get('decision')!r}; it cannot be changed to "
                f"{normalized['decision']!r}."
            )
        # Same decision twice: no new run, no duplicated side effects.
        return values

    request = pending_handoff(graph, config) or {}
    node_id = str(request.get("node_id") or getattr(task, "name", "") or "")
    handoffs = values.get("handoffs")
    previous = handoffs.get(node_id) if isinstance(handoffs, Mapping) else None
    if isinstance(previous, Mapping) and previous.get("decision") != normalized["decision"]:
        raise HandoffDecisionError(
            f"This conversation was already resumed with decision "
            f"{previous.get('decision')!r}; it cannot be changed to "
            f"{normalized['decision']!r}."
        )

    result = graph.invoke(Command(resume=normalized), config, durability="sync")
    if normalized["decision"] == "close":
        # A human closed the handoff: the conversation is over, so no pending
        # timer may resume it again.
        conversation_id = str(
            values.get("conversation_id")
            or (config.get("configurable") or {}).get("thread_id")
            or ""
        )
        tenant_id = str(values.get("tenant_id") or "")
        if tenant_id:
            cancel_conversation(conversation_id, tenant_id=tenant_id)
        else:
            cancel_conversation(conversation_id)
    return dict(result or {})


__all__ = [
    "HandoffDecisionError",
    "HandoffError",
    "normalize_resume",
    "pending_handoff",
    "resume_handoff",
]

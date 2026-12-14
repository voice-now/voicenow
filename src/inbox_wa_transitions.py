"""Ownership, handoff and opt-out transitions (dulu di :mod:`src.inbox_wa`)."""

from __future__ import annotations

import logging
from typing import Any

import src.inbox_wa as _pkg  # late-bound: callers patch these names on the package

from src import inbox_lifecycle as lifecycle
from src.inbox_wa_errors import InboxError
from src.inbox_wa_schema import CHANNEL
from src.inbox_wa_store import _actor_uuid, jsonb, literal, tenant_uuid

_log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Mode AI ↔ manusia, handoff, opt-out
# ---------------------------------------------------------------------------


def set_mode(
    tenant_id: str,
    conversation: str,
    mode: str,
    *,
    actor_id: str | None = None,
    reason: str | None = None,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Legacy handler switch: ``human`` takes over, ``ai`` hands back."""
    if mode not in ("ai", "human"):
        raise InboxError("unknown mode")
    try:
        return _pkg.set_state(
            tenant_id,
            conversation,
            lifecycle.STATE_HUMAN if mode == "human" else lifecycle.STATE_AI_HANDLING,
            actor_id=actor_id,
            reason=reason,
            channel=channel,
        )
    except lifecycle.InvalidTransition as exc:
        raise InboxError(str(exc)) from exc


def handoff(
    tenant_id: str,
    conversation: str,
    reason: str,
    *,
    actor_id: str | None = None,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Move a conversation to ``needs_human`` with the reason the agent gave."""
    return _pkg.set_state(
        tenant_id,
        conversation,
        lifecycle.STATE_NEEDS_HUMAN,
        actor_id=actor_id,
        reason=reason,
        channel=channel,
    )


def set_state(
    tenant_id: str,
    conversation: str,
    target_state: str,
    *,
    actor_id: str | None = None,
    reason: str | None = None,
    channel: str | None = None,
    assignee_id: str | None = None,
    expected_generation: int | None = None,
) -> dict[str, Any]:
    """Run one validated ownership transition and persist it.

    ``channel`` may be omitted: the thread is resolved across channels first so
    the Inbox does not need to know which one a row came from.
    """
    if not lifecycle.is_state(target_state):
        raise InboxError("unknown state")
    tid = tenant_uuid(tenant_id)
    current = _pkg.thread(tid, conversation, channel=channel) if channel else _pkg.thread_any(tid, conversation)
    if not current:
        raise InboxError("thread not found")
    resolved_channel = str(current.get("channel") or channel or CHANNEL)
    current_state = lifecycle.derive_state(
        mode=current.get("mode"),
        handoff_reason=current.get("handoff_reason"),
        assignee_id=current.get("assignee_id"),
        closed_at=current.get("closed_at"),
        stored=current.get("state"),
    )
    action = lifecycle.action_for_state(target_state)
    if current_state == lifecycle.STATE_CLOSED and target_state == lifecycle.STATE_AI_HANDLING:
        action = lifecycle.ACTION_REOPEN
    next_state = lifecycle.transition(
        current_state, action, opted_out=bool(current.get("opted_out"))
    )
    owner = assignee_id if assignee_id else lifecycle.next_assignee(
        action, current=str(current.get("assignee_id") or "") or None, actor=actor_id
    )
    owner = _actor_uuid(owner)
    if next_state == lifecycle.STATE_AI_HANDLING:
        owner = None

    if next_state == lifecycle.STATE_CLOSED:
        waiting_expr = "NULL"
    elif action in (lifecycle.ACTION_RETURN_TO_AI, lifecycle.ACTION_REOPEN):
        waiting_expr = "coalesce(t.last_inbound_at, now())"
    else:
        waiting_expr = "now()"
    if next_state == lifecycle.STATE_NEEDS_HUMAN:
        handoff_expr = f"coalesce({literal(reason)}, t.handoff_reason, 'handoff')"
        last_handoff_expr = "now()"
    elif lifecycle.should_clear_handoff(action):
        handoff_expr = "NULL"
        last_handoff_expr = "t.last_handoff_at"
    else:
        handoff_expr = "t.handoff_reason"
        last_handoff_expr = "t.last_handoff_at"
    closed_expr = "now()" if next_state == lifecycle.STATE_CLOSED else "NULL"
    generation_guard = (
        f"AND t.generation={int(expected_generation)}"
        if expected_generation is not None
        else ""
    )
    mode = "ai" if next_state == lifecycle.STATE_AI_HANDLING else "human"
    row = _pkg._json(
        f"""WITH updated AS (
        UPDATE public.inbox_threads AS t
        SET mode={literal(mode)}, state={literal(next_state)},
            assignee_id={("'" + owner + "'::uuid") if owner else 'NULL'},
            waiting_since={waiting_expr},
            handoff_reason={handoff_expr},
            last_handoff_at={last_handoff_expr},
            closed_at={closed_expr},
            generation=t.generation+1,
            updated_at=now()
        WHERE t.tenant_id='{tid}' AND t.channel={literal(resolved_channel)}
          AND t.conversation_id={literal(conversation)} {generation_guard}
        RETURNING conversation_id,channel,mode,state,generation,ai_disabled,opted_out,
                  handoff_reason,assignee_id,waiting_since,closed_at,last_handoff_at,
                  last_message_at,last_inbound_at,updated_at)
        SELECT coalesce(to_jsonb(updated)::text,'null') FROM updated""",
        None,
    )
    if not isinstance(row, dict):
        raise InboxError("thread not found, stale generation, or the customer opted out")
    if lifecycle.is_terminal_state(next_state):
        # Production close path (run 2c4): the AI is no longer driving this
        # conversation, so a durable wait/timeout timer must not resume it
        # later and talk over a human. The caller knows the tenant, so the
        # cancel is tenant-scoped: another business reusing the same
        # conversation id keeps its own timer. The helper is a no-op when
        # nothing is pending and never raises into the state change.
        from src.flow.graph.timers import cancel_conversation

        cancel_conversation(conversation, tenant_id=tid)
    if next_state == lifecycle.STATE_CLOSED:
        # Run 2c5: a closed conversation is a terminal handoff decision, so a
        # graph pausing at a handoff must not carry an interrupted checkpoint
        # forever. The helper resolves the tenant, the conversation id and the
        # flow from the stored record, resumes only a real pending handoff and
        # is a no-op for a conversation with none. A broken store or graph must
        # never undo a state change that is already committed.
        try:
            from src.flow.graph.close import close_pending_handoff

            close_pending_handoff(conversation, tenant_id=tid)
        except Exception as exc:  # noqa: BLE001 - the state change is already committed
            _log.warning(
                "flow graph close finalization failed (%s)", type(exc).__name__
            )
    try:
        _pkg.record_outbound(
            tid,
            conversation=conversation,
            text="",
            sender="system",
            idempotency_key=f"state:{next_state}:{row.get('generation')}",
            status="blocked",
            provider_error=reason,
            actor_id=actor_id,
            channel=resolved_channel,
        )
    except Exception:  # noqa: BLE001 — the state change is already committed
        pass
    return row


def assign(
    tenant_id: str,
    conversation: str,
    staff_id: str,
    *,
    actor_id: str | None = None,
    channel: str | None = None,
    expected_generation: int | None = None,
) -> dict[str, Any]:
    """Assign a conversation to a staff member (state becomes ``human``)."""
    owner = _actor_uuid(staff_id)
    if not owner:
        raise InboxError("assignee must be a staff id")
    return _pkg.set_state(
        tenant_id,
        conversation,
        lifecycle.STATE_HUMAN,
        actor_id=actor_id or owner,
        assignee_id=owner,
        channel=channel,
        expected_generation=expected_generation,
    )


def hand_back(
    tenant_id: str,
    conversation: str,
    *,
    actor_id: str | None = None,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Hand a conversation back to the AI (rejected when the customer opted out)."""
    return _pkg.set_state(
        tenant_id,
        conversation,
        lifecycle.STATE_AI_HANDLING,
        actor_id=actor_id,
        channel=channel,
    )


def set_ai_disabled(
    tenant_id: str,
    conversation: str,
    disabled: bool,
    *,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Saklar "AI tidak membalas" per percakapan; staf tetap bisa membalas."""
    tid = tenant_uuid(tenant_id)
    row = _pkg._json(
        f"""WITH updated AS (
        UPDATE public.inbox_threads AS t SET ai_disabled={str(bool(disabled)).lower()}, updated_at=now()
        WHERE t.tenant_id='{tid}' AND t.channel={literal(channel)}
          AND t.conversation_id={literal(conversation)}
        RETURNING conversation_id,ai_disabled)
        SELECT coalesce(to_jsonb(updated)::text,'null') FROM updated""",
        None,
    )
    if not isinstance(row, dict):
        raise InboxError("thread not found")
    return row


def pending_threads(tenant_id: str, *, limit: int = 50, channel: str = CHANNEL) -> list[dict[str, Any]]:
    """Thread yang menunggu staf (mode human / opt-out / handoff) untuk panel owner."""
    tid = tenant_uuid(tenant_id)
    size = max(1, min(int(limit), 200))
    rows = _pkg._json(
        f"""SELECT coalesce(jsonb_agg(row_to_json(q) ORDER BY q.last_message_at DESC NULLS LAST),'[]'::jsonb)
        FROM (SELECT conversation_id,mode,generation,opted_out,handoff_reason,last_message_at
              FROM public.inbox_threads
              WHERE tenant_id='{tid}' AND channel={literal(channel)}
                AND (mode='human' OR opted_out OR handoff_reason IS NOT NULL)
              ORDER BY last_message_at DESC NULLS LAST LIMIT {size}) q""",
        [],
    )
    return rows if isinstance(rows, list) else []


def set_lead_tag(
    tenant_id: str,
    conversation: str,
    tag: str | None,
    *,
    context: dict[str, Any] | None = None,
    channel: str | None = None,
    actor_id: str | None = None,
    only_if_unset: bool = False,
) -> dict[str, Any] | None:
    """Persist one Sales Lite tag (and merge the evidence that justifies it).

    ``only_if_unset`` is the automatic path: the classifier may fill a tag the
    conversation does not have yet, but it can never replace a human decision
    (``qualified``) or a previous triage result. A missing thread raises
    :class:`InboxError` unless the call was the conditional auto-tag one, which
    simply reports "nothing written" with ``None``.
    """
    from src import lead_triage

    try:
        normalized = lead_triage.normalize_lead_tag(tag)
    except ValueError as exc:
        raise InboxError("unknown lead tag") from exc
    tid = tenant_uuid(tenant_id)
    resolved = str(channel or "").strip()
    if not resolved:
        current = _pkg.thread_any(tid, conversation)
        if not current:
            raise InboxError("thread not found")
        resolved = str(current.get("channel") or CHANNEL)
    evidence = dict(context or {})
    if normalized is None and not evidence:
        context_expr = "'{}'::jsonb"
    else:
        context_expr = f"coalesce(t.lead_context,'{{}}'::jsonb) || {jsonb(evidence)}"
    guard = "AND t.lead_tag IS NULL" if only_if_unset else ""
    row = _pkg._json(
        f"""WITH updated AS (
        UPDATE public.inbox_threads AS t
        SET lead_tag={literal(normalized)}, lead_context={context_expr}, updated_at=now()
        WHERE t.tenant_id='{tid}' AND t.channel={literal(resolved)}
          AND t.conversation_id={literal(conversation)} {guard}
        RETURNING conversation_id,channel,lead_tag,lead_context,updated_at)
        SELECT coalesce(to_jsonb(updated)::text,'null') FROM updated""",
        None,
    )
    if not isinstance(row, dict):
        if only_if_unset:
            return None
        raise InboxError("thread not found")
    return row

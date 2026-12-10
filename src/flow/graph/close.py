"""Finalize a paused handoff when the Human Inbox closes the conversation.

A graph that stopped at a ``handoff`` node keeps an interrupted checkpoint
until a decision arrives. Staff taking the conversation over is *not* a
decision (the AI stays silent), but closing the thread is: the team is done and
the conversation is over, so the checkpoint must not stay interrupted forever.
Run 2c5 wires that finalization into the official close path
(``inbox_wa_transitions.set_state`` -> ``closed``).

Everything comes from the stored conversation record: the tenant, the
conversation id and the flow document. The resume is the same guarded
:func:`src.flow.graph.handoff.resume_handoff` the handoff proof uses, with the
``close`` decision, so repeating it is a no-op and a conversation nobody is
waiting on is a no-op too. A paused ``wait`` is a timer lane, not a human
decision, and is never resumed here.
"""
from __future__ import annotations

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from .binding import CONFIG_COLUMN, Query, conversation_record
from .checkpoints import checkpointer as default_checkpointer
from .compile import compile_graph
from .handoff import pending_handoff, resume_handoff
from .identity import require_identity, thread_config
from .session import _deterministic_llm, stored_graph
from .timers import WAIT_KIND

#: The decision closing a conversation records on the pending handoff.
CLOSE_DECISION = "close"


def _no_timer(request: dict[str, Any]) -> None:
    """A closing turn must not schedule a timer.

    ``compile_graph`` requires a timer callable when the document declares one.
    The close lane routes straight to the handoff's terminal node, and the
    conversation is ending anyway, so a scheduling request is dropped rather
    than written into a store the close path is about to clear.
    """
    return None


def close_pending_handoff(
    conversation_id: str,
    *,
    tenant_id: str | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    query: Query | None = None,
) -> dict[str, Any] | None:
    """Resume a pending handoff with ``close``; ``None`` when nothing is pending.

    ``tenant_id`` scopes the record lookup when the caller has it (the close
    path always does); the identity used for the thread comes from the record,
    never from the caller. Returns a small JSON-shaped report when a handoff was
    resumed, and ``None`` for an unknown conversation, a tenant with no graph, a
    finished thread or a paused ``wait``.
    """
    record = conversation_record(conversation_id, tenant_id=tenant_id, query=query)
    if record is None:
        return None
    config_document = record.get(CONFIG_COLUMN)
    flow = stored_graph(config_document if isinstance(config_document, dict) else None)
    if flow is None:
        return None
    tenant, conversation = require_identity(
        tenant_id=record.get("tenant_id"),
        conversation_id=record.get("conversation_id") or conversation_id,
    )
    saver = checkpointer if checkpointer is not None else default_checkpointer()
    graph = compile_graph(
        flow,
        llm=_deterministic_llm,
        checkpointer=saver,
        timer=_no_timer,
    )
    config = thread_config(tenant, conversation)
    request = pending_handoff(graph, config)
    if request is None:
        return None
    if request.get("kind") == WAIT_KIND:
        return None
    state = resume_handoff(graph, config, {"decision": CLOSE_DECISION})
    return {
        "tenant_id": tenant,
        "conversation_id": conversation,
        "decision": CLOSE_DECISION,
        "node_id": state.get("node_id"),
        "outcome": state.get("outcome"),
    }


__all__ = ["CLOSE_DECISION", "close_pending_handoff"]

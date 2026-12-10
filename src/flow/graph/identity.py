"""Conversation identity for the graph engine (run 2c5).

Every entry point that starts or continues a graph turn supplies the
``(tenant_id, conversation_id)`` pair it read from the stored conversation
record. This module owns the two things every call site must agree on:

:func:`require_identity`
    Refuses a missing or empty value by naming the field, so a turn cannot fall
    back to a default thread. The check is here - not inside ``compile_graph`` -
    because a compiled graph is shared by many conversations; the identity is
    per turn.

:func:`thread_id` / :func:`thread_config`
    The one place the checkpoint thread key is composed. A checkpoint store is
    shared, and two businesses may use the same customer-facing conversation
    id, so the tenant is part of the key: ``f"{tenant_id}:{conversation_id}"``.
    The bare conversation id survives only for a timer row written before run
    2c4 whose tenant was never backfilled (the read-only legacy scope); every
    turn path validates identity first, so an engine turn can never create one.
"""
from __future__ import annotations

from typing import Any


def _field(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} is required to run a graph turn")
    return value.strip()


def require_identity(
    *, tenant_id: Any, conversation_id: Any
) -> tuple[str, str]:
    """``(tenant_id, conversation_id)`` for one turn, or ``ValueError``.

    Both values come from the stored conversation record - never from a request
    body or a header a client can set. The message names the missing field so a
    broken call site is obvious in a log line.
    """
    tenant = _field("tenant_id", tenant_id)
    conversation = _field("conversation_id", conversation_id)
    return tenant, conversation


def thread_id(tenant_id: Any, conversation_id: Any) -> str:
    """The checkpoint thread of one tenant's conversation.

    A checkpoint store is shared, and two businesses may use the same
    customer-facing conversation id, so the tenant is part of the thread key
    exactly as it is part of the timer key. The empty legacy scope keeps the
    bare conversation id so checkpoints written before run 2c4 still resume;
    new turns validate identity first and always get the scoped form.
    """
    conversation = str(conversation_id or "")
    tenant = str(tenant_id or "")
    return f"{tenant}:{conversation}" if tenant else conversation


def thread_config(tenant_id: Any, conversation_id: Any) -> dict[str, Any]:
    """The LangGraph config for one identity (one thread_id composition)."""
    return {"configurable": {"thread_id": thread_id(tenant_id, conversation_id)}}


__all__ = ["require_identity", "thread_config", "thread_id"]

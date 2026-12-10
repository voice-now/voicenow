"""Bind a conversation to the flow document the graph engine runs (run 2c3).

The production record of a conversation is ``inbox_threads``: one row per
``(tenant_id, channel, conversation_id)`` whose ``tenant_id`` is how every
entry point resolves the business that owns the conversation. The engine then
reads the tenant's published ``agent_config`` (``flow_graph``) when it starts a
conversation - :func:`src.flow.graph.session.stored_graph` over that column is
the same lookup this module does.

The timer tick resolves the document the same way, per conversation, so a
scheduled ``wait``/``ask`` timeout fires the graph the conversation actually
started. Since run 2c4 the lookup is tenant-scoped: a timer row carries the
tenant that scheduled it, and the resolver reads *that* tenant's record even
when another business uses the same customer-facing conversation id. A caller
with no tenant (a legacy row, a debug tool) can still ask by conversation id
alone and gets the newest matching record; the tick never does that for a
scoped row. ``--flow`` stays as a debug override that bypasses this resolver.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from .session import stored_graph

#: The stored conversation record: one row per tenant/channel/conversation.
CONVERSATION_TABLE = "inbox_threads"

#: The tenant column the engine reads when it starts a conversation.
CONFIG_COLUMN = "agent_config"

#: A SQL runner with ``psql_service``'s contract: SQL in, row payload out.
Query = Callable[[str], str]


def _literal(value: str) -> str:
    """A psql-safe string literal (hex, so no escaping/encoding surprises)."""
    return f"convert_from(decode('{str(value).encode().hex()}','hex'),'UTF8')"


def _query(sql: str) -> str:
    from src.control_plane import db

    return db.psql_service(sql)


def conversation_record(
    conversation_id: str,
    *,
    tenant_id: str | None = None,
    query: Query | None = None,
) -> dict[str, Any] | None:
    """The stored conversation row that carries ``tenant_id`` and the config.

    Returns ``None`` when the conversation is unknown. With ``tenant_id`` the
    row must belong to exactly that tenant (the run-2c4 timer key); without it
    the newest thread wins, which is the legacy/debug lookup and can pick the
    wrong tenant when two businesses share a conversation id.
    """
    if not isinstance(conversation_id, str) or not conversation_id:
        return None
    tenant_filter = ""
    if tenant_id is not None:
        if not isinstance(tenant_id, str) or not tenant_id:
            return None
        tenant_filter = f" AND i.tenant_id = {_literal(tenant_id)}::uuid"
    sql = (
        "SELECT coalesce(to_jsonb(q)::text,'null') FROM ("
        " SELECT i.tenant_id, i.conversation_id, i.channel, t.agent_config"
        f" FROM public.{CONVERSATION_TABLE} i"
        " JOIN public.tenants t ON t.id = i.tenant_id"
        f" WHERE i.conversation_id = {_literal(conversation_id)}"
        f"{tenant_filter}"
        " ORDER BY i.last_message_at DESC NULLS LAST"
        " LIMIT 1) q"
    )
    raw = str((query or _query)(sql) or "").strip()
    if not raw or raw == "null":
        return None
    try:
        record = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return record if isinstance(record, dict) else None


def flow_for_conversation(
    conversation_id: str,
    *,
    tenant_id: str | None = None,
    query: Query | None = None,
) -> dict[str, Any] | None:
    """The version-2 graph stored on the conversation's tenant, or ``None``."""
    record = conversation_record(conversation_id, tenant_id=tenant_id, query=query)
    if record is None:
        return None
    config = record.get(CONFIG_COLUMN)
    return stored_graph(config if isinstance(config, dict) else None)


def tenants_for_conversation(
    conversation_id: str, *, query: Query | None = None
) -> list[str]:
    """Every tenant that owns a thread with this conversation id, sorted.

    The timer-store migration uses this to decide whether a row's tenant can be
    resolved: exactly one tenant is a fact, two or more is an ambiguity the
    migration reports instead of guessing, and none is an unknown row.
    """
    if not isinstance(conversation_id, str) or not conversation_id:
        return []
    sql = (
        "SELECT coalesce(jsonb_agg(DISTINCT q.tenant_id ORDER BY q.tenant_id),'[]'::jsonb)"
        f" FROM (SELECT i.tenant_id::text AS tenant_id FROM public.{CONVERSATION_TABLE} i"
        f" WHERE i.conversation_id = {_literal(conversation_id)}) q"
    )
    raw = str((query or _query)(sql) or "").strip()
    if not raw:
        return []
    try:
        rows = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(rows, list):
        return []
    return [str(row) for row in rows if isinstance(row, str) and row]


__all__ = [
    "CONFIG_COLUMN",
    "CONVERSATION_TABLE",
    "Query",
    "conversation_record",
    "flow_for_conversation",
    "tenants_for_conversation",
]

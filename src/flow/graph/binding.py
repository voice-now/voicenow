"""Bind a conversation to the flow document the graph engine runs (run 2c3).

The production record of a conversation is ``inbox_threads``: one row per
``(tenant_id, channel, conversation_id)`` whose ``tenant_id`` is how every
entry point resolves the business that owns the conversation. The engine then
reads the tenant's published ``agent_config`` (``flow_graph``) when it starts a
conversation - :func:`src.flow.graph.session.stored_graph` over that column is
the same lookup this module does.

The timer tick resolves the document the same way, per conversation, so a
scheduled ``wait``/``ask`` timeout fires the graph the conversation actually
started. ``--flow`` stays as a debug override that bypasses this resolver.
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
    conversation_id: str, *, query: Query | None = None
) -> dict[str, Any] | None:
    """The stored conversation row that carries ``tenant_id`` and the config.

    Returns ``None`` when the conversation is unknown. The newest thread wins
    when two channels reused the id, because the timer row itself only carries
    the conversation id (run-2c2 storage contract).
    """
    if not isinstance(conversation_id, str) or not conversation_id:
        return None
    sql = (
        "SELECT coalesce(to_jsonb(q)::text,'null') FROM ("
        " SELECT i.tenant_id, i.channel, t.agent_config"
        f" FROM public.{CONVERSATION_TABLE} i"
        " JOIN public.tenants t ON t.id = i.tenant_id"
        f" WHERE i.conversation_id = {_literal(conversation_id)}"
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
    conversation_id: str, *, query: Query | None = None
) -> dict[str, Any] | None:
    """The version-2 graph stored on the conversation's tenant, or ``None``."""
    record = conversation_record(conversation_id, query=query)
    if record is None:
        return None
    config = record.get(CONFIG_COLUMN)
    return stored_graph(config if isinstance(config, dict) else None)


__all__ = [
    "CONFIG_COLUMN",
    "CONVERSATION_TABLE",
    "Query",
    "conversation_record",
    "flow_for_conversation",
]

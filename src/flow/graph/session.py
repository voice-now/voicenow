"""One turn through a stored version-2 graph, for the conversation entry points.

The selector lives in :mod:`src.flow.graph.flag`; call sites read it through
``flow_engine()`` and use this module only when it returns ``langgraph`` and
the tenant config carries a ``flow_graph`` document. A tenant whose stored
document is still version 1 has no graph yet, so the caller keeps the legacy
runtime - the migration script is what fills that gap.

A turn taken here is a normal user turn, so it clears the timer marker
``variables["__timed_out__"]`` that a fired timer leaves behind; the timer
resume path in :mod:`src.flow.graph.timers` sets it instead.
"""
from __future__ import annotations

from typing import Any, Mapping

from .compile import BASE_PROMPT, NotifierCallable, compile_graph
from .flag import LANGGRAPH, flow_engine
from .timers import TIMED_OUT_VARIABLE

#: Config keys a migrated graph may live under. ``flow_graph`` is what
#: ``scripts/migrate_flows_to_graph.py --apply`` writes for a tenant; ``graph``
#: is the automation-document key.
GRAPH_KEYS: tuple[str, ...] = ("flow_graph", "graph")


def stored_graph(config: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The version-2 graph stored on ``config``, or ``None``."""
    source = config if isinstance(config, Mapping) else {}
    for key in GRAPH_KEYS:
        candidate = source.get(key)
        if isinstance(candidate, dict) and candidate.get("version") == 2:
            return candidate
    return None


def engine_for(config: Mapping[str, Any] | None) -> tuple[str, dict[str, Any] | None]:
    """``(selected engine, graph document)`` for one conversation.

    ``flow_engine()`` is called exactly once per turn. A missing graph under
    ``langgraph`` is not an error: it means the tenant has not been migrated
    yet, and the caller falls back to the legacy runtime.
    """
    engine = flow_engine()
    if engine != LANGGRAPH:
        return engine, None
    return engine, stored_graph(config)


def _deterministic_llm(messages: list[dict[str, Any]], text: str) -> bool | str:
    """Conditions are true; prompt turns are left to the host model.

    The graph path in this run is a structural seam, not a model binding: an
    empty reply leaves the message list unchanged so the orchestrator can hand
    the turn to its own model instead of inventing text.
    """
    return "" if text.startswith(BASE_PROMPT) else True


def run_graph_turn(
    document: Mapping[str, Any],
    turns: list[dict[str, Any]],
    *,
    variables: Mapping[str, Any] | None = None,
    tools: Mapping[str, Any] | None = None,
    notifier: NotifierCallable | None = None,
    conversation_id: str = "",
    tenant_id: str = "",
) -> dict[str, Any]:
    """Run one turn; returns the final state plus a ``handoff`` request if any.

    Raises :class:`GraphError` when the stored document is not valid, so the
    caller can log and fall back instead of half-running a broken graph.
    """
    graph = compile_graph(
        dict(document),
        llm=_deterministic_llm,
        tools=tools,
        notifier=notifier,
        checkpointer=None,
    )
    turn_variables = dict(variables or {})
    # This is a normal user turn: the marker belongs to the previous timer.
    turn_variables.pop(TIMED_OUT_VARIABLE, None)
    initial = {
        "messages": [dict(turn) for turn in turns],
        "node_id": "",
        "variables": turn_variables,
        "conversation_id": conversation_id,
        "tenant_id": tenant_id,
    }
    result = dict(graph.invoke(initial) or {})
    return result


def turn_reply(document: Mapping[str, Any], turns: list[dict[str, Any]],
               *, variables: Mapping[str, Any] | None = None,
               tools: Mapping[str, Any] | None = None,
               notifier: NotifierCallable | None = None,
               conversation_id: str = "",
               tenant_id: str = "") -> dict[str, Any] | None:
    """A small, JSON-shaped reply for an entry point: text, handoff or nothing."""
    result = run_graph_turn(
        document,
        turns,
        variables=variables,
        tools=tools,
        notifier=notifier,
        conversation_id=conversation_id,
        tenant_id=tenant_id,
    )
    interrupts = result.get("__interrupt__") or ()
    if interrupts:
        value = getattr(interrupts[0], "value", None)
        request = dict(value) if isinstance(value, Mapping) else {"reason": str(value)}
        return {"kind": "handoff", "handoff": request}
    for message in reversed(result.get("messages") or []):
        if message.get("role") == "assistant" and str(message.get("content") or ""):
            return {"kind": "reply", "text": str(message["content"])}
    return None


__all__ = [
    "GRAPH_KEYS",
    "engine_for",
    "run_graph_turn",
    "stored_graph",
    "turn_reply",
]

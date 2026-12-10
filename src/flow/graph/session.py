"""One turn through a stored version-2 graph, for the conversation entry points.

The selector lives in :mod:`src.flow.graph.flag`; call sites read it through
``flow_engine()`` and use this module only when it returns ``langgraph`` and
the tenant config carries a ``flow_graph`` document. A tenant whose stored
document is still version 1 has no graph yet, so the caller keeps the legacy
runtime - the migration script is what fills that gap.

Identity (run 2c5): every turn takes a required ``tenant_id`` and
``conversation_id`` keyword pair, read from the stored conversation record. A
missing or empty value raises ``ValueError`` naming the field, so the engine
never falls back to a default thread; the pair is also written into the graph
state, where a scheduling node reads it for its timer. The checkpoint thread is
:func:`src.flow.graph.identity.thread_id` - the one place that key is composed.

With a checkpointer, a second turn resumes the conversation's thread instead of
starting a fresh one: a thread paused at a ``wait`` interrupt is resumed with
the new customer message, and any other thread receives only the messages the
checkpoint does not already hold, so history is not appended twice. Without a
checkpointer the turn is stateless, exactly as before.

A turn taken here is a normal user turn, so it clears the timer marker
``variables["__timed_out__"]`` that a fired timer leaves behind; the timer
resume path in :mod:`src.flow.graph.timers` sets it instead.
"""
from __future__ import annotations

from typing import Any, Mapping

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command

from .compile import BASE_PROMPT, NotifierCallable, TimerCallable, compile_graph
from .flag import LANGGRAPH, flow_engine
from .identity import require_identity, thread_config
from .timers import TIMED_OUT_VARIABLE, WAIT_KIND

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


def _pending_wait_node(snapshot: Any) -> str:
    """The document node id of a pending ``wait`` interrupt, or ``""``."""
    for task in getattr(snapshot, "tasks", ()) or ():
        for item in getattr(task, "interrupts", ()) or ():
            value = getattr(item, "value", None)
            if isinstance(value, Mapping) and value.get("kind") == WAIT_KIND:
                return str(value.get("node_id") or "")
    return ""


def _last_user_text(turns: list[dict[str, Any]]) -> str:
    for turn in reversed(turns):
        if isinstance(turn, Mapping) and turn.get("role") == "user":
            return str(turn.get("content") or "")
    return ""


def _new_turns(
    turns: list[dict[str, Any]], state_messages: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The turns this checkpoint does not already hold.

    The graph's message channel is append-only, so a resumed thread must receive
    only the suffix after the message it last saw. The Inbox history window can
    fall behind a long thread; when the last message is no longer in the window
    the current customer turn is the only safe addition.
    """
    fresh = [dict(turn) for turn in turns]
    if not state_messages:
        return fresh
    last = state_messages[-1]
    for index in range(len(fresh) - 1, -1, -1):
        if fresh[index] == last:
            return fresh[index + 1 :]
    return fresh[-1:] if fresh else []


def _run_turn(
    document: Mapping[str, Any],
    turns: list[dict[str, Any]],
    *,
    tenant_id: Any = None,
    conversation_id: Any = None,
    variables: Mapping[str, Any] | None = None,
    tools: Mapping[str, Any] | None = None,
    notifier: NotifierCallable | None = None,
    timer: TimerCallable | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
) -> tuple[dict[str, Any], int]:
    """Run one turn; the final state plus how many messages it already held.

    The count is what lets :func:`turn_reply` ignore a previous turn's assistant
    message: a checkpointed result carries the whole conversation, and only the
    messages after this index were produced by this turn.
    """
    tenant, conversation = require_identity(
        tenant_id=tenant_id, conversation_id=conversation_id
    )
    graph = compile_graph(
        dict(document),
        llm=_deterministic_llm,
        tools=tools,
        notifier=notifier,
        timer=timer,
        checkpointer=checkpointer,
    )
    identity = {"tenant_id": tenant, "conversation_id": conversation}
    # This is a normal user turn: the marker belongs to the previous timer.
    turn_variables = dict(variables or {})
    turn_variables.pop(TIMED_OUT_VARIABLE, None)

    if checkpointer is None:
        initial = {
            "messages": [dict(turn) for turn in turns],
            "node_id": "",
            "variables": turn_variables,
            **identity,
        }
        return dict(graph.invoke(initial) or {}), 0

    config = thread_config(tenant, conversation)
    snapshot = graph.get_state(config)
    values = dict(snapshot.values or {})
    if not values:
        initial = {
            "messages": [dict(turn) for turn in turns],
            "node_id": "",
            "variables": turn_variables,
            **identity,
        }
        return dict(graph.invoke(initial, config, durability="sync") or {}), 0

    prior = len(values.get("messages") or [])
    new_turns = _new_turns(turns, list(values.get("messages") or []))
    if _pending_wait_node(snapshot):
        # A user message ends the wait: resume the paused node instead of
        # starting a new run, so the flow continues from where it paused.
        text = _last_user_text(new_turns) or _last_user_text(turns)
        result = graph.invoke(
            Command(
                resume={"text": text},
                update={"messages": new_turns, **identity},
            ),
            config,
            durability="sync",
        )
        return dict(result or {}), prior

    resumed_variables = dict(values.get("variables") or {})
    resumed_variables.pop(TIMED_OUT_VARIABLE, None)
    result = graph.invoke(
        {"messages": new_turns, "variables": resumed_variables, **identity},
        config,
        durability="sync",
    )
    return dict(result or {}), prior


def run_graph_turn(
    document: Mapping[str, Any],
    turns: list[dict[str, Any]],
    *,
    tenant_id: Any = None,
    conversation_id: Any = None,
    variables: Mapping[str, Any] | None = None,
    tools: Mapping[str, Any] | None = None,
    notifier: NotifierCallable | None = None,
    timer: TimerCallable | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
) -> dict[str, Any]:
    """Run one turn; returns the final state plus a ``handoff`` request if any.

    ``tenant_id`` and ``conversation_id`` are required (``ValueError`` naming
    the missing field). ``timer`` is only needed for a document that declares a
    timer; a call site that injects none keeps the pre-2c5 fallback (the
    compile error is the caller's to handle). Raises :class:`GraphError` when
    the stored document is not valid, so the caller can log and fall back
    instead of half-running a broken graph.

    ``variables`` seeds a thread that does not exist yet; a resumed thread
    keeps the values its checkpoint already holds (minus the timer marker).
    """
    result, _prior = _run_turn(
        document,
        turns,
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        variables=variables,
        tools=tools,
        notifier=notifier,
        timer=timer,
        checkpointer=checkpointer,
    )
    return result


def turn_reply(document: Mapping[str, Any], turns: list[dict[str, Any]],
               *, tenant_id: Any = None,
               conversation_id: Any = None,
               variables: Mapping[str, Any] | None = None,
               tools: Mapping[str, Any] | None = None,
               notifier: NotifierCallable | None = None,
               timer: TimerCallable | None = None,
               checkpointer: BaseCheckpointSaver | None = None) -> dict[str, Any] | None:
    """A small, JSON-shaped reply for an entry point: text, handoff or nothing."""
    result, prior = _run_turn(
        document,
        turns,
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        variables=variables,
        tools=tools,
        notifier=notifier,
        timer=timer,
        checkpointer=checkpointer,
    )
    interrupts = result.get("__interrupt__") or ()
    if interrupts:
        # A production call site injects no timer, so ``compile_graph`` rejects
        # a document that declares one before it can pause at a ``wait``; the
        # only interrupt a live turn reaches is the handoff request.
        value = getattr(interrupts[0], "value", None)
        request = dict(value) if isinstance(value, Mapping) else {"reason": str(value)}
        return {"kind": "handoff", "handoff": request}
    # Only this turn's messages count: a checkpointed result repeats the whole
    # conversation, and a stale assistant message must not be sent again.
    for message in reversed(list(result.get("messages") or [])[prior:]):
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

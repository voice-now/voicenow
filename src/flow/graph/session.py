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

A ``prompt_agent`` node asked with no model bound (the default seam) writes the
exact prompt it wanted into ``variables["__turn_prompt__"]`` and
:func:`turn_reply` returns it as ``{"kind": "prompt", ...}``. Every normal
turn, including a resumed thread, clears the key before the run so the
previous turn's prompt can never accumulate or reach a later model turn.

Run 2c6 adds the two guards an inbound turn needs. The turn takes the
conversation's cross-process lock (:mod:`src.flow.graph.locks`) around the
checkpoint read and write, so two messages for one thread cannot interleave and
corrupt it; when the lock does not free up within the bound, :class:`TurnBusy`
carries a short, non-technical message the entry point sends instead of
answering from a half-written state. A normal user turn also *answers* the
timers the thread already had: their ids are captured before the run and the
still-pending rows are dropped afterwards, so a ``prompt_agent`` timeout is
cancelled when the customer replies first and a timeout that already fired is
not re-armed by the same answer.

Run 2d keeps that lease alive for a turn that legitimately runs longer than one
lease: the heartbeat in :mod:`src.flow.graph.locks` renews it while the turn
runs, so only a silent process can be taken over. If the heartbeat does lose the
lease (a takeover cannot be renewed back, or two renewals failed), the guarded
saver below turns the next checkpoint write into the same customer-facing
:class:`TurnBusy` message, so the losing turn stops instead of writing over the
new owner's state.
"""
from __future__ import annotations

import logging
from typing import Any, Mapping

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command

from . import locks
from . import timers
from .compile import (
    BASE_PROMPT,
    NO_MODEL_REPLY,
    TURN_PROMPT_VARIABLE,
    LlmCallable,
    NotifierCallable,
    TimerCallable,
    compile_graph,
)
from .flag import LANGGRAPH, flow_engine
from .identity import require_identity, thread_config, thread_id
from .timers import TIMED_OUT_VARIABLE, WAIT_KIND

log = logging.getLogger(__name__)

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


def _deterministic_llm(messages: list[dict[str, Any]], text: str) -> Any:
    """Conditions are true; prompt turns are reported to the host turn.

    The graph path in this run is a structural seam, not a model binding:
    :data:`NO_MODEL_REPLY` leaves the message list unchanged and writes the
    node's exact prompt into graph state, so the orchestrator appends it to its
    own model turn instead of the graph inventing text.
    """
    return NO_MODEL_REPLY if text.startswith(BASE_PROMPT) else True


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


class _LeaseGuardedSaver(BaseCheckpointSaver):
    """Refuse a checkpoint write once this turn no longer owns the thread.

    The heartbeat (:class:`src.flow.graph.locks.Heartbeat`) renews the turn's
    lease while it runs. If the lease is lost anyway - a takeover cannot be
    renewed back, and two failed renewals mean the store is gone - writing the
    checkpoint would overwrite the new owner's state. The next ``put`` or
    ``put_writes`` raises the same :class:`locks.TurnBusy` a busy thread gets
    instead; reads keep delegating so the turn can unwind and release.
    """

    def __init__(self, inner: BaseCheckpointSaver, lease: locks.Lease) -> None:
        super().__init__(serde=getattr(inner, "serde", None))
        self._inner = inner
        self._lease = lease

    def _writable(self) -> None:
        if self._lease.lost:
            raise locks.TurnBusy()

    def get_tuple(self, config: Any) -> Any:
        return self._inner.get_tuple(config)

    def list(
        self,
        config: Any,
        *,
        filter: Any = None,
        before: Any = None,
        limit: Any = None,
    ) -> Any:
        return self._inner.list(config, filter=filter, before=before, limit=limit)

    def put(
        self,
        config: Any,
        checkpoint: Any,
        metadata: Any,
        new_versions: Any,
    ) -> Any:
        self._writable()
        return self._inner.put(config, checkpoint, metadata, new_versions)

    def put_writes(
        self,
        config: Any,
        writes: Any,
        task_id: str,
        task_path: str = "",
    ) -> None:
        self._writable()
        self._inner.put_writes(config, writes, task_id, task_path)

    def get_next_version(self, current: Any, channel: Any = None) -> Any:
        return self._inner.get_next_version(current, channel)

    def delete_thread(self, thread_id: str) -> None:
        self._inner.delete_thread(thread_id)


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
    llm: LlmCallable | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    guard_wait: float | None = None,
) -> tuple[dict[str, Any], int]:
    """Run one turn; the final state plus how many messages it already held.

    The count is what lets :func:`turn_reply` ignore a previous turn's assistant
    message: a checkpointed result carries the whole conversation, and only the
    messages after this index were produced by this turn.

    ``llm`` is the optional model seam. The default
    :func:`_deterministic_llm` has no model: a ``prompt_agent`` turn then
    reports its prompt through :data:`TURN_PROMPT_VARIABLE` instead of replying.

    ``guard_wait`` is the bounded wait for the conversation's turn lock; the
    default is :data:`src.flow.graph.locks.DEFAULT_WAIT_SECONDS` (ten seconds).
    A stateless turn has no checkpoint to protect, so it takes no lock.
    """
    tenant, conversation = require_identity(
        tenant_id=tenant_id, conversation_id=conversation_id
    )
    identity = {"tenant_id": tenant, "conversation_id": conversation}
    # This is a normal user turn: the timer marker and the previous turn's node
    # prompt belong to earlier turns and must not leak into this one.
    turn_variables = dict(variables or {})
    turn_variables.pop(TIMED_OUT_VARIABLE, None)
    turn_variables.pop(TURN_PROMPT_VARIABLE, None)
    model = llm or _deterministic_llm

    if checkpointer is None:
        graph = compile_graph(
            dict(document),
            llm=model,
            tools=tools,
            notifier=notifier,
            timer=timer,
            checkpointer=None,
        )
        initial = {
            "messages": [dict(turn) for turn in turns],
            "node_id": "",
            "variables": turn_variables,
            **identity,
        }
        return dict(graph.invoke(initial) or {}), 0

    config = thread_config(tenant, conversation)
    wait = locks.DEFAULT_WAIT_SECONDS if guard_wait is None else float(guard_wait)
    try:
        with locks.turn_lock(thread_id(tenant, conversation), wait=wait) as lease:
            # Compiled under the lease so every checkpoint write goes through
            # the guard: a turn whose heartbeat lost the thread must stop
            # instead of overwriting the new owner's state.
            graph = compile_graph(
                dict(document),
                llm=model,
                tools=tools,
                notifier=notifier,
                timer=timer,
                checkpointer=_LeaseGuardedSaver(checkpointer, lease),
            )
            # Captured before the run: re-entering a prompt node re-schedules
            # the same row, and this turn is the answer to it.
            answered = timers.answered_timer_ids(conversation, tenant_id=tenant)
            try:
                snapshot = graph.get_state(config)
                values = dict(snapshot.values or {})
                if not values:
                    initial = {
                        "messages": [dict(turn) for turn in turns],
                        "node_id": "",
                        "variables": turn_variables,
                        **identity,
                    }
                    return dict(
                        graph.invoke(initial, config, durability="sync") or {}
                    ), 0

                prior = len(values.get("messages") or [])
                new_turns = _new_turns(turns, list(values.get("messages") or []))
                resumed_variables = dict(values.get("variables") or {})
                resumed_variables.pop(TIMED_OUT_VARIABLE, None)
                resumed_variables.pop(TURN_PROMPT_VARIABLE, None)
                if _pending_wait_node(snapshot):
                    # A user message ends the wait: resume the paused node
                    # instead of starting a new run, so the flow continues from
                    # where it paused.
                    text = _last_user_text(new_turns) or _last_user_text(turns)
                    result = graph.invoke(
                        Command(
                            resume={"text": text},
                            update={
                                "messages": new_turns,
                                "variables": resumed_variables,
                                **identity,
                            },
                        ),
                        config,
                        durability="sync",
                    )
                    return dict(result or {}), prior

                result = graph.invoke(
                    {"messages": new_turns, "variables": resumed_variables, **identity},
                    config,
                    durability="sync",
                )
                return dict(result or {}), prior
            finally:
                timers.cancel_ids(answered)
    except locks.TurnBusy as busy:
        log.warning(
            "flow turn for a conversation was busy or lost its lease "
            "after %.2fs; "
            "the customer was asked to send the message again",
            busy.waited,
        )
        raise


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
    llm: LlmCallable | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    guard_wait: float | None = None,
) -> dict[str, Any]:
    """Run one turn; returns the final state plus a ``handoff`` request if any.

    ``tenant_id`` and ``conversation_id`` are required (``ValueError`` naming
    the missing field). ``timer`` is the durable scheduler the inbound paths
    inject (:func:`src.flow.graph.timers.process_scheduler`), so a ``wait`` or
    ``on_timeout`` node compiles and schedules; a call site that injects none
    (the Uji agen rehearsal) keeps the pre-2c5 behaviour and must not run a
    document that declares a timer. Raises :class:`GraphError` when the stored
    document is not valid, so the caller can log and fall back instead of
    half-running a broken graph, and :class:`src.flow.graph.locks.TurnBusy`
    when the thread stayed busy past ``guard_wait``.

    ``variables`` seeds a thread that does not exist yet; a resumed thread
    keeps the values its checkpoint already holds (minus the timer marker and
    the previous turn's reported node prompt).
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
        llm=llm,
        checkpointer=checkpointer,
        guard_wait=guard_wait,
    )
    return result


def turn_reply(document: Mapping[str, Any], turns: list[dict[str, Any]],
               *, tenant_id: Any = None,
               conversation_id: Any = None,
               variables: Mapping[str, Any] | None = None,
               tools: Mapping[str, Any] | None = None,
               notifier: NotifierCallable | None = None,
               timer: TimerCallable | None = None,
               llm: LlmCallable | None = None,
               checkpointer: BaseCheckpointSaver | None = None,
               guard_wait: float | None = None) -> dict[str, Any] | None:
    """A small, JSON-shaped reply for an entry point: text, handoff or nothing.

    ``{"kind": "wait"}`` means the flow paused in a ``wait`` node: the turn has
    no reply of its own and the customer's message is left to the host model,
    exactly like a turn with no graph answer. A wait is not a human handoff,
    even though both surface as a LangGraph interrupt.

    ``{"kind": "prompt"}`` means a ``prompt_agent`` node ran with no model
    bound: ``prompt`` is the exact text the node would have sent, and the
    caller's compose step appends it to this turn's instructions.
    """
    result, prior = _run_turn(
        document,
        turns,
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        variables=variables,
        tools=tools,
        notifier=notifier,
        timer=timer,
        llm=llm,
        checkpointer=checkpointer,
        guard_wait=guard_wait,
    )
    interrupts = result.get("__interrupt__") or ()
    for interrupt in interrupts:
        value = getattr(interrupt, "value", None)
        if isinstance(value, Mapping) and value.get("kind") == WAIT_KIND:
            return {"kind": "wait", "node_id": str(value.get("node_id") or "")}
        request = dict(value) if isinstance(value, Mapping) else {"reason": str(value)}
        return {"kind": "handoff", "handoff": request}
    # Only this turn's messages count: a checkpointed result repeats the whole
    # conversation, and a stale assistant message must not be sent again.
    for message in reversed(list(result.get("messages") or [])[prior:]):
        if message.get("role") == "assistant" and str(message.get("content") or ""):
            return {"kind": "reply", "text": str(message["content"])}
    # The turn starts by clearing this key, so a value here was written by a
    # prompt_agent node in *this* turn.
    prompt = str((result.get("variables") or {}).get(TURN_PROMPT_VARIABLE) or "")
    if prompt:
        return {"kind": "prompt", "prompt": prompt}
    return None


__all__ = [
    "GRAPH_KEYS",
    "engine_for",
    "run_graph_turn",
    "stored_graph",
    "turn_reply",
]

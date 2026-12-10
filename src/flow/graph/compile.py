"""Compile a version-2 agent graph into a LangGraph ``StateGraph``.

Run-2b scope: seven node types (``start``, ``say``, ``prompt_agent``, ``tool``,
``update_state``, ``handoff``, ``end``), three condition types
(``unconditional``, ``llm``, ``expression``), and one checkpointer - the caller
supplies it.

Run-2c1 adds two conversation behaviours without a scheduler. A
``prompt_agent`` or ``say`` node may declare ``capture`` fields; on entry the
adapter runs the legacy ``src.flow.runtime.extract_values`` extractor against
the latest user message and writes only the values it actually read into
``variables`` (an unread field stays absent, never ``null``). A ``say`` node
may also address ``channel: "team"``, which calls the injected notifier and
adds no assistant message.

Run 2c2 adds timers. A ``wait`` node schedules its resume through the injected
timer callable and then pauses with ``interrupt``; the resume input
``{"timed_out": true}`` sets ``variables["__timed_out__"]`` and its conditional
edge jumps to ``on_timeout.target``. A ``say``/``prompt_agent`` with
``on_timeout`` schedules the same timer without pausing, and the timer fires
with ``Command(goto=...)`` into a marker node that sets the flag and routes to
the target (see :mod:`src.flow.graph.timers`). A graph that declares a timer
cannot be compiled without the timer callable.

State shape: ``{messages, node_id, variables, stop_reason?, warnings?}`` plus
the handoff keys (``handoff``, ``handoffs``, ``handoff_decision``, ``outcome``)
and ``wait_for_user_response`` and ``conversation_id``.
``variables`` is carried through untouched unless a ``tool``/``update_state``
node writes to it, ``stop_reason`` records a terminal failure, and ``warnings``
holds non-fatal ``update_state`` notes. ``messages`` is an append-only list of
plain ``{"role", "content"}`` dicts so the checkpoint stays JSON-shaped.

The injected ``llm`` callable is the only model seam. Asked a condition
sentence it returns a bool; asked a ``prompt_agent`` turn it may return the
assistant text. When it returns :data:`NO_MODEL_REPLY` instead - the default
seam, because there is still no production model binding - the node writes the
exact composed prompt into ``variables[TURN_PROMPT_VARIABLE]`` and leaves the
message list unchanged, so the caller's own model turn can use it. It always
receives the conversation messages and the sentence/prompt as arguments.

The injected ``tools`` registry is the only side-effect seam. A ``tool`` node
calls its entry with resolved keyword arguments and writes the result (or a
structured error) into ``variables[result_key]``. Expression conditions are
evaluated by :mod:`src.flow.graph.expr`; they never touch a model.

Crash resume needs ``durability="sync"`` on ``stream``/``invoke``: LangGraph
1.x defaults to ``"async"``, which lets a hard ``os._exit`` in a node outrun the
checkpoint write. The proof script sets it explicitly.
"""
from __future__ import annotations

import re
from typing import Annotated, Any, Callable, Mapping, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from src.flow.runtime import extract_values

from .expr import ExpressionError, evaluate
from .timers import TIMED_OUT_VARIABLE, TIMEOUT_KIND, WAIT_KIND, cancel_conversation
from .tools import ToolRegistryError, ToolSpec, call_tool, normalize_registry
from .validate import (
    HANDOFF_DECISIONS,
    SAY_CHANNEL_CUSTOMER,
    SAY_CHANNEL_TEAM,
    START_NODE_ID,
    GraphError,
    validate_graph,
)

#: Base prompt for a ``prompt_agent`` turn. The node's ``additional_prompt`` is
#: appended to this string for that turn only. The composed prompt is carried
#: to the host turn through :data:`TURN_PROMPT_VARIABLE`; it is never written
#: into the message list as a model reply.
BASE_PROMPT = "You are the agent handling this conversation."

#: Graph-state key that carries the exact prompt a ``prompt_agent`` node wanted
#: when the ``llm`` seam has no model bound for that turn. A normal user turn
#: clears it before the run, so it never leaks into a later turn.
TURN_PROMPT_VARIABLE = "__turn_prompt__"


class _NoModelReply:
    """``llm`` result for a prompt turn when the seam has no model attached."""

    __slots__ = ()

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "NO_MODEL_REPLY"


#: Returned by the default ``llm`` seam for a ``prompt_agent`` turn. The node
#: records the prompt it would have sent instead of inventing a reply.
NO_MODEL_REPLY = _NoModelReply()

#: ``llm(messages, sentence_or_prompt) -> bool | str | NO_MODEL_REPLY``. Bool
#: for conditions, optional assistant text for a ``prompt_agent`` turn, or
#: :data:`NO_MODEL_REPLY` when there is no model for the turn.
LlmCallable = Callable[
    [list[dict[str, Any]], str], bool | str | _NoModelReply
]

#: ``notifier({"text", "node_id", "conversation_id"}) -> None``. The team
#: channel seam; an exception is recorded as a warning and never breaks a turn.
NotifierCallable = Callable[[dict[str, Any]], None]

#: ``timer({"conversation_id", "node_id", "reason", "after", "payload"})``.
#: The scheduling seam; ``src.flow.graph.timers.scheduler`` binds it to SQLite.
TimerCallable = Callable[[dict[str, Any]], Any]


def _append_messages(left: list[dict[str, Any]],
                     right: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [*left, *right]


class FlowState(TypedDict, total=False):
    """LangGraph state for one conversation."""

    messages: Annotated[list[dict[str, Any]], _append_messages]
    node_id: str
    #: ``{"__timed_out__": True}`` marks a timer-driven resume until the next
    #: normal user turn clears it.
    variables: dict[str, Any]
    stop_reason: str
    warnings: list[str]
    #: The handoff currently waiting for a human decision.
    handoff: dict[str, Any]
    #: Decisions already made, keyed by handoff node id (idempotency record).
    handoffs: dict[str, dict[str, Any]]
    #: The most recent resume input, after a decision was accepted.
    handoff_decision: dict[str, Any]
    #: Terminal outcome (``success`` when a handoff closes the conversation).
    outcome: str
    #: True when the latest ``say`` node asked the customer to answer.
    wait_for_user_response: bool
    #: Caller-owned conversation identity, handed to a team notifier and used
    #: as the timer key together with ``tenant_id``.
    conversation_id: str
    #: Caller-owned tenant identity. Together with ``conversation_id`` it is
    #: the timer and checkpoint thread key, so two businesses that reuse a
    #: conversation id never share a timer or a cancel (run 2c4).
    tenant_id: str


#: The handoff node types that route to a human instead of a model.
HANDOFF_NODE = "handoff"

#: The node type that pauses until its timer (or a user message) resumes it.
WAIT_NODE = "wait"


def _start_node(node_id: str) -> Callable[[FlowState], dict[str, Any]]:
    def run(state: FlowState) -> dict[str, Any]:
        return {"node_id": node_id}

    return run


def _fill(text: str, variables: Mapping[str, Any]) -> str:
    """Resolve ``{name}`` holes from state variables, like the step runtime.

    A missing variable keeps its placeholder so a half-filled message is
    visibly half-filled instead of silently losing text.
    """
    if "{" not in text:
        return text

    def replace(match: Any) -> str:
        key = match.group(1)
        value = variables.get(key)
        return match.group(0) if value is None else str(value)

    return _PLACEHOLDER.sub(replace, text)


_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _capture_fields(capture: Any) -> list[dict[str, Any]]:
    """Translate ``capture`` entries into the field shape the legacy extractor reads.

    The graph spelling is ``kind``; :func:`src.flow.runtime.extract_values`
    reads ``type``. Everything else (``unit``, ``options``, ``label``, ``ask``)
    is passed through unchanged so the extractor sees the same definitions the
    legacy runtime builds from a need's fields.
    """
    fields: list[dict[str, Any]] = []
    for item in capture if isinstance(capture, list) else []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "")
        if not key:
            continue
        field: dict[str, Any] = {
            "key": key,
            "type": str(item.get("kind") or item.get("type") or "text"),
        }
        for name in ("label", "ask", "unit"):
            value = item.get(name)
            if value:
                field[name] = str(value)
        options = item.get("options")
        if isinstance(options, list):
            field["options"] = [str(option) for option in options if str(option)]
        fields.append(field)
    return fields


def _latest_user_text(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        if isinstance(message, dict) and message.get("role") == "user":
            return str(message.get("content") or "")
    return ""


def _capture_values(messages: list[dict[str, Any]], capture: Any) -> dict[str, str]:
    """Run the legacy extractor against the incoming user message.

    The node's capture entries are questions it asks, so every key counts as
    already asked: the legacy extractor accepts a bare number or time only for
    a field the agent asked about. A field the extractor cannot read is left
    out of the returned mapping, which keeps the variable absent.
    """
    fields = _capture_fields(capture)
    if not fields:
        return {}
    text = _latest_user_text(messages)
    if not text:
        return {}
    return extract_values({"fields": fields}, text, [field["key"] for field in fields])


def _schedule_timer(
    state: FlowState,
    node_id: str,
    reason: str,
    kind: str,
    on_timeout: Any,
    timer: TimerCallable | None,
    entry: str | None = None,
) -> str | None:
    """Ask the injected scheduler for this node's timer; return a warning.

    The request is the whole contract between the adapter and the timer store:
    who, which node, why, the relative duration as declared, and how to resume
    (``kind`` plus the target node for a jump). A scheduler failure is recorded
    as a warning, like a failed team notify, and never breaks the turn.
    """
    if timer is None or not isinstance(on_timeout, Mapping):
        return None
    after = on_timeout.get("after")
    after = after if isinstance(after, Mapping) else {}
    payload: dict[str, Any] = {
        "kind": kind,
        "target": str(on_timeout.get("target") or ""),
    }
    if entry is not None:
        # The jump lands on an internal marker node, never straight on the
        # target: the marker writes ``__timed_out__`` before routing.
        payload["entry"] = entry
    request = {
        "tenant_id": str(state.get("tenant_id") or ""),
        "conversation_id": str(state.get("conversation_id") or ""),
        "node_id": node_id,
        "reason": reason,
        "after": {"amount": after.get("amount"), "unit": after.get("unit")},
        "payload": payload,
    }
    try:
        timer(request)
    except Exception as exc:  # noqa: BLE001 - a timer must never break a turn
        return f"{reason} {node_id!r}: timer schedule failed: {exc}"
    return None


def _say_node(
    node_id: str,
    text: str,
    wait_for_user_response: bool = False,
    *,
    channel: str = SAY_CHANNEL_CUSTOMER,
    notifier: NotifierCallable | None = None,
    capture: Any = None,
    on_timeout: Any = None,
    timer: TimerCallable | None = None,
    timer_entry: str | None = None,
) -> Callable[[FlowState], dict[str, Any]]:
    def run(state: FlowState) -> dict[str, Any]:
        messages = list(state.get("messages") or [])
        variables = dict(state.get("variables") or {})
        warnings = list(state.get("warnings") or [])
        timer_error = _schedule_timer(
            state, node_id, "say", TIMEOUT_KIND, on_timeout, timer, timer_entry
        )
        if timer_error:
            warnings.append(timer_error)
        captured = _capture_values(messages, capture)
        update: dict[str, Any] = {
            "node_id": node_id,
            "wait_for_user_response": bool(wait_for_user_response),
        }
        if captured:
            # Visible to this node's text and to the outgoing edges this turn.
            variables.update(captured)
            update["variables"] = variables
        rendered = _fill(text, variables)
        if channel == SAY_CHANNEL_TEAM:
            if rendered:
                payload = {
                    "text": rendered,
                    "node_id": node_id,
                    "conversation_id": str(state.get("conversation_id") or ""),
                }
                try:
                    if notifier is None:
                        raise RuntimeError("no notifier was injected")
                    notifier(payload)
                except Exception as exc:  # noqa: BLE001 - a notify must never break a turn
                    warnings.append(f"say {node_id!r}: team notify failed: {exc}")
        elif rendered:
            # A wait step has no text of its own; it must not add an empty
            # assistant message to the conversation.
            update["messages"] = [{"role": "assistant", "content": rendered}]
        if warnings:
            update["warnings"] = warnings
        return update

    return run


def _prompt_agent_node(
    node_id: str,
    additional_prompt: str,
    llm: LlmCallable,
    capture: Any = None,
    on_timeout: Any = None,
    timer: TimerCallable | None = None,
    timer_entry: str | None = None,
) -> Callable[[FlowState], dict[str, Any]]:
    turn_prompt = BASE_PROMPT
    if additional_prompt:
        turn_prompt = f"{BASE_PROMPT}\n\n{additional_prompt}"

    def run(state: FlowState) -> dict[str, Any]:
        messages = list(state.get("messages") or [])
        variables = dict(state.get("variables") or {})
        warnings = list(state.get("warnings") or [])
        timer_error = _schedule_timer(
            state,
            node_id,
            "prompt_agent",
            TIMEOUT_KIND,
            on_timeout,
            timer,
            timer_entry,
        )
        if timer_error:
            warnings.append(timer_error)
        captured = _capture_values(messages, capture)
        if captured:
            variables.update(captured)
        # The system prompt lives on this turn's copy only. When no model is
        # bound, the exact same text is reported through state so the caller's
        # compose path can append it to the turn's instructions.
        turn = [{"role": "system", "content": turn_prompt}, *messages]
        reply = llm(turn, turn_prompt)
        update: dict[str, Any] = {"node_id": node_id}
        if reply is NO_MODEL_REPLY:
            variables[TURN_PROMPT_VARIABLE] = turn_prompt
            update["variables"] = variables
        elif captured:
            # Edges are evaluated after this node returns, so the answer is
            # already visible to the "answered" expression in the same turn.
            update["variables"] = variables
        if isinstance(reply, str) and reply:
            update["messages"] = [{"role": "assistant", "content": reply}]
        if warnings:
            update["warnings"] = warnings
        return update

    return run


def _end_node(node_id: str) -> Callable[[FlowState], dict[str, Any]]:
    def run(state: FlowState) -> dict[str, Any]:
        # The conversation reached a terminal node: pending timers must not
        # resume it. The helper is a no-op when this process has no store.
        conversation_id = str(state.get("conversation_id") or "")
        if conversation_id:
            tenant_id = str(state.get("tenant_id") or "")
            if tenant_id:
                cancel_conversation(conversation_id, tenant_id=tenant_id)
            else:
                cancel_conversation(conversation_id)
        return {"node_id": node_id}

    return run


def _wait_schedule_node(
    node_id: str, on_timeout: Any, timer: TimerCallable | None
) -> Callable[[FlowState], dict[str, Any]]:
    """Commit the timer before the pause, exactly like the handoff request.

    A LangGraph node's update only lands when the node returns, so scheduling
    and interrupting are two nodes: if they were one, the timer would be
    scheduled again every time the interrupt re-executes on resume.
    """

    def run(state: FlowState) -> dict[str, Any]:
        update: dict[str, Any] = {"node_id": node_id}
        warnings = list(state.get("warnings") or [])
        timer_error = _schedule_timer(
            state, node_id, WAIT_NODE, WAIT_KIND, on_timeout, timer
        )
        if timer_error:
            warnings.append(timer_error)
            update["warnings"] = warnings
        return update

    return run


def _timed_out_entry_node() -> Callable[[FlowState], dict[str, Any]]:
    """Landing node for a fired timer: mark the state, then route to target.

    A ``Command(goto=target)`` from outside the graph cannot carry the marker
    as an input update without risking two writes to ``variables`` in one step
    when a node fails, so the jump lands here and a plain edge goes to target.
    """

    def run(state: FlowState) -> dict[str, Any]:
        variables = dict(state.get("variables") or {})
        variables[TIMED_OUT_VARIABLE] = True
        return {"variables": variables}

    return run


def _wait_interrupt_node(node_id: str) -> Callable[[FlowState], dict[str, Any]]:
    """Pause until the timer or a user message resumes this node."""

    def run(state: FlowState) -> dict[str, Any]:
        payload = interrupt(
            {
                "kind": WAIT_KIND,
                "node_id": node_id,
                "conversation_id": str(state.get("conversation_id") or ""),
            }
        )
        variables = dict(state.get("variables") or {})
        timed_out = isinstance(payload, Mapping) and payload.get("timed_out") is True
        if timed_out:
            variables[TIMED_OUT_VARIABLE] = True
        else:
            # A real user message ends the wait: the flag belongs to the timer
            # path only, and a stale true must not skip the normal lane.
            variables.pop(TIMED_OUT_VARIABLE, None)
        return {"node_id": node_id, "variables": variables}

    return run


def _wait_route(
    target: str,
    ordered_edges: list[dict[str, Any]],
    llm: LlmCallable,
    stop_target: str,
) -> Callable[[FlowState], str]:
    """Jump to the timeout target, otherwise follow the node's edges."""

    def route(state: FlowState) -> str:
        if state.get("stop_reason"):
            return END
        if (state.get("variables") or {}).get(TIMED_OUT_VARIABLE) is True:
            return target
        return _route_edges(state, ordered_edges, llm, stop_target)

    return route


def _stop_node(reason: str) -> Callable[[FlowState], dict[str, Any]]:
    def run(state: FlowState) -> dict[str, Any]:
        return {"stop_reason": reason}

    return run


def _resolve_argument(value: Any, variables: Mapping[str, Any]) -> Any:
    """Resolve ``{"$var": name}`` leaves; literals pass through untouched."""
    if isinstance(value, dict):
        if set(value) == {"$var"} and isinstance(value["$var"], str):
            return variables.get(value["$var"])
        return {
            key: _resolve_argument(item, variables)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_resolve_argument(item, variables) for item in value]
    return value


def _tool_node(
    node_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    result_key: str,
    on_error: str,
    spec: ToolSpec,
) -> Callable[[FlowState], dict[str, Any]]:
    def run(state: FlowState) -> dict[str, Any]:
        variables = dict(state.get("variables") or {})
        kwargs = {
            key: _resolve_argument(value, variables)
            for key, value in arguments.items()
        }
        value, error = call_tool(tool_name, spec, kwargs)
        variables[result_key] = error if error is not None else value
        update: dict[str, Any] = {"node_id": node_id, "variables": variables}
        if error is not None and on_error == "stop":
            update["stop_reason"] = f"tool_error:{tool_name}"
        return update

    return run


def _update_state_node(
    node_id: str, updates: list[dict[str, Any]]
) -> Callable[[FlowState], dict[str, Any]]:
    def run(state: FlowState) -> dict[str, Any]:
        variables = dict(state.get("variables") or {})
        warnings = list(state.get("warnings") or [])
        for update in updates:
            key = update["key"]
            try:
                value = evaluate(update["expr"], variables)
            except ExpressionError as exc:
                value = None
                warnings.append(
                    f"update_state {node_id!r}: key {key!r} stored null: {exc}"
                )
            # Earlier assignments are visible to later ones in the same node.
            variables[key] = value
        result: dict[str, Any] = {"node_id": node_id, "variables": variables}
        if warnings:
            result["warnings"] = warnings
        return result

    return run


def _handoff_request_node(
    node_id: str,
    reason: str,
    summary_expr: Any,
) -> Callable[[FlowState], dict[str, Any]]:
    """Write the handoff request into state before the interrupt.

    A LangGraph state update only commits when a node returns, so the request
    and the wait are two nodes: the first one makes ``handoff`` visible in the
    stopped checkpoint, the second one calls ``interrupt``.
    """

    def run(state: FlowState) -> dict[str, Any]:
        variables = dict(state.get("variables") or {})
        warnings = list(state.get("warnings") or [])
        summary: Any = None
        if summary_expr is not None:
            try:
                summary = evaluate(summary_expr, variables)
            except ExpressionError as exc:
                warnings.append(
                    f"handoff {node_id!r}: summary_expr stored null: {exc}"
                )
        request = {"reason": reason, "summary": summary, "node_id": node_id}
        update: dict[str, Any] = {"node_id": node_id, "handoff": request}
        if warnings:
            update["warnings"] = warnings
        return update

    return run


def _handoff_wait_node(node_id: str) -> Callable[[FlowState], dict[str, Any]]:
    """Pause for the human decision and record it once resumed."""

    def run(state: FlowState) -> dict[str, Any]:
        request = state.get("handoff") or {"reason": "", "summary": None, "node_id": node_id}
        # LangGraph re-executes this node on resume; interrupt() returns the
        # human's input then.
        decision = interrupt(request)
        record = _normalize_handoff_input(decision, node_id)
        handoffs = dict(state.get("handoffs") or {})
        handoffs[node_id] = record
        update: dict[str, Any] = {
            "node_id": node_id,
            "handoffs": handoffs,
            "handoff_decision": record,
        }
        variables = dict(state.get("variables") or {})
        if record["decision"] == "close":
            update["outcome"] = "success"
            variables["handoff_note"] = record["note"]
            update["variables"] = variables
        elif record["note"]:
            variables["handoff_note"] = record["note"]
            update["variables"] = variables
        return update

    return run


def _normalize_handoff_input(value: Any, node_id: str) -> dict[str, Any]:
    """Validate the resume input; the rejection message is plain on purpose."""
    if not isinstance(value, dict):
        raise ValueError(
            "The handoff decision must be an object like "
            '{"decision": "accept" | "close", "note": "..."}.'
        )
    decision = str(value.get("decision") or "").strip().lower()
    if decision not in HANDOFF_DECISIONS:
        raise ValueError(
            'The handoff decision must be "accept" or "close"; '
            f"got {value.get('decision')!r}."
        )
    note = value.get("note")
    if note is None:
        note = ""
    if not isinstance(note, str):
        raise ValueError("The handoff note must be text.")
    return {
        "node_id": node_id,
        "decision": decision,
        "note": note[:1000],
    }


def _route_node(
    ordered_edges: list[dict[str, Any]], llm: LlmCallable, stop_target: str
) -> Callable[[FlowState], str]:
    def route(state: FlowState) -> str:
        # A tool node with on_error="stop" already recorded why it stopped.
        if state.get("stop_reason"):
            return END
        return _route_edges(state, ordered_edges, llm, stop_target)

    return route


def _stop_target(node_ids: Mapping[str, Any]) -> str:
    """Internal node id for ``no_edge_matched``, unique in this document."""
    internal = "__flow_no_edge_matched__"
    while internal in node_ids:
        internal += "_"
    return internal


def _internal_id(base: str, node_ids: Mapping[str, Any],
                 extra: Mapping[str, str] | None = None) -> str:
    """An internal LangGraph node id that no document node already uses."""
    taken = set(node_ids) | set((extra or {}).values())
    candidate = base
    while candidate in taken:
        candidate += "_"
    return candidate


def _downstream_end(nodes: Mapping[str, Any], edges: Mapping[str, Any],
                    start: str) -> str | None:
    """Nearest end node reachable from ``start``, preferring ``outcome=success``.

    Breadth first, so "nearest" is the shortest path. When no success end is
    downstream, the first end of any outcome is used; when there is none at
    all the caller adds an internal success end.
    """
    adjacency: dict[str, list[str]] = {}
    for edge in edges.values():
        if not isinstance(edge, dict):
            continue
        adjacency.setdefault(str(edge.get("source")), []).append(
            str(edge.get("target"))
        )
    seen = {start}
    queue = [start]
    fallback: str | None = None
    while queue:
        current = queue.pop(0)
        node = nodes.get(current)
        if isinstance(node, dict) and node.get("type") == "end":
            if node.get("outcome") == "success":
                return current
            if fallback is None:
                fallback = current
        for target in adjacency.get(current, []):
            if target not in seen:
                seen.add(target)
                queue.append(target)
    return fallback


def _handoff_route(
    node_id: str,
    ordered_edges: list[dict[str, Any]],
    llm: LlmCallable,
    stop_target: str,
    close_target: str,
) -> Callable[[FlowState], str]:
    """Route a handoff: ``accept`` follows edge_order, ``close`` ends."""

    def route(state: FlowState) -> str:
        if state.get("stop_reason"):
            return END
        decision = state.get("handoff_decision") or {}
        if decision.get("node_id") == node_id and decision.get("decision") == "close":
            return close_target
        return _route_edges(state, ordered_edges, llm, stop_target)

    return route


def _route_edges(
    state: FlowState, ordered_edges: list[dict[str, Any]], llm: LlmCallable,
    stop_target: str,
) -> str:
    messages = list(state.get("messages") or [])
    variables = dict(state.get("variables") or {})
    for edge in ordered_edges:
        condition = edge["forward_condition"]
        kind = condition["type"]
        if kind == "unconditional":
            return edge["target"]
        if kind == "llm" and llm(messages, condition["sentence"]):
            return edge["target"]
        if kind == "expression":
            try:
                if evaluate(condition["expr"], variables):
                    return edge["target"]
            except ExpressionError:
                continue
    return stop_target


def compile_graph(
    flow: dict[str, Any],
    *,
    llm: LlmCallable,
    tools: Mapping[str, Any] | None = None,
    notifier: NotifierCallable | None = None,
    timer: TimerCallable | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
) -> Any:
    """Validate ``flow`` and compile it into a runnable LangGraph.

    Raises :class:`GraphError` (with every validation message) when the graph
    is invalid. The returned graph exposes the usual ``invoke``/``stream`` API;
    pass ``durability="sync"`` when the process may die mid-run.
    """
    try:
        registry = normalize_registry(tools)
    except ToolRegistryError as exc:
        raise GraphError([f"compile: {exc}"]) from exc
    errors = validate_graph(flow, tools=registry)
    if errors:
        raise GraphError(errors)
    if not callable(llm):
        raise GraphError(["compile: llm must be a callable"])
    if notifier is not None and not callable(notifier):
        raise GraphError(["compile: notifier must be a callable"])

    nodes: dict[str, Any] = flow["nodes"]
    edges: dict[str, Any] = flow["edges"]

    timer_nodes = [
        node_id
        for node_id, node in nodes.items()
        if isinstance(node, dict)
        and (node.get("type") == WAIT_NODE or "on_timeout" in node)
    ]
    if timer_nodes and timer is None:
        raise GraphError(
            [
                f"compile: node {timer_nodes[0]!r} declares a timer; "
                "inject one with compile_graph(timer=...)"
            ]
        )
    if timer is not None and not callable(timer):
        raise GraphError(["compile: timer must be a callable"])

    builder = StateGraph(FlowState)
    stop_target = _stop_target(nodes)
    # A handoff may close before any success end is downstream; give it one so
    # "close" always lands on an outcome=success terminal node.
    close_target = "__handoff_close__"
    while close_target in nodes:
        close_target += "_"
    close_targets: dict[str, str] = {}
    for node_id, node in nodes.items():
        if node.get("type") == HANDOFF_NODE:
            close_targets[node_id] = (
                _downstream_end(nodes, edges, node_id) or close_target
            )
    if any(target == close_target for target in close_targets.values()):
        builder.add_node(close_target, _end_node(close_target))
        builder.add_edge(close_target, END)

    #: Internal node ids: the extra "wait" node behind a handoff/wait node and
    #: the marker a fired timer lands on. Keyed by the document node id.
    internal_ids: dict[str, str] = {}
    for node_id, node in nodes.items():
        node_type = node["type"]
        if node_type == "start":
            builder.add_node(node_id, _start_node(node_id))
        elif node_type == "say":
            entry = None
            if node.get("on_timeout") is not None:
                entry = _internal_id(f"__{node_id}_timeout__", nodes, internal_ids)
                internal_ids[node_id] = entry
                builder.add_node(entry, _timed_out_entry_node())
                builder.add_edge(entry, str(node["on_timeout"]["target"]))
            builder.add_node(
                node_id,
                _say_node(
                    node_id,
                    node["message"]["text"],
                    bool(node.get("wait_for_user_response")),
                    channel=str(node.get("channel") or SAY_CHANNEL_CUSTOMER),
                    notifier=notifier,
                    capture=node.get("capture"),
                    on_timeout=node.get("on_timeout"),
                    timer=timer,
                    timer_entry=entry,
                ),
            )
        elif node_type == WAIT_NODE:
            wait_id = _internal_id(f"__{node_id}_wait__", nodes, internal_ids)
            internal_ids[node_id] = wait_id
            builder.add_node(
                node_id,
                _wait_schedule_node(node_id, node.get("on_timeout"), timer),
            )
            builder.add_node(wait_id, _wait_interrupt_node(node_id))
            # The schedule node commits the timer, then the wait node pauses.
            builder.add_edge(node_id, wait_id)
        elif node_type == "prompt_agent":
            entry = None
            if node.get("on_timeout") is not None:
                entry = _internal_id(f"__{node_id}_timeout__", nodes, internal_ids)
                internal_ids[node_id] = entry
                builder.add_node(entry, _timed_out_entry_node())
                builder.add_edge(entry, str(node["on_timeout"]["target"]))
            builder.add_node(
                node_id,
                _prompt_agent_node(
                    node_id,
                    node.get("additional_prompt", ""),
                    llm,
                    capture=node.get("capture"),
                    on_timeout=node.get("on_timeout"),
                    timer=timer,
                    timer_entry=entry,
                ),
            )
        elif node_type == "tool":
            tool_name = node["tool"]
            builder.add_node(
                node_id,
                _tool_node(
                    node_id,
                    tool_name,
                    node.get("arguments", {}),
                    node.get("result_key", "tool_result"),
                    node.get("on_error", "continue"),
                    registry[tool_name],
                ),
            )
        elif node_type == "update_state":
            builder.add_node(
                node_id, _update_state_node(node_id, node["updates"])
            )
        elif node_type == HANDOFF_NODE:
            wait_id = _internal_id(f"__{node_id}_wait__", nodes, internal_ids)
            internal_ids[node_id] = wait_id
            builder.add_node(
                node_id,
                _handoff_request_node(
                    node_id,
                    node["reason"],
                    node.get("summary_expr"),
                ),
            )
            builder.add_node(wait_id, _handoff_wait_node(node_id))
            # The request node commits state, then the wait node interrupts.
            builder.add_edge(node_id, wait_id)
        else:  # end
            builder.add_node(node_id, _end_node(node_id))

    builder.add_edge(START, START_NODE_ID)
    builder.add_node(stop_target, _stop_node("no_edge_matched"))
    builder.add_edge(stop_target, END)

    for node_id, node in nodes.items():
        ordered_edges = [edges[edge_id] for edge_id in node.get("edge_order", [])]
        if node["type"] == HANDOFF_NODE:
            wait_id = internal_ids[node_id]
            if ordered_edges:
                builder.add_conditional_edges(
                    wait_id,
                    _handoff_route(
                        node_id,
                        ordered_edges,
                        llm,
                        stop_target,
                        close_targets[node_id],
                    ),
                )
            else:
                # No outgoing edge: accepting a handoff has nowhere to go, so
                # the graph finishes at the close target. The validator rejects
                # this shape (it cannot reach an end), but the compiler stays
                # total.
                builder.add_edge(wait_id, close_targets[node_id])
            continue
        if node["type"] == WAIT_NODE:
            builder.add_conditional_edges(
                internal_ids[node_id],
                _wait_route(
                    str(node["on_timeout"]["target"]),
                    ordered_edges,
                    llm,
                    stop_target,
                ),
            )
            continue
        if ordered_edges:
            builder.add_conditional_edges(
                node_id, _route_node(ordered_edges, llm, stop_target)
            )
        elif node["type"] == "end":
            builder.add_edge(node_id, END)

    return builder.compile(checkpointer=checkpointer)

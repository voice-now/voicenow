"""Compile a version-2 agent graph into a LangGraph ``StateGraph``.

Run-2a scope: six node types (``start``, ``say``, ``prompt_agent``, ``tool``,
``update_state``, ``end``), three condition types (``unconditional``, ``llm``,
``expression``), and one checkpointer - the caller supplies it, so production
code keeps using the legacy runtime unless ``FLOW_ENGINE=langgraph`` is read by
an entry point that opts in.

State shape: ``{messages, node_id, variables, stop_reason?, warnings?}``.
``variables`` is carried through untouched unless a ``tool``/``update_state``
node writes to it, ``stop_reason`` records a terminal failure, and ``warnings``
holds non-fatal ``update_state`` notes. ``messages`` is an append-only list of
plain ``{"role", "content"}`` dicts so the checkpoint stays JSON-shaped.

The injected ``llm`` callable is the only model seam. Asked a condition
sentence it returns a bool; asked a ``prompt_agent`` turn it may return the
assistant text (there is still no production model binding, so a non-text
result simply leaves the message list unchanged). It always receives the
conversation messages and the sentence/prompt as arguments.

The injected ``tools`` registry is the only side-effect seam. A ``tool`` node
calls its entry with resolved keyword arguments and writes the result (or a
structured error) into ``variables[result_key]``. Expression conditions are
evaluated by :mod:`src.flow.graph.expr`; they never touch a model.

Crash resume needs ``durability="sync"`` on ``stream``/``invoke``: LangGraph
1.x defaults to ``"async"``, which lets a hard ``os._exit`` in a node outrun the
checkpoint write. The proof script sets it explicitly.
"""
from __future__ import annotations

from typing import Annotated, Any, Callable, Mapping, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from .expr import ExpressionError, evaluate
from .tools import ToolRegistryError, ToolSpec, call_tool, normalize_registry
from .validate import START_NODE_ID, GraphError, validate_graph

#: Base prompt for a ``prompt_agent`` turn. The node's ``additional_prompt`` is
#: appended to this string for that turn only; neither string is persisted.
BASE_PROMPT = "You are the agent handling this conversation."

#: ``llm(messages, sentence_or_prompt) -> bool | str``. Bool for conditions,
#: optional assistant text for a ``prompt_agent`` turn.
LlmCallable = Callable[[list[dict[str, Any]], str], bool | str]


def _append_messages(left: list[dict[str, Any]],
                     right: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [*left, *right]


class FlowState(TypedDict, total=False):
    """LangGraph state for one conversation."""

    messages: Annotated[list[dict[str, Any]], _append_messages]
    node_id: str
    variables: dict[str, Any]
    stop_reason: str
    warnings: list[str]


def _start_node(node_id: str) -> Callable[[FlowState], dict[str, Any]]:
    def run(state: FlowState) -> dict[str, Any]:
        return {"node_id": node_id}

    return run


def _say_node(node_id: str, text: str) -> Callable[[FlowState], dict[str, Any]]:
    def run(state: FlowState) -> dict[str, Any]:
        return {
            "messages": [{"role": "assistant", "content": text}],
            "node_id": node_id,
        }

    return run


def _prompt_agent_node(
    node_id: str, additional_prompt: str, llm: LlmCallable
) -> Callable[[FlowState], dict[str, Any]]:
    turn_prompt = BASE_PROMPT
    if additional_prompt:
        turn_prompt = f"{BASE_PROMPT}\n\n{additional_prompt}"

    def run(state: FlowState) -> dict[str, Any]:
        messages = list(state.get("messages") or [])
        # The system prompt lives on this turn's copy only, never in state.
        turn = [{"role": "system", "content": turn_prompt}, *messages]
        reply = llm(turn, turn_prompt)
        update: dict[str, Any] = {"node_id": node_id}
        if isinstance(reply, str) and reply:
            update["messages"] = [{"role": "assistant", "content": reply}]
        return update

    return run


def _end_node(node_id: str) -> Callable[[FlowState], dict[str, Any]]:
    def run(state: FlowState) -> dict[str, Any]:
        return {"node_id": node_id}

    return run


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


def _route_node(
    ordered_edges: list[dict[str, Any]], llm: LlmCallable, stop_target: str
) -> Callable[[FlowState], str]:
    def route(state: FlowState) -> str:
        # A tool node with on_error="stop" already recorded why it stopped.
        if state.get("stop_reason"):
            return END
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
                    # An expression that cannot be evaluated is a false edge;
                    # later edges in edge_order still get their turn.
                    continue
        # Validator guarantees every node reaches an end, but a false
        # condition has no target; record why and finish instead of raising.
        return stop_target

    return route


def _stop_target(node_ids: Mapping[str, Any]) -> str:
    """Internal node id for ``no_edge_matched``, unique in this document."""
    internal = "__flow_no_edge_matched__"
    while internal in node_ids:
        internal += "_"
    return internal


def compile_graph(
    flow: dict[str, Any],
    *,
    llm: LlmCallable,
    tools: Mapping[str, Any] | None = None,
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

    nodes: dict[str, Any] = flow["nodes"]
    edges: dict[str, Any] = flow["edges"]

    builder = StateGraph(FlowState)
    stop_target = _stop_target(nodes)
    for node_id, node in nodes.items():
        node_type = node["type"]
        if node_type == "start":
            builder.add_node(node_id, _start_node(node_id))
        elif node_type == "say":
            builder.add_node(node_id, _say_node(node_id, node["message"]["text"]))
        elif node_type == "prompt_agent":
            builder.add_node(
                node_id,
                _prompt_agent_node(node_id, node.get("additional_prompt", ""), llm),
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
        else:  # end
            builder.add_node(node_id, _end_node(node_id))

    builder.add_edge(START, START_NODE_ID)
    builder.add_node(stop_target, _stop_node("no_edge_matched"))
    builder.add_edge(stop_target, END)

    for node_id, node in nodes.items():
        ordered_edges = [edges[edge_id] for edge_id in node.get("edge_order", [])]
        if ordered_edges:
            builder.add_conditional_edges(
                node_id, _route_node(ordered_edges, llm, stop_target)
            )
        elif node["type"] == "end":
            builder.add_edge(node_id, END)

    return builder.compile(checkpointer=checkpointer)

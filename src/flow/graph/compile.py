"""Compile a version-2 agent graph into a LangGraph ``StateGraph``.

Run-1 scope: four node types (``start``, ``say``, ``prompt_agent``, ``end``),
two condition types (``unconditional``, ``llm``), and one checkpointer - the
caller supplies it, so production code keeps using the legacy runtime unless
``FLOW_ENGINE=langgraph`` is read by an entry point that opts in.

State shape is fixed: ``{messages, node_id, variables}``. ``variables`` is
carried through untouched (it stays empty unless the caller seeds it), and
``messages`` is an append-only list of plain ``{"role", "content"}`` dicts so
the checkpoint stays JSON-shaped.

The injected ``llm`` callable is the only model seam. Asked a condition
sentence it returns a bool; asked a ``prompt_agent`` turn it may return the
assistant text (run 1 has no production model binding, so a non-text result
simply leaves the message list unchanged). It always receives the conversation
messages and the sentence/prompt as arguments.

Crash resume needs ``durability="sync"`` on ``stream``/``invoke``: LangGraph
1.x defaults to ``"async"``, which lets a hard ``os._exit`` in a node outrun the
checkpoint write. The proof script sets it explicitly.
"""
from __future__ import annotations

from typing import Annotated, Any, Callable, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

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


def _route_node(
    ordered_edges: list[dict[str, Any]], llm: LlmCallable
) -> Callable[[FlowState], str]:
    def route(state: FlowState) -> str:
        messages = list(state.get("messages") or [])
        for edge in ordered_edges:
            condition = edge["forward_condition"]
            if condition["type"] == "unconditional":
                return edge["target"]
            if llm(messages, condition["sentence"]):
                return edge["target"]
        # Validator guarantees every node reaches an end, but a false llm
        # condition has no target; finish instead of looping or raising.
        return END

    return route


def compile_graph(
    flow: dict[str, Any],
    *,
    llm: LlmCallable,
    checkpointer: BaseCheckpointSaver | None = None,
) -> Any:
    """Validate ``flow`` and compile it into a runnable LangGraph.

    Raises :class:`GraphError` (with every validation message) when the graph
    is invalid. The returned graph exposes the usual ``invoke``/``stream`` API;
    pass ``durability="sync"`` when the process may die mid-run.
    """
    errors = validate_graph(flow)
    if errors:
        raise GraphError(errors)
    if not callable(llm):
        raise GraphError(["compile: llm must be a callable"])

    nodes: dict[str, Any] = flow["nodes"]
    edges: dict[str, Any] = flow["edges"]

    builder = StateGraph(FlowState)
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
        else:  # end
            builder.add_node(node_id, _end_node(node_id))

    builder.add_edge(START, START_NODE_ID)

    for node_id, node in nodes.items():
        ordered_edges = [edges[edge_id] for edge_id in node.get("edge_order", [])]
        if ordered_edges:
            builder.add_conditional_edges(node_id, _route_node(ordered_edges, llm))
        elif node["type"] == "end":
            builder.add_edge(node_id, END)

    return builder.compile(checkpointer=checkpointer)

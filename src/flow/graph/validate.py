"""Semantic validator for the version-2 agent graph (run 2b, extended in 2c1).

The JSON document describes the whole conversation; this module enforces the
rules JSON Schema cannot express: exactly one well-named start, at least one
end, edges that point at real nodes, complete ``edge_order`` lists, run-1
condition/message modes plus the run-2a ``tool``/``update_state`` nodes and
closed expression conditions, injected tool names, and reachability in both
directions.

Run 2c1 adds two conversation behaviours to the same document: a
``prompt_agent``/``say`` node may ``capture`` answers with the legacy extractor,
and a ``say`` node may address the ``team`` instead of the customer.

Run 2c2 adds ``wait`` and the ``on_timeout`` timer field. A ``wait`` node is a
pause with a mandatory timer, and any of ``wait``/``say``/``prompt_agent`` may
declare ``on_timeout: {after: {amount, unit}, target}``. The timer itself is
scheduled by the adapter's injected scheduler; this module only enforces that
the duration is a positive integer with a known unit and that the target is a
node, and it lets a timeout target satisfy reachability the same way an edge
does.

Run 4a adds the editor's optional ``position: {x, y}`` to every node. It is
layout metadata only: absent means "lay it out", present means two finite
numbers and no other keys, and it never affects execution.

Pure functions only: no I/O, no model calls, no LangGraph import. The compiler
calls :func:`validate_graph` before it builds anything, so an invalid graph can
never reach the adapter.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

from .expr import ExpressionError, validate_expression

#: Node types implemented so far. Anything else is rejected by name.
NODE_TYPES: tuple[str, ...] = (
    "start",
    "say",
    "wait",
    "prompt_agent",
    "tool",
    "update_state",
    "handoff",
    "end",
)

#: Conditions the compiler can evaluate in run 2b.
CONDITIONS: tuple[str, ...] = ("unconditional", "llm", "expression")

#: Kept as a compatibility name for callers that imported the run-1 tuple.
RUN1_CONDITIONS: tuple[str, ...] = CONDITIONS

#: Conditions that parse but are reserved for a later run.
DEFERRED_CONDITIONS: tuple[str, ...] = ()

#: The one start node id required by the graph model.
START_NODE_ID = "start_node"

#: Say modes the compiler implements in run 2b.
RUN1_SAY_MODES: tuple[str, ...] = ("literal",)

#: Who a ``say`` node speaks to. ``customer`` is the default channel.
SAY_CHANNEL_CUSTOMER = "customer"
SAY_CHANNEL_TEAM = "team"
SAY_CHANNELS: tuple[str, ...] = (SAY_CHANNEL_CUSTOMER, SAY_CHANNEL_TEAM)

#: Node types that can read fields from the incoming user message.
CAPTURE_NODE_TYPES: tuple[str, ...] = ("say", "prompt_agent")

#: Field kinds the legacy extractor in ``src.flow.runtime`` understands.
#: ``text`` and ``phone`` are accepted but deliberately never guessed.
CAPTURE_KINDS: tuple[str, ...] = (
    "text",
    "number",
    "date",
    "time",
    "choice",
    "yesno",
    "phone",
)

#: Maximum assignments in one ``update_state`` node.
MAX_UPDATE_STATE_ASSIGNMENTS = 50

#: The two failure policies for a ``tool`` node.
TOOL_ON_ERROR: tuple[str, ...] = ("continue", "stop")

#: The two decisions a human can make at a ``handoff`` interrupt.
HANDOFF_DECISIONS: tuple[str, ...] = ("accept", "close")

#: Units a relative ``on_timeout.after`` duration accepts (no cron parser).
TIMEOUT_UNITS: tuple[str, ...] = ("second", "minute", "hour", "day")

#: Node types that may declare ``on_timeout``.
TIMEOUT_NODE_TYPES: tuple[str, ...] = ("wait", "say", "prompt_agent")

#: The only keys a ``position`` may carry: the editor's world coordinates.
POSITION_KEYS: tuple[str, ...] = ("x", "y")


class GraphError(ValueError):
    """The graph document is invalid; ``errors`` holds every message."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = list(errors)


def _outgoing(edges: dict[str, Any], node_id: str) -> list[str]:
    """Edge ids whose source is ``node_id``, in document order."""
    return [
        edge_id
        for edge_id, edge in edges.items()
        if isinstance(edge, dict) and edge.get("source") == node_id
    ]


def _check_structure(flow: Any) -> tuple[list[str], dict[str, Any], dict[str, Any]]:
    errors: list[str] = []
    if not isinstance(flow, dict):
        return ["graph: expected a JSON object"], {}, {}
    version = flow.get("version")
    if version != 2:
        errors.append(f"graph.version: must be 2, got {version!r}")
    nodes = flow.get("nodes")
    edges = flow.get("edges")
    if not isinstance(nodes, dict) or not nodes:
        errors.append("graph.nodes: expected a non-empty object of nodes")
        nodes = {}
    if not isinstance(edges, dict):
        errors.append("graph.edges: expected an object of edges")
        edges = {}
    if "nodes" not in flow:
        errors.append("graph: missing required key 'nodes'")
    if "edges" not in flow:
        errors.append("graph: missing required key 'edges'")
    return errors, nodes, edges


def _check_nodes(
    nodes: dict[str, Any], tools: Mapping[str, Any] | None
) -> tuple[list[str], list[str], list[str]]:
    errors: list[str] = []
    start_ids: list[str] = []
    end_ids: list[str] = []
    for node_id, node in nodes.items():
        if not isinstance(node_id, str) or not node_id:
            errors.append(f"graph.nodes: node id {node_id!r} must be a non-empty string")
            continue
        if not isinstance(node, dict):
            errors.append(f"node {node_id!r}: expected an object")
            continue
        node_type = node.get("type")
        if node_type not in NODE_TYPES:
            errors.append(
                f"node {node_id!r}: unknown node type {node_type!r}; "
                f"run 2b implements {', '.join(NODE_TYPES)}"
            )
            continue
        if "position" in node:
            errors.extend(_check_position(node_id, node.get("position")))
        if "capture" in node and node_type not in CAPTURE_NODE_TYPES:
            errors.append(
                f"node {node_id!r}: capture is not supported on node type "
                f"{node_type!r}; supported on {', '.join(CAPTURE_NODE_TYPES)}"
            )
        if "on_timeout" in node:
            errors.extend(_check_timeout(node_id, node, nodes, node_type))
        elif node_type == "wait":
            errors.append(
                f"node {node_id!r}: wait requires on_timeout.after "
                "(a wait without a timer is not allowed)"
            )
        if node_type == "start":
            start_ids.append(node_id)
        elif node_type == "end":
            end_ids.append(node_id)
        elif node_type == "say":
            errors.extend(_check_say(node_id, node))
            errors.extend(_check_capture(node_id, node))
        elif node_type == "prompt_agent":
            additional = node.get("additional_prompt", "")
            if not isinstance(additional, str):
                errors.append(f"node {node_id!r}: additional_prompt must be a string")
            errors.extend(_check_capture(node_id, node))
        elif node_type == "tool":
            errors.extend(_check_tool(node_id, node, tools))
        elif node_type == "update_state":
            errors.extend(_check_update_state(node_id, node))
        elif node_type == "handoff":
            errors.extend(_check_handoff(node_id, node))
    return errors, start_ids, end_ids


def _check_position(node_id: str, position: Any) -> list[str]:
    """``position`` is optional, but when present it is exactly two finite numbers.

    The editor writes integers after snapping to its grid; the validator accepts
    any finite number because the document belongs to the tenant, and rounding
    is the editor's job. A boolean is not a number here even though Python's
    ``bool`` is an ``int``.
    """
    if not isinstance(position, dict):
        return [f"node {node_id!r}: position must be an object with x and y"]
    errors: list[str] = []
    unknown = sorted(set(position) - set(POSITION_KEYS))
    if unknown:
        errors.append(
            f"node {node_id!r}: position has unknown key(s) "
            f"{', '.join(repr(key) for key in unknown)}; only x and y are allowed"
        )
    for key in POSITION_KEYS:
        value = position.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append(
                f"node {node_id!r}: position.{key} must be a finite number, "
                f"got {value!r}"
            )
        elif isinstance(value, float) and not math.isfinite(value):
            errors.append(
                f"node {node_id!r}: position.{key} must be a finite number, "
                f"got {value!r}"
            )
    return errors


def _check_timeout(
    node_id: str, node: dict[str, Any], nodes: dict[str, Any], node_type: Any
) -> list[str]:
    """``on_timeout`` is a relative duration plus an existing target node."""
    if node_type not in TIMEOUT_NODE_TYPES:
        return [
            f"node {node_id!r}: on_timeout is not supported on node type "
            f"{node_type!r}; supported on {', '.join(TIMEOUT_NODE_TYPES)}"
        ]
    on_timeout = node.get("on_timeout")
    if not isinstance(on_timeout, dict):
        return [f"node {node_id!r}: on_timeout must be an object"]
    errors: list[str] = []
    after = on_timeout.get("after")
    if not isinstance(after, dict):
        errors.append(
            f"node {node_id!r}: on_timeout.after must be an object with amount and unit"
        )
    else:
        amount = after.get("amount")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            errors.append(
                f"node {node_id!r}: on_timeout.after.amount must be a positive "
                f"integer, got {amount!r}"
            )
        unit = after.get("unit")
        if unit not in TIMEOUT_UNITS:
            errors.append(
                f"node {node_id!r}: on_timeout.after.unit must be one of "
                f"{', '.join(TIMEOUT_UNITS)}, got {unit!r}"
            )
    target = on_timeout.get("target")
    if not isinstance(target, str) or not target:
        errors.append(f"node {node_id!r}: on_timeout.target must be an existing node id")
    elif target not in nodes:
        errors.append(f"node {node_id!r}: on_timeout.target {target!r} is not a node")
    return errors


def _check_tool(
    node_id: str, node: dict[str, Any], tools: Mapping[str, Any] | None
) -> list[str]:
    errors: list[str] = []
    name = node.get("tool")
    if not isinstance(name, str) or not name:
        errors.append(f"node {node_id!r}: tool node requires a non-empty 'tool' name")
    elif tools is not None and name not in tools:
        known = ", ".join(sorted(tools)) or "none"
        errors.append(
            f"node {node_id!r}: unknown tool {name!r}; "
            f"the injected registry has {known}"
        )
    arguments = node.get("arguments", {})
    if not isinstance(arguments, dict):
        errors.append(f"node {node_id!r}: tool arguments must be an object")
    result_key = node.get("result_key", "tool_result")
    if not isinstance(result_key, str) or not result_key:
        errors.append(
            f"node {node_id!r}: tool result_key must be a non-empty string"
        )
    on_error = node.get("on_error", "continue")
    if on_error not in TOOL_ON_ERROR:
        errors.append(
            f"node {node_id!r}: tool on_error must be one of "
            f"{', '.join(TOOL_ON_ERROR)}, got {on_error!r}"
        )
    return errors


def _check_update_state(node_id: str, node: dict[str, Any]) -> list[str]:
    updates = node.get("updates")
    if not isinstance(updates, list):
        return [f"node {node_id!r}: update_state requires an 'updates' array"]
    if len(updates) > MAX_UPDATE_STATE_ASSIGNMENTS:
        return [
            f"node {node_id!r}: update_state allows at most "
            f"{MAX_UPDATE_STATE_ASSIGNMENTS} updates, got {len(updates)}"
        ]
    errors: list[str] = []
    for index, update in enumerate(updates):
        if not isinstance(update, dict):
            errors.append(
                f"node {node_id!r}: update {index} must be an object"
            )
            continue
        key = update.get("key")
        if not isinstance(key, str) or not key:
            errors.append(
                f"node {node_id!r}: update {index} requires a non-empty 'key'"
            )
        if "expr" not in update:
            errors.append(f"node {node_id!r}: update {index} requires an 'expr'")
            continue
        try:
            validate_expression(update["expr"])
        except ExpressionError as exc:
            errors.append(f"node {node_id!r}: update {index}: {exc}")
    return errors


def _check_say(node_id: str, node: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    message = node.get("message")
    if not isinstance(message, dict):
        return [f"node {node_id!r}: say requires a message object"]
    mode = message.get("mode")
    if mode not in RUN1_SAY_MODES:
        if mode == "prompt":
            errors.append(
                f"node {node_id!r}: say message mode 'prompt' is not supported "
                "until run 2; run 1 allows 'literal' only"
            )
        else:
            errors.append(
                f"node {node_id!r}: unknown say message mode {mode!r}; "
                "run 1 allows 'literal' only"
            )
    if mode == "literal" and not isinstance(message.get("text"), str):
        errors.append(f"node {node_id!r}: say message with mode 'literal' requires text")
    wait = node.get("wait_for_user_response")
    if wait is not None and not isinstance(wait, bool):
        errors.append(
            f"node {node_id!r}: wait_for_user_response must be a boolean, "
            f"got {wait!r}"
        )
    channel = node.get("channel", SAY_CHANNEL_CUSTOMER)
    if channel not in SAY_CHANNELS:
        errors.append(
            f"node {node_id!r}: channel must be one of "
            f"{', '.join(SAY_CHANNELS)}, got {channel!r}"
        )
    return errors


def _check_capture(node_id: str, node: dict[str, Any]) -> list[str]:
    """Every capture entry is a field definition the legacy extractor reads."""
    capture = node.get("capture")
    if capture is None:
        return []
    if not isinstance(capture, list):
        return [f"node {node_id!r}: capture must be an array of field objects"]
    errors: list[str] = []
    keys: set[str] = set()
    for index, item in enumerate(capture):
        if not isinstance(item, dict):
            errors.append(f"node {node_id!r}: capture {index} must be an object")
            continue
        key = item.get("key")
        if not isinstance(key, str) or not key:
            errors.append(
                f"node {node_id!r}: capture {index} requires a non-empty 'key'"
            )
        elif key in keys:
            errors.append(f"node {node_id!r}: capture repeats key {key!r}")
        else:
            keys.add(key)
        # ``kind`` is the graph spelling; ``type`` is the legacy field spelling.
        kind = item.get("kind") or item.get("type")
        if not isinstance(kind, str) or kind not in CAPTURE_KINDS:
            errors.append(
                f"node {node_id!r}: capture {index} kind must be one of "
                f"{', '.join(CAPTURE_KINDS)}, got {kind!r}"
            )
        options = item.get("options")
        if options is not None and not isinstance(options, list):
            errors.append(
                f"node {node_id!r}: capture {index} options must be an array"
            )
    return errors


def _check_handoff(node_id: str, node: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    reason = node.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        errors.append(f"node {node_id!r}: handoff requires a non-empty 'reason'")
    if "summary_expr" in node:
        try:
            validate_expression(node["summary_expr"])
        except ExpressionError as exc:
            errors.append(f"node {node_id!r}: handoff summary_expr: {exc}")
    return errors


def _check_edges(edges: dict[str, Any], nodes: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    pairs: dict[tuple[str, str], str] = {}
    for edge_id, edge in edges.items():
        if not isinstance(edge_id, str) or not edge_id:
            errors.append(f"graph.edges: edge id {edge_id!r} must be a non-empty string")
            continue
        if not isinstance(edge, dict):
            errors.append(f"edge {edge_id!r}: expected an object")
            continue
        source = edge.get("source")
        target = edge.get("target")
        if not isinstance(source, str) or not source:
            errors.append(f"edge {edge_id!r}: source must be a non-empty string")
            source = None
        elif source not in nodes:
            errors.append(f"edge {edge_id!r}: source {source!r} is not a node")
        if not isinstance(target, str) or not target:
            errors.append(f"edge {edge_id!r}: target must be a non-empty string")
            target = None
        elif target not in nodes:
            errors.append(f"edge {edge_id!r}: target {target!r} is not a node")
        if source is not None and source == target:
            errors.append(f"edge {edge_id!r}: self edges are not allowed ({source!r} -> {target!r})")
        if source is None or target is None:
            continue
        pair = (source, target)
        if pair in pairs:
            errors.append(
                f"edge {edge_id!r}: duplicate edge {pairs[pair]!r} already connects "
                f"{source!r} -> {target!r}"
            )
        else:
            pairs[pair] = edge_id
        errors.extend(_check_condition(edge_id, edge))
    return errors


def _check_condition(edge_id: str, edge: dict[str, Any]) -> list[str]:
    condition = edge.get("forward_condition")
    if not isinstance(condition, dict):
        return [f"edge {edge_id!r}: forward_condition must be an object"]
    kind = condition.get("type")
    if kind not in CONDITIONS:
        return [
            f"edge {edge_id!r}: unknown condition type {kind!r}; "
            f"run 2b allows {', '.join(CONDITIONS)}"
        ]
    if kind == "llm" and not isinstance(condition.get("sentence"), str):
        return [f"edge {edge_id!r}: llm condition requires a sentence string"]
    if kind == "llm" and not condition["sentence"].strip():
        return [f"edge {edge_id!r}: llm condition sentence must not be empty"]
    if kind == "expression":
        if "expr" not in condition:
            return [f"edge {edge_id!r}: expression condition requires an 'expr'"]
        try:
            validate_expression(condition["expr"])
        except ExpressionError as exc:
            return [f"edge {edge_id!r}: {exc}"]
    return []


def _check_edge_order(nodes: dict[str, Any], edges: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for node_id, node in nodes.items():
        if not isinstance(node, dict) or node.get("type") not in NODE_TYPES:
            continue
        declared = node.get("edge_order", [])
        if not isinstance(declared, list):
            errors.append(f"node {node_id!r}: edge_order must be an array of edge ids")
            continue
        if any(not isinstance(edge_id, str) for edge_id in declared):
            errors.append(f"node {node_id!r}: edge_order must contain edge id strings only")
            continue
        duplicates = sorted({edge_id for edge_id in declared if declared.count(edge_id) > 1})
        if duplicates:
            errors.append(
                f"node {node_id!r}: edge_order repeats {', '.join(repr(e) for e in duplicates)}"
            )
        expected = _outgoing(edges, node_id)
        missing = [edge_id for edge_id in expected if edge_id not in declared]
        unknown = [
            edge_id
            for edge_id in declared
            if edge_id not in expected
        ]
        if missing:
            errors.append(
                f"node {node_id!r}: edge_order is missing outgoing edge(s) "
                + ", ".join(repr(e) for e in missing)
            )
        if unknown:
            errors.append(
                f"node {node_id!r}: edge_order lists edge(s) that are not outgoing "
                "from this node: " + ", ".join(repr(e) for e in unknown)
            )
    return errors


def _reachable(start: str, adjacency: dict[str, list[str]]) -> set[str]:
    seen = {start}
    stack = [start]
    while stack:
        current = stack.pop()
        for neighbour in adjacency.get(current, []):
            if neighbour not in seen:
                seen.add(neighbour)
                stack.append(neighbour)
    return seen


def _check_reachability(nodes: dict[str, Any], edges: dict[str, Any],
                        end_ids: list[str]) -> list[str]:
    adjacency: dict[str, list[str]] = {node_id: [] for node_id in nodes}
    reverse: dict[str, list[str]] = {node_id: [] for node_id in nodes}
    for edge in edges.values():
        if not isinstance(edge, dict):
            continue
        source, target = edge.get("source"), edge.get("target")
        if source in adjacency and target in adjacency:
            adjacency[source].append(target)
            reverse[target].append(source)
    # A timer is a route too: a timeout target may be reachable only through
    # ``on_timeout``, and the node that owns the timer can finish through it.
    for node_id, node in nodes.items():
        if not isinstance(node, dict):
            continue
        on_timeout = node.get("on_timeout")
        target = on_timeout.get("target") if isinstance(on_timeout, dict) else None
        if isinstance(target, str) and target in adjacency:
            adjacency[node_id].append(target)
            reverse[target].append(node_id)

    reachable = _reachable(START_NODE_ID, adjacency)
    can_finish: set[str] = set()
    stack = list(end_ids)
    can_finish.update(end_ids)
    while stack:
        current = stack.pop()
        for previous in reverse.get(current, []):
            if previous not in can_finish:
                can_finish.add(previous)
                stack.append(previous)

    errors: list[str] = []
    for node_id in nodes:
        if node_id not in reachable:
            errors.append(f"node {node_id!r}: unreachable from {START_NODE_ID!r}")
        if node_id not in can_finish:
            errors.append(f"node {node_id!r}: cannot reach an end node")
    return errors


def validate_graph(
    flow: Any, *, tools: Mapping[str, Any] | None = None
) -> list[str]:
    """Return every validation message; ``[]`` means the graph is valid.

    ``tools`` is the injected registry. When it is supplied every ``tool`` node
    name must exist in it; when it is ``None`` names are structurally checked
    but not resolved (callers without a registry can still lint the document).
    """
    errors, nodes, edges = _check_structure(flow)

    node_errors, start_ids, end_ids = _check_nodes(nodes, tools)
    errors.extend(node_errors)

    if len(start_ids) != 1:
        errors.append(
            f"graph: exactly one start node is required, found {len(start_ids)}"
        )
    if START_NODE_ID not in nodes:
        errors.append(f"graph: the start node must be named {START_NODE_ID!r}")
    elif not isinstance(nodes[START_NODE_ID], dict) or nodes[START_NODE_ID].get("type") != "start":
        errors.append(f"graph: node {START_NODE_ID!r} must have type 'start'")
    if not end_ids:
        errors.append("graph: at least one end node is required")

    errors.extend(_check_edges(edges, nodes))
    errors.extend(_check_edge_order(nodes, edges))

    # Reachability only makes sense once the structure itself is sound; the
    # structural messages above are the actionable ones for a malformed graph.
    if not errors:
        errors.extend(_check_reachability(nodes, edges, end_ids))
    return errors

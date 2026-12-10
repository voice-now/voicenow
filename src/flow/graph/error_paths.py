"""Map :mod:`src.flow.graph.validate` messages onto the field that owns them.

The validator speaks in sentences (``node 'greet': channel must be one of ...``)
because people read them in logs. The graph form editor needs a stable pointer
instead, so it can put the message next to the field the tenant is editing.

This module is the one adapter between the two. It reads the document only to
resolve a node id or edge id to its position, so the path always matches the
document that was sent: ``nodes[<index>]`` indexes the node object in its own
JSON order (the order the client sent), and ``nodes[<i>].edges[<j>]`` indexes
the edge among that node's outgoing edges, in document order.

Pure function, no I/O. The message text is returned unchanged - only the path
is new - so a message can still be read on its own in a log or a test.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

_NODE_PREFIX = re.compile(r"^node ('(?:[^']*)'|\"(?:[^\"]*)\"): (.*)$")
_EDGE_PREFIX = re.compile(r"^edge ('(?:[^']*)'|\"(?:[^\"]*)\"): (.*)$")

#: ``node 'id': body`` -> field path inside that node. First match wins, so the
#: more specific bodies come first.
_NODE_FIELDS: tuple[tuple[str, str], ...] = (
    (r"unknown node type", "type"),
    (r"position\.x", "position.x"),
    (r"position\.y", "position.y"),
    (r"position has unknown key", "position"),
    (r"position must be an object", "position"),
    (r"capture is not supported", "capture"),
    (r"on_timeout is not supported", "on_timeout"),
    (r"wait requires on_timeout", "on_timeout"),
    (r"on_timeout must be an object", "on_timeout"),
    (r"on_timeout\.after must be", "on_timeout.after"),
    (r"on_timeout\.after\.amount", "on_timeout.after.amount"),
    (r"on_timeout\.after\.unit", "on_timeout.after.unit"),
    (r"on_timeout\.target", "on_timeout.target"),
    (r"tool node requires", "tool"),
    (r"unknown tool", "tool"),
    (r"tool arguments", "arguments"),
    (r"tool result_key", "result_key"),
    (r"tool on_error", "on_error"),
    (r"update (\d+) must be an object", r"updates[\1]"),
    (r"update (\d+) requires a non-empty 'key'", r"updates[\1].key"),
    (r"update (\d+) requires an 'expr'", r"updates[\1].expr"),
    (r"update (\d+):", r"updates[\1].expr"),
    (r"update_state requires", "updates"),
    (r"update_state allows at most", "updates"),
    (r"say requires a message object", "message"),
    (r"say message with mode 'literal' requires text", "message.text"),
    (r"say message mode", "message.mode"),
    (r"unknown say message mode", "message.mode"),
    (r"wait_for_user_response", "wait_for_user_response"),
    (r"channel must be one of", "channel"),
    (r"capture must be an array", "capture"),
    (r"capture (\d+) must be an object", r"capture[\1]"),
    (r"capture (\d+) requires a non-empty 'key'", r"capture[\1].key"),
    (r"capture (\d+) kind must be one of", r"capture[\1].kind"),
    (r"capture (\d+) options must be an array", r"capture[\1].options"),
    (r"additional_prompt", "additional_prompt"),
    (r"handoff requires", "reason"),
    (r"handoff summary_expr", "summary_expr"),
    (r"edge_order", "edge_order"),
    (r"unreachable from", "edges"),
    (r"cannot reach an end node", "edges"),
)

#: ``edge 'id': body`` -> field path inside that edge.
_EDGE_FIELDS: tuple[tuple[str, str], ...] = (
    (r"source must be", "source"),
    (r"source .* is not a node", "source"),
    (r"target must be", "target"),
    (r"target .* is not a node", "target"),
    (r"self edges are not allowed", "target"),
    (r"duplicate edge", "target"),
    (r"forward_condition must be an object", "forward_condition"),
    (r"unknown condition type", "forward_condition.type"),
    (r"llm condition requires", "forward_condition.sentence"),
    (r"llm condition sentence", "forward_condition.sentence"),
    (r"expression condition requires", "forward_condition.expr"),
)

_CAPTURE_REPEAT = re.compile(r"^capture repeats key ('(?:[^']*)'|\"(?:[^\"]*)\"|\S+)")


def _field(rules: tuple[tuple[str, str], ...], body: str) -> str:
    for pattern, template in rules:
        match = re.match(pattern, body)
        if match:
            return match.expand(template)
    return ""


def _unquote(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] and token[0] in "'\"":
        return token[1:-1]
    return token


def _node_path(
    document: Mapping[str, Any], node_id: str, body: str
) -> str:
    nodes = document.get("nodes") if isinstance(document.get("nodes"), dict) else {}
    ids = list(nodes)
    if node_id not in nodes:
        return "nodes"
    field = _field(_NODE_FIELDS, body)
    if not field and body.startswith("capture repeats key"):
        # The message carries the duplicated key, not its position; the node
        # still has it, so the pointer can name the exact row.
        match = _CAPTURE_REPEAT.match(body)
        capture = nodes[node_id].get("capture") if isinstance(nodes[node_id], dict) else None
        key = _unquote(match.group(1)) if match else ""
        for index, item in enumerate(capture if isinstance(capture, list) else []):
            if isinstance(item, dict) and item.get("key") == key:
                return f"nodes[{ids.index(node_id)}].capture[{index}].key"
    path = f"nodes[{ids.index(node_id)}]"
    return f"{path}.{field}" if field else path


def _edge_path(document: Mapping[str, Any], edge_id: str, body: str) -> str:
    edges = document.get("edges") if isinstance(document.get("edges"), dict) else {}
    nodes = document.get("nodes") if isinstance(document.get("nodes"), dict) else {}
    edge = edges.get(edge_id)
    if not isinstance(edge, dict):
        return "edges"
    source = edge.get("source")
    if not isinstance(source, str) or source not in nodes:
        return "edges"
    outgoing = [
        key
        for key, candidate in edges.items()
        if isinstance(candidate, dict) and candidate.get("source") == source
    ]
    index = outgoing.index(edge_id) if edge_id in outgoing else 0
    field = _field(_EDGE_FIELDS, body)
    if not field and "expression" in body:
        field = "forward_condition.expr"
    path = f"nodes[{list(nodes).index(source)}].edges[{index}]"
    return f"{path}.{field}" if field else path


def graph_error_paths(
    document: Mapping[str, Any] | None, messages: list[str]
) -> list[dict[str, str]]:
    """``[{"path", "message"}]`` for every validator message, in order."""
    doc: Mapping[str, Any] = document if isinstance(document, Mapping) else {}
    found: list[dict[str, str]] = []
    for message in messages:
        text = str(message)
        node = _NODE_PREFIX.match(text)
        edge = _EDGE_PREFIX.match(text)
        if node:
            path = _node_path(doc, _unquote(node.group(1)), node.group(2))
        elif edge:
            path = _edge_path(doc, _unquote(edge.group(1)), edge.group(2))
        elif text.startswith("graph.version"):
            path = "version"
        elif text.startswith("graph.nodes"):
            path = "nodes"
        elif text.startswith("graph.edges"):
            path = "edges"
        else:
            path = "graph"
        found.append({"path": path, "message": text})
    return found


__all__ = ["graph_error_paths"]

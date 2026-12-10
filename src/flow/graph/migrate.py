"""Convert the step-list format and version-1 need flows to a version-2 graph.

Two source shapes exist in the tree and both are handled here, because a
tenant's published conversation can be either:

``steps``
    An automation version (or a template's step tree): ``{"steps": [...]}``
    whose steps use the nine catalogue types in :data:`STEP_TYPES`. This is the
    step-list runtime the graph engine is meant to replace.

``needs``
    A version-1 agent flow (``{"version": 1, "template", "needs", "rules"}``),
    which is what :func:`src.flow.schema.build_flow` produces for the four
    catalogue templates. It has no step list, so the conversion projects each
    enabled need onto a branch junction plus its action node. The parts that
    cannot be mechanical - chiefly *who sets* ``detected_need`` - are returned
    as ``needs-human-decision`` entries instead of being guessed.

The converter is pure and deterministic as long as the clock is passed in. Run
2c3 maps the legacy time fields onto the graph:

``wait``
    ``mode``/``amount``/``unit`` (or an absolute ISO ``at``) become a ``wait``
    node whose ``on_timeout.after`` holds the delay and whose ``on_timeout.target``
    is the next step, so the conversation pauses instead of running through.

``ask``
    ``timeout``/``timeoutUnit`` become ``on_timeout`` on the ``prompt_agent``
    node, targeting the step's own "no answer" lane. Without that lane the
    migration records a ``needs-human-decision`` instead of inventing one, and
    an absolute ``at`` that is already past (or a duration in an unknown unit)
    is reported rather than guessed.

Every node keeps a stable, human-readable id (the source step/need id when it is
a valid node name) and records its source position as ``x-legacy-step``;
converted nodes also carry ``x-legacy-type`` so the audit trail survives even
when a node type is a junction. Running the converter on its own output is a
no-op.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from .validate import SAY_CHANNEL_TEAM, START_NODE_ID, validate_graph

#: The nine step-list types and their graph node mapping.
STEP_TYPES: tuple[str, ...] = (
    "message",
    "ask",
    "notify",
    "wait",
    "branch",
    "hours",
    "update",
    "webhook",
    "run",
)

END_NODE_ID = "end_node"

#: Branch operators the expression language can evaluate.
SUPPORTED_OPS: tuple[str, ...] = ("eq", "neq", "lte", "gte", "has")

#: Legacy duration units (the Indonesian catalogue) plus the graph's own units.
DURATION_UNITS: dict[str, str] = {
    "detik": "second",
    "menit": "minute",
    "jam": "hour",
    "hari": "day",
    "second": "second",
    "minute": "minute",
    "hour": "hour",
    "day": "day",
}

#: Seconds per ``on_timeout.after.unit``.
_UNIT_SECONDS: dict[str, int] = {
    "second": 1,
    "minute": 60,
    "hour": 3600,
    "day": 86400,
}

#: The ask timeout unit the step runtime assumes when the step omits one.
ASK_DEFAULT_UNIT = "jam"

#: Ask step answer types mapped to the field kinds the legacy extractor reads.
ASK_CAPTURE_KINDS: dict[str, str] = {
    "choice": "choice",
    "yesno": "yesno",
    "number": "number",
    "rating": "number",
    "date": "date",
    "time": "time",
    "text": "text",
}

_NODE_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_INVALID = re.compile(r"[^A-Za-z0-9_]+")


class MigrationError(ValueError):
    """The source document cannot be converted into a valid graph."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = list(errors)


@dataclass
class MigrationResult:
    """A converted document plus the decisions a human still has to make."""

    document: dict[str, Any]
    source_kind: str
    already_graph: bool = False
    decisions: list[dict[str, Any]] = field(default_factory=list)

    def as_report(self, flow_id: str = "") -> dict[str, Any]:
        return {
            "flow": flow_id,
            "source_kind": self.source_kind,
            "already_graph": self.already_graph,
            "nodes": len(self.document.get("nodes") or {}),
            "edges": len(self.document.get("edges") or {}),
            "needs_human_decision": [
                {"flow": flow_id, **item} for item in self.decisions
            ],
        }


def _decision(where: str, decision: str, reason: str) -> dict[str, str]:
    return {
        "kind": "needs-human-decision",
        "where": where,
        "decision": decision,
        "reason": reason,
    }


def _node_id(raw: Any, fallback: str, used: set[str]) -> str:
    text = str(raw or "").strip()
    slug = _INVALID.sub("_", text).strip("_")
    if not slug or not slug[0].isalpha():
        slug = fallback if not slug else f"{fallback}_{slug}"
    slug = slug[:60]
    candidate = slug
    suffix = 2
    while candidate in used:
        tail = f"_{suffix}"
        candidate = f"{slug[: 60 - len(tail)]}{tail}"
        suffix += 1
    used.add(candidate)
    return candidate


class _Builder:
    """Edge bookkeeping shared by both converters."""

    def __init__(self) -> None:
        self.nodes: dict[str, Any] = {}
        self.edges: dict[str, Any] = {}

    def edge(self, source: str, target: str, condition: dict[str, Any],
             tag: str) -> str:
        base = f"e_{source}_{tag}"
        edge_id = _INVALID.sub("_", base).strip("_") or f"e_{source}"
        candidate = edge_id
        suffix = 2
        while candidate in self.edges:
            candidate = f"{edge_id}_{suffix}"
            suffix += 1
        self.edges[candidate] = {
            "source": source,
            "target": target,
            "forward_condition": condition,
        }
        return candidate


def _steps_preorder(steps: Iterable[Any]) -> list[dict[str, Any]]:
    ordered: list[dict[str, Any]] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        ordered.append(step)
        ordered.extend(_steps_preorder(step.get("yes") or []))
        ordered.extend(_steps_preorder(step.get("no") or []))
    return ordered


def _branch_expr(step: dict[str, Any], decisions: list[dict[str, Any]],
                 where: str) -> dict[str, Any]:
    op = str(step.get("op") or "eq")
    var = str(step.get("var") or "")
    value = step.get("value")
    if not var:
        decisions.append(
            _decision(
                where,
                "branch variable is empty",
                "the step does not say which variable to compare; the branch was "
                "converted as 'eq' on an empty variable, which is always false",
            )
        )
    if op not in SUPPORTED_OPS:
        decisions.append(
            _decision(
                where,
                f"branch operator {op!r} has no expression equivalent",
                "the closed expression language supports "
                + ", ".join(SUPPORTED_OPS)
                + "; the branch was converted as 'eq'",
            )
        )
        op = "eq"
    return {op: [{"$var": var}, value]}


def _not(expression: dict[str, Any]) -> dict[str, Any]:
    return {"not": [expression]}


def _duration(
    amount: Any, unit: Any, *, default_unit: str | None = None
) -> tuple[dict[str, Any] | None, str]:
    """``on_timeout.after`` for a positive legacy duration, or ``(None, reason)``.

    A whole number of the mapped unit is kept as declared (``5 menit`` becomes
    ``{"amount": 5, "unit": "minute"}``); a fractional amount is converted to
    whole seconds when that is exact, so no delay is silently rounded.
    """
    name = str(unit if unit is not None else "").strip().lower()
    if not name and default_unit:
        name = default_unit
    graph_unit = DURATION_UNITS.get(name)
    if graph_unit is None:
        return None, (
            f"time unit {unit!r} is not one of second, minute, hour, day "
            "(menit/jam/hari are accepted legacy units)"
        )
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return None, f"duration {amount!r} is not a number"
    if not value > 0:
        return None, f"duration {amount!r} is not positive"
    if value.is_integer():
        return {"amount": int(value), "unit": graph_unit}, ""
    seconds = value * _UNIT_SECONDS[graph_unit]
    if seconds.is_integer() and seconds > 0:
        return {"amount": int(seconds), "unit": "second"}, ""
    return None, f"duration {amount!r} {name!r} is not a whole number of seconds"


def _absolute_after(
    at: Any, now: datetime | None
) -> tuple[dict[str, Any] | None, str]:
    """``on_timeout.after`` for an absolute ISO ``at`` timestamp.

    A relative duration can only be derived from a reference clock, so a caller
    that wants an absolute ``at`` converted must pass ``now``. A timestamp that
    is already past is reported, never scheduled in the past.
    """
    try:
        due = datetime.fromisoformat(str(at).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None, f"absolute time {at!r} is not an ISO timestamp"
    if due.tzinfo is None:
        due = due.replace(tzinfo=timezone.utc)
    if now is None:
        return None, (
            "an absolute time needs a reference clock to become "
            "on_timeout.after; pass now= to the migration"
        )
    reference = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    if due <= reference:
        return None, f"absolute time {at!r} is in the past"
    seconds = (due - reference).total_seconds()
    if not float(seconds).is_integer() or seconds <= 0:
        return None, f"absolute time {at!r} is not a whole number of seconds away"
    return {"amount": int(seconds), "unit": "second"}, ""


def _wait_after(
    step: dict[str, Any], now: datetime | None
) -> tuple[dict[str, Any] | None, str]:
    """The ``on_timeout.after`` a legacy ``wait`` step declares, or a reason."""
    amount = step.get("amount")
    if amount is not None and str(amount).strip() != "":
        return _duration(amount, step.get("unit"))
    at = step.get("at")
    if at is not None and str(at).strip() != "":
        return _absolute_after(at, now)
    return None, "the step declares neither amount/unit nor at"


def _ask_after(step: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """The ``on_timeout.after`` a legacy ``ask`` step declares, or a reason."""
    timeout = step.get("timeout")
    if timeout is None or str(timeout).strip() == "":
        return None, (
            "the step declares no timeout; the legacy runtime defaults to 6 hours "
            "and the graph schedules no timer"
        )
    return _duration(timeout, step.get("timeoutUnit"), default_unit=ASK_DEFAULT_UNIT)


def _ask_capture(step: dict[str, Any], key: str, question: str) -> dict[str, Any]:
    """One ``capture`` field for an ask step's answer.

    The key matches what the step runtime writes on an answer: ``answer_<id>``
    drives the answered edge, ``jawaban`` is the variable a downstream branch
    reads (``_step_ask`` sets it). The extractor therefore sees the same
    definitions whether the question came from a live call or from this graph.
    """
    kind = ASK_CAPTURE_KINDS.get(str(step.get("answer") or "choice"), "text")
    field: dict[str, Any] = {"key": key, "kind": kind, "ask": question}
    options = step.get("options")
    if isinstance(options, list):
        cleaned = [str(option) for option in options if str(option).strip()]
        if cleaned:
            field["options"] = cleaned
    return field


def _finish(
    source_kind: str,
    builder: _Builder,
    entry: str,
    ordered_ids: list[str],
    decisions: list[dict[str, Any]],
) -> MigrationResult:
    nodes: dict[str, Any] = {START_NODE_ID: {"type": "start"}}
    for node_id in ordered_ids:
        if node_id not in nodes:
            nodes[node_id] = builder.nodes[node_id]
    nodes[END_NODE_ID] = {"type": "end", "outcome": "success"}
    builder.edge(START_NODE_ID, entry, {"type": "unconditional"}, "start")
    nodes[START_NODE_ID]["edge_order"] = [
        edge_id
        for edge_id, edge in builder.edges.items()
        if edge["source"] == START_NODE_ID
    ]
    document = {"version": 2, "nodes": nodes, "edges": builder.edges}
    errors = validate_graph(document)
    if errors:
        raise MigrationError(errors)
    return MigrationResult(
        document=document,
        source_kind=source_kind,
        decisions=decisions,
    )


# --------------------------------------------------------------- step list ---


def migrate_steps_document(
    document: Mapping[str, Any] | None, *, now: datetime | None = None
) -> MigrationResult:
    """Convert ``{"steps": [...]}`` (nine step types) into a graph.

    Raises :class:`MigrationError` when the produced graph is invalid (for
    example an impossible branch target). A document that is already a
    version-2 graph is returned untouched. ``now`` is the reference clock for
    an absolute ``wait.at``; without it an absolute time is reported instead of
    converted.
    """
    doc = dict(document or {})
    if doc.get("version") == 2 and isinstance(doc.get("nodes"), dict):
        return MigrationResult(
            document=doc, source_kind="graph", already_graph=True
        )
    steps = doc.get("steps")
    if not isinstance(steps, list):
        raise MigrationError(["steps: expected a list of step objects"])
    if not steps:
        # An empty automation still has a valid shape: start -> end.
        builder = _Builder()
        builder.nodes[END_NODE_ID] = {"type": "end", "outcome": "success"}
        return _finish("steps", builder, END_NODE_ID, [], [])

    ordered = _steps_preorder(steps)
    used: set[str] = {START_NODE_ID, END_NODE_ID}
    prepared: dict[int, dict[str, Any]] = {}
    for index, step in enumerate(ordered):
        prepared[id(step)] = {
            "index": index,
            "node_id": _node_id(
                step.get("id"), f"step_{index + 1}", used
            ),
        }

    decisions: list[dict[str, Any]] = []
    builder = _Builder()

    def build_chain(items: Iterable[Any], continuation: str) -> str:
        entry = continuation
        for step in reversed(list(items or [])):
            if isinstance(step, dict):
                entry = build_step(step, entry)
        return entry

    def build_step(step: dict[str, Any], continuation: str) -> str:
        info = prepared[id(step)]
        node_id = info["node_id"]
        index = info["index"]
        kind = str(step.get("type") or "")
        where = f"step {index} ({kind or 'unknown'}) id={node_id}"
        audit = {"x-legacy-step": index, "x-legacy-type": kind}

        if kind in ("message", "notify"):
            text = str(step.get("text") or "")
            node: dict[str, Any] = {
                "type": "say",
                "message": {"mode": "literal", "text": text},
                **audit,
            }
            if kind == "notify":
                # The graph say node calls the injected team notifier instead of
                # adding an assistant message, matching the step runtime.
                node["channel"] = SAY_CHANNEL_TEAM
                node["x-legacy-target"] = "team"
                decisions.append(
                    _decision(
                        where,
                        "notify is delivered through the injected team notifier",
                        "the graph say node has channel 'team' and emits no "
                        "assistant message; the caller must inject a notifier "
                        "into compile_graph",
                    )
                )
            builder.nodes[node_id] = node
            builder.nodes[node_id]["edge_order"] = [
                builder.edge(
                    node_id, continuation, {"type": "unconditional"}, "next"
                )
            ]
            return node_id

        if kind == "wait":
            after, reason = _wait_after(step, now)
            if after is None:
                # No timer could be derived: keep the old pause-and-continue
                # shape and report the gap instead of scheduling a guessed time.
                builder.nodes[node_id] = {
                    "type": "say",
                    "message": {"mode": "literal", "text": ""},
                    "wait_for_user_response": True,
                    **audit,
                }
                decisions.append(
                    _decision(
                        where,
                        "wait delay is not mappable to on_timeout.after",
                        f"{reason}; the node keeps wait_for_user_response and "
                        "no timer was scheduled",
                    )
                )
            else:
                builder.nodes[node_id] = {
                    "type": "wait",
                    "on_timeout": {"after": after, "target": continuation},
                    **audit,
                }
                if str(step.get("mode") or "") == "before":
                    decisions.append(
                        _decision(
                            where,
                            "wait 'before' anchor is not represented",
                            "the timer starts now + amount/unit; the graph has no "
                            f"request date or clock time anchor (at={step.get('at')!r})",
                        )
                    )
            builder.nodes[node_id]["edge_order"] = [
                builder.edge(
                    node_id, continuation, {"type": "unconditional"}, "next"
                )
            ]
            return node_id

        if kind == "ask":
            text = str(step.get("text") or "")
            answer_key = f"answer_{node_id}"
            builder.nodes[node_id] = {
                "type": "prompt_agent",
                "additional_prompt": text,
                "capture": [
                    _ask_capture(step, answer_key, text),
                    _ask_capture(step, "jawaban", text),
                ],
                **audit,
            }
            yes_target = build_chain(step.get("yes") or [], continuation)
            no_target = build_chain(step.get("no") or [], continuation)
            no_lane = any(
                isinstance(item, dict) for item in (step.get("no") or [])
            )
            after, reason = _ask_after(step)
            if after is not None and not no_lane:
                decisions.append(
                    _decision(
                        where,
                        "ask timeout has no explicit no-answer lane",
                        "the step declares timeout/timeoutUnit but no 'no' lane; "
                        "the migration does not invent one, so no timer was scheduled",
                    )
                )
                after = None
            elif after is None and reason:
                decisions.append(
                    _decision(
                        where,
                        "ask timeout is not mapped to on_timeout.after",
                        f"{reason}; no timer was scheduled",
                    )
                )
            if after is not None:
                builder.nodes[node_id]["on_timeout"] = {
                    "after": after,
                    "target": no_target,
                }
            answered = {"neq": [{"$var": answer_key}, None]}
            edge_order = _branch_edges(
                builder,
                node_id,
                yes_target,
                no_target,
                answered,
                _not(answered),
            )
            builder.nodes[node_id]["edge_order"] = edge_order
            if builder.nodes[node_id]["capture"][0]["kind"] == "text":
                decisions.append(
                    _decision(
                        where,
                        f"the free-text answer is not written to "
                        f"variables[{answer_key!r}]",
                        "the legacy extractor deliberately leaves free text to the "
                        "model; the caller must set the answer variable",
                    )
                )
            return node_id

        if kind in ("branch", "hours"):
            builder.nodes[node_id] = {
                "type": "update_state",
                "updates": [],
                **audit,
            }
            if kind == "hours":
                yes_expr: dict[str, Any] = {"$var": "can_speak"}
                decisions.append(
                    _decision(
                        where,
                        "hours is evaluated from variables['can_speak']",
                        "the graph has no clock; the caller must set can_speak "
                        "(and any time variables) before the run",
                    )
                )
            else:
                yes_expr = _branch_expr(step, decisions, where)
            yes_target = build_chain(step.get("yes") or [], continuation)
            no_target = build_chain(step.get("no") or [], continuation)
            builder.nodes[node_id]["edge_order"] = _branch_edges(
                builder, node_id, yes_target, no_target, yes_expr, _not(yes_expr)
            )
            return node_id

        if kind == "update":
            status = str(step.get("status") or "")
            builder.nodes[node_id] = {
                "type": "update_state",
                "updates": [{"key": "request_status", "expr": status}],
                **audit,
            }
            builder.nodes[node_id]["edge_order"] = [
                builder.edge(
                    node_id, continuation, {"type": "unconditional"}, "next"
                )
            ]
            decisions.append(
                _decision(
                    where,
                    "update writes variables['request_status'] instead of "
                    "calling update_request",
                    "the graph has no request store; a tool node must carry the "
                    "status to the API if the side effect is still needed",
                )
            )
            return node_id

        if kind in ("webhook", "run"):
            tool_name = "webhook" if kind == "webhook" else "run_automation"
            arguments = (
                {"url": str(step.get("url") or "")}
                if kind == "webhook"
                else {"target": str(step.get("target") or "")}
            )
            builder.nodes[node_id] = {
                "type": "tool",
                "tool": tool_name,
                "arguments": arguments,
                "result_key": "webhook_result" if kind == "webhook" else "run_result",
                "on_error": "stop",
                **audit,
            }
            builder.nodes[node_id]["edge_order"] = [
                builder.edge(
                    node_id, continuation, {"type": "unconditional"}, "next"
                )
            ]
            decisions.append(
                _decision(
                    where,
                    f"the injected tool registry must provide {tool_name!r}",
                    "compile_graph refuses a tool node whose name is absent from "
                    "the registry",
                )
            )
            return node_id

        # Unknown step type: keep the chain intact and make the gap visible.
        builder.nodes[node_id] = {
            "type": "say",
            "message": {"mode": "literal", "text": ""},
            **audit,
        }
        builder.nodes[node_id]["edge_order"] = [
            builder.edge(node_id, continuation, {"type": "unconditional"}, "next")
        ]
        decisions.append(
            _decision(
                where,
                f"unknown step type {kind!r} converted to an empty say node",
                "only the nine catalogue step types have a mapping",
            )
        )
        return node_id

    entry = build_chain(steps, END_NODE_ID)
    ordered_ids = [prepared[id(step)]["node_id"] for step in ordered]
    return _finish("steps", builder, entry, ordered_ids, decisions)


def _branch_edges(
    builder: _Builder,
    node_id: str,
    yes_target: str,
    no_target: str,
    yes_expr: dict[str, Any],
    no_expr: dict[str, Any],
) -> list[str]:
    """Two expression edges, or one unconditional edge when both lanes join."""
    if yes_target == no_target:
        return [
            builder.edge(node_id, yes_target, {"type": "unconditional"}, "next")
        ]
    return [
        builder.edge(node_id, yes_target, {"type": "expression", "expr": yes_expr}, "yes"),
        builder.edge(node_id, no_target, {"type": "expression", "expr": no_expr}, "no"),
    ]


# ------------------------------------------------------------ agent flow v1 ---


def migrate_agent_flow(flow: Mapping[str, Any] | None) -> MigrationResult:
    """Project a version-1 need flow (four catalogue templates) onto a graph.

    Each enabled need becomes a ``detected_need`` branch junction plus one
    action node. The v1 flow has no step list, so the detection contract and
    the capture field variable are explicitly returned as human decisions.
    """
    from src.flow.schema.normalize import normalize_flow

    source = dict(flow or {})
    if source.get("version") == 2 and isinstance(source.get("nodes"), dict):
        return MigrationResult(
            document=source, source_kind="graph", already_graph=True
        )
    doc = normalize_flow(source)

    decisions: list[dict[str, Any]] = []
    builder = _Builder()
    used: set[str] = {START_NODE_ID, END_NODE_ID, "default_answer"}
    needs = [
        (index, need)
        for index, need in enumerate(doc.get("needs") or [])
        if isinstance(need, dict) and need.get("on", True)
    ]

    if not needs:
        builder.nodes["default_answer"] = {
            "type": "prompt_agent",
            "additional_prompt": "Answer from the business knowledge base.",
        }
        builder.nodes["default_answer"]["edge_order"] = [
            builder.edge(
                "default_answer", END_NODE_ID, {"type": "unconditional"}, "next"
            )
        ]
        return _finish("needs", builder, "default_answer", ["default_answer"], decisions)

    ordered_ids: list[str] = []
    continuation = END_NODE_ID
    for index, need in reversed(needs):
        need_id = str(need.get("id") or f"need_{index + 1}")
        check_id = _node_id(f"need_{need_id}_check", f"need_{index + 1}_check", used)
        action = str(need.get("action") or "capture")
        action_id = _node_id(f"need_{need_id}_{action}", f"need_{index + 1}_action", used)
        audit = {"x-legacy-step": index, "x-legacy-type": f"need:{action}"}
        name = str(need.get("name") or need_id)

        if action == "answer":
            builder.nodes[action_id] = {
                "type": "prompt_agent",
                "additional_prompt": f"Answer questions about {name} from the knowledge base.",
                **audit,
            }
        elif action == "link":
            builder.nodes[action_id] = {
                "type": "say",
                "message": {
                    "mode": "literal",
                    "text": f"{name}: {str(need.get('link') or '')}",
                },
                **audit,
            }
            decisions.append(
                _decision(
                    f"need {index} ({need_id})",
                    "link text is a single literal sentence",
                    "the step runtime chose Indonesian or English from the "
                    "profile locale; the graph node stores one string",
                )
            )
        elif action == "handoff":
            builder.nodes[action_id] = {
                "type": "handoff",
                "reason": f"need:{need_id}",
                "summary_expr": {"$var": "issue_summary"},
                **audit,
            }
            decisions.append(
                _decision(
                    f"need {index} ({need_id})",
                    "the caller must set variables['issue_summary']",
                    "the handoff summary is read from that variable; the v1 "
                    "need does not store a summary field",
                )
            )
        else:  # capture
            builder.nodes[action_id] = {
                "type": "tool",
                "tool": "create_ticket",
                "arguments": {
                    "need": need_id,
                    "fields": {"$var": "flow_fields"},
                },
                "result_key": "ticket_result",
                "on_error": "continue",
                **audit,
            }
            decisions.append(
                _decision(
                    f"need {index} ({need_id})",
                    "capture reads fields from variables['flow_fields'] and "
                    "needs a 'create_ticket' tool",
                    "the v1 need only declares field questions; extraction and "
                    "the ticket call live outside the graph document",
                )
            )
        builder.nodes[action_id]["edge_order"] = [
            builder.edge(
                action_id, continuation, {"type": "unconditional"}, "next"
            )
        ]

        matched = {"eq": [{"$var": "detected_need"}, need_id]}
        builder.nodes[check_id] = {
            "type": "update_state",
            "updates": [],
            **audit,
        }
        builder.nodes[check_id]["edge_order"] = [
            builder.edge(
                check_id, action_id, {"type": "expression", "expr": matched}, "match"
            ),
            builder.edge(
                check_id, continuation, {"type": "unconditional"}, "next"
            ),
        ]
        decisions.append(
            _decision(
                f"need {index} ({need_id})",
                "the caller must set variables['detected_need'] to the need id",
                "v1 detects a need from its 'when' phrases in the utterance; the "
                "graph compares a variable and cannot run that matcher",
            )
        )
        ordered_ids = [check_id, action_id, *ordered_ids]
        continuation = check_id

    return _finish("needs", builder, continuation, ordered_ids, decisions)


def migrate_document(
    document: Mapping[str, Any] | None,
    kind: str = "",
    *,
    now: datetime | None = None,
) -> MigrationResult:
    """Pick the converter from the document shape (or an explicit ``kind``)."""
    doc = dict(document or {})
    if kind == "agent" or doc.get("version") == 1 or "needs" in doc:
        return migrate_agent_flow(doc)
    return migrate_steps_document(doc, now=now)


__all__ = [
    "ASK_DEFAULT_UNIT",
    "DURATION_UNITS",
    "END_NODE_ID",
    "MigrationError",
    "MigrationResult",
    "STEP_TYPES",
    "SUPPORTED_OPS",
    "migrate_agent_flow",
    "migrate_document",
    "migrate_steps_document",
]

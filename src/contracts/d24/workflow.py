"""Business workflow steps, transitions, and their validation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from .constants import WORKFLOW_MAX_EDGES, WORKFLOW_MAX_NODES, WORKFLOW_NODE_TYPES
from .tools import MANAGED_TOOL_KINDS
from .validation import _require_slug, _require_text

# ---------------------------------------------------------------------------
# Workflow (alur bisnis → nodes/edges)
# ---------------------------------------------------------------------------

WorkflowNodeType = Literal["converse", "tool", "transfer", "end"]


@dataclass(frozen=True, slots=True)
class WorkflowNode:
    node_id: str
    type: WorkflowNodeType
    label: str
    instruction: str = ""
    tool_kind: str | None = None
    transfer_to: str | None = None

    def __post_init__(self) -> None:
        _require_slug(self.node_id, "Step ID")
        if self.type not in WORKFLOW_NODE_TYPES:
            raise ValueError(f"Jenis langkah tidak dikenal: {self.type}")
        _require_text(self.label, "Step name", max_len=80)
        if len(self.instruction or "") > 1200:
            raise ValueError("step instructions are limited to 1200 characters")
        if self.type == "tool":
            kind = (self.tool_kind or "").strip()
            if not kind:
                raise ValueError("an action step must select the action it runs")
            if kind not in MANAGED_TOOL_KINDS:
                raise ValueError("unknown step action")
        if self.type == "transfer" and self.transfer_to != "staff":
            raise ValueError("a transfer step may only target staff")

    def to_payload(self) -> dict[str, Any]:
        row: dict[str, Any] = {
            "id": self.node_id,
            "type": self.type,
            "label": self.label,
            "instruction": self.instruction,
        }
        if self.type == "tool":
            row["tool_kind"] = self.tool_kind
        if self.type == "transfer":
            row["transfer_to"] = self.transfer_to
        return row


@dataclass(frozen=True, slots=True)
class WorkflowEdge:
    source: str
    target: str
    condition: str = ""

    def __post_init__(self) -> None:
        _require_slug(self.source, "Source step")
        _require_slug(self.target, "Target step")
        if len(self.condition or "") > 200:
            raise ValueError("transition conditions are limited to 200 characters")

    def to_payload(self) -> dict[str, Any]:
        return {"source": self.source, "target": self.target, "condition": self.condition}


@dataclass(frozen=True, slots=True)
class AgentWorkflow:
    nodes: tuple[WorkflowNode, ...]
    edges: tuple[WorkflowEdge, ...]
    prevent_subagent_loops: bool = True

    def __post_init__(self) -> None:
        nodes = tuple(self.nodes)
        edges = tuple(self.edges)
        object.__setattr__(self, "nodes", nodes)
        object.__setattr__(self, "edges", edges)
        for node in nodes:
            if not isinstance(node, WorkflowNode):
                raise ValueError("invalid flow step")
        for edge in edges:
            if not isinstance(edge, WorkflowEdge):
                raise ValueError("invalid flow transition")
        if not 2 <= len(nodes) <= WORKFLOW_MAX_NODES:
            raise ValueError(f"Alur butuh 2–{WORKFLOW_MAX_NODES} langkah")
        if len(edges) > WORKFLOW_MAX_EDGES:
            raise ValueError(f"Alur maksimal {WORKFLOW_MAX_EDGES} perpindahan")
        if self.prevent_subagent_loops is not True:
            raise ValueError("loop protection must be enabled")
        ids = [node.node_id for node in nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("flow step ids must be unique")
        if nodes[0].type != "converse":
            raise ValueError("the first flow step must be a conversation")
        if not any(node.type == "end" for node in nodes):
            raise ValueError("the flow must have a closing step")
        known = set(ids)
        outgoing: dict[str, int] = {node_id: 0 for node_id in ids}
        for edge in edges:
            if edge.source not in known or edge.target not in known:
                raise ValueError("a flow transition points to a step that does not exist")
            if edge.source == edge.target:
                raise ValueError("a flow transition may not point to itself")
            outgoing[edge.source] += 1
        for node in nodes:
            if node.type == "end" and outgoing[node.node_id]:
                raise ValueError("a closing step may not have an outgoing transition")
            if node.type in ("converse", "tool") and outgoing[node.node_id] == 0:
                raise ValueError(f"Langkah '{node.label}' belum punya tujuan berikutnya")

    def start_node(self) -> WorkflowNode:
        return self.nodes[0]

    def to_payload(self) -> dict[str, Any]:
        return {
            "nodes": [node.to_payload() for node in self.nodes],
            "edges": [edge.to_payload() for edge in self.edges],
            "prevent_subagent_loops": True,
        }

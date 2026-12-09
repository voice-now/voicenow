"""Vertical template shapes: steps, example turns, and test scenarios."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .constants import WORKFLOW_NODE_TYPES
from .tools import MANAGED_TOOL_KINDS
from .validation import (
    _mapping_row,
    _normalize_identifier,
    _reject_unknown,
    _require_identifier,
    _require_text,
    _rows,
)

# ---------------------------------------------------------------------------
# Katalog template vertikal Indonesia
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TemplateStep:
    kind: str
    label: str
    instruction: str = ""
    next_label: str | None = None
    tool_kind: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in WORKFLOW_NODE_TYPES:
            raise ValueError(f"Jenis langkah template tidak dikenal: {self.kind}")
        _require_text(self.label, "Template step name", max_len=80)
        if len(self.instruction or "") > 1200:
            raise ValueError("template step instructions are limited to 1200 characters")
        if self.kind == "tool":
            kind = (self.tool_kind or "").strip()
            if not kind:
                raise ValueError("a template action step must select an action")
            if kind not in MANAGED_TOOL_KINDS:
                raise ValueError("unknown template step action")


@dataclass(frozen=True, slots=True)
class TemplatePreviewTurn:
    customer: str
    agent: str

    def __post_init__(self) -> None:
        _require_text(self.customer, "Example question", max_len=300)
        _require_text(self.agent, "Example answer", max_len=500)

    def to_dict(self) -> dict[str, str]:
        return {"customer": self.customer, "agent": self.agent}


@dataclass(frozen=True, slots=True)
class AgentTestScenario:
    test_id: str
    name: str
    description: str = ""
    utterances: tuple[str, ...] = ()
    expected_behavior: str = ""
    template_id: str | None = None

    def __post_init__(self) -> None:
        _require_identifier(self.test_id, "Test scenario ID")
        _require_text(self.name, "Test scenario name", max_len=80)
        if len(self.description or "") > 300:
            raise ValueError("scenario descriptions are limited to 300 characters")
        if len(self.utterances) > 5:
            raise ValueError("a test scenario has at most 5 customer turns")
        for line in self.utterances:
            _require_text(line, "Customer turn", max_len=500)
        if len(self.expected_behavior or "") > 500:
            raise ValueError("expected behaviour is limited to 500 characters")

    def to_dict(self) -> dict[str, Any]:
        return {
            "test_id": self.test_id,
            "name": self.name,
            "description": self.description,
            "utterances": list(self.utterances),
            "expected_behavior": self.expected_behavior,
            "template_id": self.template_id,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AgentTestScenario":
        row = _mapping_row(data, "Test scenario")
        allowed = {
            "test_id",
            "id",
            "name",
            "description",
            "utterances",
            "expected_behavior",
            "template_id",
        }
        _reject_unknown(row, allowed, prefix="Test scenario")
        raw_id = row.get("test_id") or row.get("id") or row.get("name")
        return cls(
            test_id=_normalize_identifier(raw_id, fallback="uji"),
            name=str(row.get("name") or ""),
            description=str(row.get("description") or ""),
            utterances=tuple(
                str(item) for item in _rows(row.get("utterances"), "Customer turn")
            ),
            expected_behavior=str(row.get("expected_behavior") or ""),
            template_id=(str(row["template_id"]) if row.get("template_id") else None),
        )

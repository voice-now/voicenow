"""The vertical agent template and its compilation to a blueprint."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .agent import AgentProcedure
from .audio import AudioConfig, QueueConfig, TurnConfig
from .blueprint import AgentBlueprint
from .catalog import AgentTestScenario, TemplatePreviewTurn, TemplateStep
from .constants import DEFAULT_DEMO_VOICE_ID
from .privacy import DataCollectionField
from .quality import EvaluationConfig, EvaluationCriterion, GuardrailsConfig
from .tools import ManagedToolConfig
from .validation import (
    _mapping_row,
    _normalize_identifier,
    _reject_unknown,
    _require_identifier,
    _require_text,
    _rows,
    _slugify,
)
from .workflow import AgentWorkflow, WorkflowEdge, WorkflowNode

@dataclass(frozen=True, slots=True)
class AgentTemplate:
    template_id: str
    vertical: str
    name: str
    tagline: str
    industries: tuple[str, ...]
    greeting: str
    business_focus: str
    steps: tuple[TemplateStep, ...]
    data_fields: tuple[DataCollectionField, ...] = ()
    evaluation: tuple[EvaluationCriterion, ...] = ()
    procedures: tuple[AgentProcedure, ...] = ()
    guardrails_custom: tuple[str, ...] = ()
    knowledge_suggestions: tuple[str, ...] = ()
    test_scenarios: tuple[AgentTestScenario, ...] = ()
    preview_turns: tuple[TemplatePreviewTurn, ...] = ()
    # Once carried a plan tier; the self-hosted core recommends no tier.
    recommended_plan: str = ""

    def __post_init__(self) -> None:
        _require_identifier(self.template_id, "Template ID")
        _require_text(self.vertical, "Template industry", max_len=80)
        _require_text(self.name, "Template name", max_len=80)
        _require_text(self.tagline, "Template summary", max_len=200)
        _require_text(self.greeting, "Template greeting", max_len=1000)
        _require_text(self.business_focus, "Template business focus", max_len=2000)
        if not 3 <= len(self.steps) <= 8:
            raise ValueError("Template butuh 3–8 langkah")
        if not any(step.kind in ("end", "transfer") for step in self.steps):
            raise ValueError("the template must end with a closing or transfer step")
        if len(self.knowledge_suggestions) < 3:
            raise ValueError("the template needs at least 3 knowledge suggestions")
        if not 1 <= len(self.test_scenarios) <= 5:
            raise ValueError("Template butuh 1–5 skenario uji")
        if not 2 <= len(self.preview_turns) <= 4:
            raise ValueError("Template butuh 2–4 contoh percakapan")
        if len(self.data_fields) > 20:
            raise ValueError("at most 20 customer data fields per template")

    # -- representasi -----------------------------------------------------
    def to_summary(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "vertical": self.vertical,
            "name": self.name,
            "tagline": self.tagline,
            "industries": list(self.industries),
            "step_count": len(self.steps),
            "recommended_plan": self.recommended_plan,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "vertical": self.vertical,
            "name": self.name,
            "tagline": self.tagline,
            "industries": list(self.industries),
            "greeting": self.greeting,
            "business_focus": self.business_focus,
            "recommended_plan": self.recommended_plan,
            "steps": [
                {
                    "kind": step.kind,
                    "label": step.label,
                    "instruction": step.instruction,
                    **({"next_label": step.next_label} if step.next_label else {}),
                    **({"tool_kind": step.tool_kind} if step.tool_kind else {}),
                }
                for step in self.steps
            ],
            "data_fields": [item.to_dict() for item in self.data_fields],
            "evaluation": [item.to_dict() for item in self.evaluation],
            "procedures": [item.to_dict() for item in self.procedures],
            "guardrails_custom": list(self.guardrails_custom),
            "knowledge_suggestions": list(self.knowledge_suggestions),
            "test_scenarios": [item.to_dict() for item in self.test_scenarios],
            "preview_turns": [turn.to_dict() for turn in self.preview_turns],
        }

    # -- kompilasi --------------------------------------------------------
    def to_workflow(self) -> AgentWorkflow:
        nodes: list[WorkflowNode] = []
        used: set[str] = set()
        label_to_id: dict[str, str] = {}
        for index, step in enumerate(self.steps):
            base = _slugify(step.label, fallback=f"langkah_{index + 1}")
            node_id = base
            suffix = 2
            while node_id in used:
                node_id = f"{base[:37]}_{suffix}"
                suffix += 1
            used.add(node_id)
            label_to_id[step.label.strip().lower()] = node_id
            nodes.append(
                WorkflowNode(
                    node_id=node_id,
                    type=step.kind,  # type: ignore[arg-type]
                    label=step.label,
                    instruction=step.instruction,
                    tool_kind=step.tool_kind,
                    transfer_to="staff" if step.kind == "transfer" else None,
                )
            )

        end_node = next((node for node in nodes if node.type == "end"), None)
        if end_node is None and not any(node.type == "transfer" for node in nodes):
            nodes.append(
                WorkflowNode(
                    node_id="selesai",
                    type="end",
                    label="Tutup panggilan",
                    instruction="Akhiri panggilan dengan sopan.",
                )
            )
            end_node = nodes[-1]

        edges: list[WorkflowEdge] = []
        for index, step in enumerate(self.steps):
            source = nodes[index]
            if source.type == "end":
                continue
            target_id: str | None = None
            if step.next_label:
                target_id = label_to_id.get(step.next_label.strip().lower())
                if target_id is None:
                    raise ValueError(
                        f"Langkah '{step.label}' menunjuk langkah yang tidak ada: {step.next_label}"
                    )
            elif source.type != "transfer" and index + 1 < len(self.steps):
                target_id = nodes[index + 1].node_id
            elif source.type != "transfer":
                target_id = end_node.node_id if end_node is not None else None
            if target_id and target_id != source.node_id:
                edges.append(WorkflowEdge(source=source.node_id, target=target_id))
        return AgentWorkflow(
            nodes=tuple(nodes), edges=tuple(edges), prevent_subagent_loops=True
        )

    def to_blueprint(
        self, *, voice_id: str = DEFAULT_DEMO_VOICE_ID, language: str = "id"
    ) -> "AgentBlueprint":
        english = language == "en"
        return AgentBlueprint(
            agent_name=self.name,
            greeting=self.greeting,
            business_focus=self.business_focus,
            workflow=self.to_workflow(),
            template_id=self.template_id,
            language=language,
            procedures=self.procedures,
            audio=AudioConfig(
                voice_id=voice_id,
                voice_name="Curated voice" if english else "Suara kurasi",
                style="ramah",
            ),
            turn=TurnConfig(),
            queue=QueueConfig(),
            llm_preset="hemat",
            data_collection=self.data_fields,
            evaluation=EvaluationConfig(criteria=self.evaluation),
            guardrails=GuardrailsConfig(
                focus=True,
                prompt_injection=True,
                content=False,
                moderation=True,
                custom=self.guardrails_custom,
            ),
            tools=(
                ManagedToolConfig(
                    kind="handoff", label="Hand off to staff" if english else "Alihkan ke staf"
                ),
                ManagedToolConfig(
                    kind="note", label="Record a message" if english else "Catat pesan"
                ),
            ),
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AgentTemplate":
        row = _mapping_row(data, "Template")
        allowed = {
            "template_id",
            "vertical",
            "name",
            "tagline",
            "industries",
            "greeting",
            "business_focus",
            "recommended_plan",
            "steps",
            "data_fields",
            "evaluation",
            "procedures",
            "guardrails_custom",
            "knowledge_suggestions",
            "test_scenarios",
            "preview_turns",
        }
        _reject_unknown(row, allowed, prefix="Template")

        procedures: list[AgentProcedure] = []
        for index, raw in enumerate(_rows(row.get("procedures"), "Template SOP")):
            procedure_row: Mapping[str, Any] = _mapping_row(raw, "Template SOP")
            if "procedure_id" not in procedure_row:
                procedure_row = {
                    **procedure_row,
                    "procedure_id": _slugify(
                        procedure_row.get("name"), fallback=f"sop_{index + 1}"
                    ),
                }
            procedures.append(AgentProcedure.from_dict(procedure_row))

        steps: list[TemplateStep] = []
        for raw in _rows(row.get("steps"), "Template steps"):
            step_row = _mapping_row(raw, "Template steps")
            steps.append(
                TemplateStep(
                    kind=str(step_row.get("kind") or ""),
                    label=str(step_row.get("label") or ""),
                    instruction=str(step_row.get("instruction") or ""),
                    next_label=(
                        str(step_row["next_label"]) if step_row.get("next_label") else None
                    ),
                    tool_kind=(
                        str(step_row["tool_kind"]) if step_row.get("tool_kind") else None
                    ),
                )
            )

        data_fields: list[DataCollectionField] = []
        for raw in _rows(row.get("data_fields"), "Template data fields"):
            field_row = _mapping_row(raw, "Template data fields")
            data_fields.append(
                DataCollectionField(
                    key=str(field_row.get("key") or ""),
                    type=str(field_row.get("type") or "string"),  # type: ignore[arg-type]
                    description=str(field_row.get("description") or ""),
                    required=bool(field_row.get("required", False)),
                    values=tuple(
                        str(item) for item in _rows(field_row.get("values"), "Data field options")
                    ),
                )
            )

        preview_turns: list[TemplatePreviewTurn] = []
        for raw in _rows(row.get("preview_turns"), "Conversation examples"):
            turn_row = _mapping_row(raw, "Conversation examples")
            preview_turns.append(
                TemplatePreviewTurn(
                    customer=str(turn_row.get("customer") or ""),
                    agent=str(turn_row.get("agent") or ""),
                )
            )

        return cls(
            template_id=_normalize_identifier(row.get("template_id"), fallback="template"),
            vertical=str(row.get("vertical") or ""),
            name=str(row.get("name") or ""),
            tagline=str(row.get("tagline") or ""),
            industries=tuple(
                str(item) for item in _rows(row.get("industries"), "Template industry")
            ),
            greeting=str(row.get("greeting") or ""),
            business_focus=str(row.get("business_focus") or ""),
            steps=tuple(steps),
            data_fields=tuple(data_fields),
            evaluation=tuple(
                EvaluationCriterion.from_dict(item)
                for item in _rows(row.get("evaluation"), "Evaluasi template")
            ),
            procedures=tuple(procedures),
            guardrails_custom=tuple(
                str(item)
                for item in _rows(row.get("guardrails_custom"), "Aturan larangan template")
            ),
            knowledge_suggestions=tuple(
                str(item)
                for item in _rows(row.get("knowledge_suggestions"), "Saran pengetahuan")
            ),
            test_scenarios=tuple(
                AgentTestScenario.from_dict(item)
                for item in _rows(row.get("test_scenarios"), "Skenario uji template")
            ),
            preview_turns=tuple(preview_turns),
            recommended_plan=str(row.get("recommended_plan") or ""),
        )

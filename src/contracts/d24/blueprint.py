"""Business blueprint (compiler input) and its compiled result."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final, Mapping

from .agent import LLM_PRESETS, AgentProcedure
from .audio import AudioConfig, QueueConfig, TurnConfig
from .privacy import DataCollectionField, privacy_v17
from .quality import EvaluationConfig, EvaluationCriterion, GuardrailsConfig
from .tools import ManagedToolConfig
from .validation import (
    _mapping_row,
    _optional_mapping,
    _require_text,
    _rows,
    _slugify,
)
from .workflow import AgentWorkflow, WorkflowEdge, WorkflowNode

# ---------------------------------------------------------------------------
# Blueprint bisnis (input compiler) dan hasil kompilasi
# ---------------------------------------------------------------------------

_BLUEPRINT_KEYS: Final = {
    "template_id",
    "agent_name",
    "greeting",
    "business_focus",
    "language",
    "workflow",
    "procedures",
    "audio",
    "turn",
    "queue",
    "llm_preset",
    "data_collection",
    "evaluation",
    "guardrails",
    "tools",
}


@dataclass(frozen=True, slots=True)
class AgentBlueprint:
    agent_name: str
    greeting: str
    business_focus: str
    workflow: AgentWorkflow
    audio: AudioConfig
    template_id: str | None = None
    language: str = "id"
    procedures: tuple[AgentProcedure, ...] = ()
    turn: TurnConfig = field(default_factory=TurnConfig)
    queue: QueueConfig = field(default_factory=QueueConfig)
    llm_preset: str = "hemat"
    data_collection: tuple[DataCollectionField, ...] = ()
    evaluation: EvaluationConfig = field(default_factory=EvaluationConfig)
    guardrails: GuardrailsConfig = field(default_factory=GuardrailsConfig)
    tools: tuple[ManagedToolConfig, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.workflow, AgentWorkflow):
            raise ValueError("invalid agent flow")
        if not isinstance(self.audio, AudioConfig):
            raise ValueError("an agent voice must be selected")
        if not isinstance(self.turn, TurnConfig):
            raise ValueError("invalid speech pause settings")
        if not isinstance(self.queue, QueueConfig):
            raise ValueError("invalid queue settings")
        if not isinstance(self.evaluation, EvaluationConfig):
            raise ValueError("invalid evaluation settings")
        if not isinstance(self.guardrails, GuardrailsConfig):
            raise ValueError("invalid guardrail settings")
        object.__setattr__(self, "procedures", tuple(self.procedures))
        object.__setattr__(self, "data_collection", tuple(self.data_collection))
        object.__setattr__(self, "tools", tuple(self.tools))
        _require_text(self.agent_name, "Agent name", max_len=120)
        _require_text(self.greeting, "Agent greeting", max_len=1000)
        _require_text(self.business_focus, "Business focus", max_len=2000)
        if self.language not in ("id", "en", "multi"):
            raise ValueError("unknown agent language")
        if self.llm_preset not in LLM_PRESETS:
            raise ValueError("unknown intelligence preset")
        if len(self.data_collection) > 20:
            raise ValueError("at most 20 customer data fields")
        if len(self.procedures) > 20:
            raise ValueError("at most 20 SOPs")
        for item in self.procedures:
            if not isinstance(item, AgentProcedure):
                raise ValueError("invalid SOP")
        for item in self.data_collection:
            if not isinstance(item, DataCollectionField):
                raise ValueError("invalid customer data fields")
        kinds = [tool.kind for tool in self.tools]
        if len(set(kinds)) != len(kinds):
            raise ValueError("each action kind may only be selected once")

    def to_dict(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "agent_name": self.agent_name,
            "greeting": self.greeting,
            "business_focus": self.business_focus,
            "language": self.language,
            "workflow": self.workflow.to_payload(),
            "procedures": [item.to_dict() for item in self.procedures],
            "audio": self.audio.to_dict(),
            "turn": self.turn.to_dict(),
            "queue": self.queue.to_dict(),
            "llm_preset": self.llm_preset,
            "data_collection": [item.to_dict() for item in self.data_collection],
            "evaluation": self.evaluation.to_payload(),
            "guardrails": self.guardrails.to_dict(),
            "tools": [item.to_ui_dict() for item in self.tools],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AgentBlueprint":
        """Bangun blueprint dari JSON API/DB.

        Kunci tak dikenal ditolak dengan pesan ``Pengaturan tidak dikenal: <key>``
        (kontrak §2.8), dan setiap bagian opsional yang salah tipe menghasilkan
        ``ValueError`` bahasa Indonesia — bukan ``AttributeError``.
        """
        if not isinstance(data, Mapping):
            raise ValueError("agent settings must be an object")
        unknown = sorted(set(data) - _BLUEPRINT_KEYS)
        if unknown:
            raise ValueError(f"Pengaturan tidak dikenal: {', '.join(unknown)}")

        workflow_raw = data.get("workflow")
        if not isinstance(workflow_raw, Mapping):
            raise ValueError("the agent flow is required")
        nodes: list[WorkflowNode] = []
        for raw in _rows(workflow_raw.get("nodes"), "Flow steps"):
            node_row = _mapping_row(raw, "Flow steps")
            node_id = node_row.get("node_id") or node_row.get("id")
            nodes.append(
                WorkflowNode(
                    node_id=_slugify(node_id, fallback="langkah"),
                    type=str(node_row.get("type") or ""),  # type: ignore[arg-type]
                    label=str(node_row.get("label") or ""),
                    instruction=str(node_row.get("instruction") or ""),
                    tool_kind=(
                        str(node_row["tool_kind"]) if node_row.get("tool_kind") else None
                    ),
                    transfer_to=(
                        str(node_row["transfer_to"]) if node_row.get("transfer_to") else None
                    ),
                )
            )
        if not nodes:
            raise ValueError("the agent flow must have at least one step")
        edges: list[WorkflowEdge] = []
        for raw in _rows(workflow_raw.get("edges"), "Flow transitions"):
            edge_row = _mapping_row(raw, "Flow transitions")
            edges.append(
                WorkflowEdge(
                    source=_slugify(edge_row.get("source"), fallback="langkah"),
                    target=_slugify(edge_row.get("target"), fallback="langkah"),
                    condition=str(edge_row.get("condition") or ""),
                )
            )

        audio_raw = data.get("audio")
        if not isinstance(audio_raw, Mapping):
            raise ValueError("an agent voice must be selected")
        audio = AudioConfig(
            voice_id=str(audio_raw.get("voice_id") or ""),
            voice_name=str(audio_raw.get("voice_name") or ""),
            style=str(audio_raw.get("style") or "ramah"),
            speed=(audio_raw.get("speed") if audio_raw.get("speed") is not None else None),
            stability=(
                audio_raw.get("stability")
                if audio_raw.get("stability") is not None
                else None
            ),
        )

        turn_raw = _optional_mapping(data.get("turn"), "Jeda bicara")
        turn = TurnConfig(
            style=str(turn_raw.get("style") or "normal"),
            turn_timeout_s=(
                turn_raw.get("turn_timeout_s")
                if turn_raw.get("turn_timeout_s") is not None
                else 7.0
            ),
            noisy_environment_detection=bool(
                turn_raw.get("noisy_environment_detection", False)
            ),
            soft_timeout_enabled=bool(turn_raw.get("soft_timeout_enabled", True)),
        )

        queue_raw = _optional_mapping(data.get("queue"), "Antrean")
        queue = QueueConfig(
            enabled=bool(queue_raw.get("enabled", False)),
            wait_timeout_seconds=(
                queue_raw.get("wait_timeout_seconds")
                if queue_raw.get("wait_timeout_seconds") is not None
                else 60
            ),
            hold_audio=str(queue_raw.get("hold_audio") or "none"),
            hold_audio_url=str(queue_raw.get("hold_audio_url") or ""),
        )

        evaluation_raw = data.get("evaluation")
        if isinstance(evaluation_raw, Mapping):
            criteria_rows = _rows(evaluation_raw.get("criteria"), "Quality criteria")
        else:
            criteria_rows = _rows(evaluation_raw, "Quality criteria")
        criteria = tuple(EvaluationCriterion.from_dict(item) for item in criteria_rows)

        guardrails_raw = _optional_mapping(data.get("guardrails"), "Pagar pengaman")
        guardrails = GuardrailsConfig(
            focus=bool(guardrails_raw.get("focus", True)),
            prompt_injection=bool(guardrails_raw.get("prompt_injection", True)),
            content=bool(guardrails_raw.get("content", False)),
            moderation=bool(guardrails_raw.get("moderation", True)),
            custom=tuple(
                str(item)
                for item in _rows(guardrails_raw.get("custom"), "Prohibition rules")
            ),
        )

        procedures = tuple(
            AgentProcedure.from_dict(item)
            for item in _rows(data.get("procedures"), "SOP")
        )

        data_collection: list[DataCollectionField] = []
        for raw in _rows(data.get("data_collection"), "Customer data fields"):
            field_row = _mapping_row(raw, "Customer data fields")
            raw_values = field_row.get("values")
            if not raw_values:
                raw_values = field_row.get("enum_values")
            data_collection.append(
                DataCollectionField(
                    key=str(field_row.get("key") or ""),
                    type=str(field_row.get("type") or "string"),  # type: ignore[arg-type]
                    description=str(field_row.get("description") or ""),
                    required=bool(field_row.get("required", False)),
                    values=tuple(
                        str(item) for item in _rows(raw_values, "Data field options")
                    ),
                )
            )

        tools = tuple(
            ManagedToolConfig.from_dict(item)
            for item in _rows(data.get("tools"), "Action")
        )

        return cls(
            agent_name=str(data.get("agent_name") or ""),
            greeting=str(data.get("greeting") or ""),
            business_focus=str(data.get("business_focus") or ""),
            workflow=AgentWorkflow(
                nodes=tuple(nodes),
                edges=tuple(edges),
                prevent_subagent_loops=bool(
                    workflow_raw.get("prevent_subagent_loops", True)
                ),
            ),
            audio=audio,
            template_id=(str(data["template_id"]) if data.get("template_id") else None),
            language=str(data.get("language") or "id"),
            procedures=procedures,
            turn=turn,
            queue=queue,
            llm_preset=str(data.get("llm_preset") or "hemat"),
            data_collection=tuple(data_collection),
            evaluation=EvaluationConfig(criteria=criteria),
            guardrails=guardrails,
            tools=tools,
        )


@dataclass(frozen=True, slots=True)
class CompiledAgent:
    agent_payload: dict[str, Any]
    procedures: tuple[dict[str, Any], ...] = ()
    tools: tuple[dict[str, Any], ...] = ()
    secrets: tuple[dict[str, Any], ...] = ()
    knowledge_base: tuple[dict[str, Any], ...] = ()
    tests: tuple[dict[str, Any], ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Bentuk JSON aman untuk dialog/dry-run/publish.

        ``secrets`` hanya memuat ``{"name", "used_by"}``: nilai rahasia
        (``value``) TIDAK pernah ikut, bahkan bila pemanggil keliru
        menyimpannya di dict secret.
        """
        return {
            "agent_payload": dict(self.agent_payload),
            "procedures": [dict(row) for row in self.procedures],
            "tools": [dict(row) for row in self.tools],
            "secrets": [
                {"name": str(row.get("name") or ""), "used_by": str(row.get("used_by") or "")}
                for row in self.secrets
            ],
            "knowledge_base": [dict(row) for row in self.knowledge_base],
            "tests": [dict(row) for row in self.tests],
            "notes": list(self.notes),
            "privacy": privacy_v17(),
        }

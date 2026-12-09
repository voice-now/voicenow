"""Call-quality evaluation and guardrail configuration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .constants import (
    EVALUATION_MAX_CRITERIA,
    GUARDRAIL_CUSTOM_MAX,
    GUARDRAIL_CUSTOM_MAX_CHARS,
)
from .validation import (
    _mapping_row,
    _normalize_identifier,
    _reject_unknown,
    _require_identifier,
    _require_text,
)

# ---------------------------------------------------------------------------
# Kualitas panggilan, pagar pengaman, dan aksi terkelola
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EvaluationCriterion:
    criterion_id: str
    name: str
    description: str = ""
    pass_condition: str = ""

    def __post_init__(self) -> None:
        _require_identifier(self.criterion_id, "Criterion ID")
        _require_text(self.name, "Quality question", max_len=80)
        if len(self.description or "") > 200:
            raise ValueError("criterion descriptions are limited to 200 characters")
        if len(self.pass_condition or "") > 200:
            raise ValueError("pass conditions are limited to 200 characters")

    def to_dict(self) -> dict[str, Any]:
        return {
            "criterion_id": self.criterion_id,
            "name": self.name,
            "description": self.description,
            "pass_condition": self.pass_condition,
        }

    def to_agent_payload(self) -> dict[str, Any]:
        """Entri ``platform_settings.evaluation.criteria[]`` (``PromptEvaluationCriteria``).

        OpenAPI 29 Nov 2026 mewajibkan ``id`` + ``name`` + ``conversation_goal_prompt``
        (maks 2000 karakter) dan tidak mengenal ``criterion_id``/``pass_condition``.
        Syarat lulus blueprint dipakai sebagai ``conversation_goal_prompt`` karena
        itu teks yang benar-benar dinilai LLM analisis; ``description`` menjadi
        cadangan bila syarat lulus kosong.
        """
        goal = self.pass_condition or self.description or self.name
        return {
            "id": self.criterion_id,
            "name": self.name,
            "type": "prompt",
            "conversation_goal_prompt": goal[:2000],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "EvaluationCriterion":
        row = _mapping_row(data, "Criteria")
        allowed = {"criterion_id", "id", "name", "description", "pass_condition"}
        _reject_unknown(row, allowed, prefix="Criteria")
        criterion_id = row.get("criterion_id") or row.get("id") or row.get("name")
        return cls(
            criterion_id=_normalize_identifier(criterion_id, fallback="kriteria"),
            name=str(row.get("name") or ""),
            description=str(row.get("description") or ""),
            pass_condition=str(row.get("pass_condition") or ""),
        )


@dataclass(frozen=True, slots=True)
class EvaluationConfig:
    criteria: tuple[EvaluationCriterion, ...] = ()

    def __post_init__(self) -> None:
        if len(self.criteria) > EVALUATION_MAX_CRITERIA:
            raise ValueError(f"Checklist kualitas maksimal {EVALUATION_MAX_CRITERIA} butir")
        ids = [item.criterion_id for item in self.criteria]
        if len(set(ids)) != len(ids):
            raise ValueError("quality criterion ids must be unique")

    def to_payload(self) -> dict[str, Any]:
        """Bentuk blueprint UI/JSON (dipakai ``AgentBlueprint.to_dict``)."""
        return {"criteria": [item.to_dict() for item in self.criteria]}

    def to_agent_payload(self) -> dict[str, Any]:
        """Bentuk ``platform_settings.evaluation`` untuk API ElevenLabs."""
        return {"criteria": [item.to_agent_payload() for item in self.criteria]}


_MODERATION_CATEGORIES: tuple[str, ...] = (
    "sexual",
    "violence",
    "violence_graphic",
    "harassment",
    "harassment_threatening",
    "hate",
    "hate_threatening",
    "self_harm_instructions",
    "self_harm",
    "self_harm_intent",
    "sexual_minors",
)
"""Kategori ``ModerationConfig`` (OpenAPI 29 Nov 2026)."""

_CONTENT_CATEGORIES: tuple[str, ...] = (
    "sexual",
    "violence",
    "harassment",
    "self_harm",
    "profanity",
    "religion_or_politics",
    "medical_and_legal_information",
)
"""Kategori ``ContentConfig`` (OpenAPI 29 Nov 2026)."""


def _guardrail_categories(categories: tuple[str, ...]) -> dict[str, Any]:
    """Saklar per kategori untuk ``ModerationGuardrail``/``ContentGuardrail``."""
    return {
        "execution_mode": "streaming",
        "config": {name: {"is_enabled": True} for name in categories},
    }


@dataclass(frozen=True, slots=True)
class GuardrailsConfig:
    focus: bool = True
    prompt_injection: bool = True
    content: bool = False
    moderation: bool = True
    custom: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if len(self.custom) > GUARDRAIL_CUSTOM_MAX:
            raise ValueError(f"Aturan larangan khusus maksimal {GUARDRAIL_CUSTOM_MAX}")
        for rule in self.custom:
            _require_text(rule, "Prohibition rules", max_len=GUARDRAIL_CUSTOM_MAX_CHARS)

    def to_payload(self) -> dict[str, Any]:
        """Bentuk ``platform_settings.guardrails`` (``GuardrailsV1``, ``version: "1"``).

        OpenAPI 29 Nov 2026: ``guardrails`` adalah objek ber-discriminator
        ``version``; ``focus``/``prompt_injection`` berupa ``{is_enabled}``,
        ``moderation``/``content`` menerima saklar per kategori, dan ``custom``
        berupa ``{"config": {"configs": [{"name", "prompt"}]}}``. Sebelumnya
        kode mengirim boolean datar sehingga seluruh blok ditolak API.

        Blueprint menyimpan satu saklar boolean per kelompok; ``True`` dipetakan
        ke "semua kategori aktif dengan ambang bawaan platform" dan ``False``
        berarti bagian itu tidak dikirim sama sekali.
        """
        payload: dict[str, Any] = {
            "version": "1",
            "focus": {"is_enabled": bool(self.focus)},
            "prompt_injection": {"is_enabled": bool(self.prompt_injection)},
        }
        if self.moderation:
            payload["moderation"] = _guardrail_categories(_MODERATION_CATEGORIES)
        if self.content:
            payload["content"] = _guardrail_categories(_CONTENT_CATEGORIES)
        if self.custom:
            payload["custom"] = {
                "config": {
                    "configs": [
                        {
                            "is_enabled": True,
                            "name": f"Aturan khusus {index}",
                            "prompt": rule,
                        }
                        for index, rule in enumerate(self.custom, start=1)
                    ]
                }
            }
        return payload

    def to_dict(self) -> dict[str, Any]:
        return {
            "focus": bool(self.focus),
            "prompt_injection": bool(self.prompt_injection),
            "content": bool(self.content),
            "moderation": bool(self.moderation),
            "custom": list(self.custom),
        }

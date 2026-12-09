"""ElevenLabs agent configuration, intelligence presets, and SOP procedures."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Final, Literal, Mapping, Sequence

from .constants import (
    DEFAULT_REALTIME_MODEL,
    DEFAULT_TTS_MODEL,
    LLM_DEEP_CANDIDATES,
    LLM_MODEL_DEEP_DEFAULT,
    LLM_MODEL_FAST,
    PROCEDURE_MAX_STEPS,
)
from .privacy import AgentPrivacy, DataCollectionField
from .validation import (
    _mapping_row,
    _normalize_identifier,
    _reject_unknown,
    _require_identifier,
    _require_text,
    _rows,
    _slugify,
)

# ---------------------------------------------------------------------------
# Konfigurasi agent ElevenLabs per tenant
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ElevenLabsAgentConfig:
    """Kontrak 1 Tenant = 1 ElevenLabs Agent (``eleven_realtime_v1_mini``).

    ``privacy`` selalu :class:`AgentPrivacy` default sehingga pemanggil tidak bisa
    membuat agent tanpa privasi v1.7. Voice cloning adalah pilihan deployment dan
    harus digerbangi pemanggil lewat :meth:`voice_cloning_allowed`.
    """

    tenant_id: str
    agent_name: str
    voice_id: str
    language: str = "en"  # en | id | multi — English is the default
    first_message: str | None = None
    system_prompt: str | None = None
    kb_limit: int | None = None
    concurrency_cap: int = 2
    data_collection: tuple[DataCollectionField, ...] = ()
    privacy: AgentPrivacy = field(default_factory=AgentPrivacy)
    realtime_model: str = DEFAULT_REALTIME_MODEL
    tts_model: str = DEFAULT_TTS_MODEL
    llm: str = "qwen36-35b-a3b"
    enable_booking: bool = False
    enable_voice_cloning: bool = False
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.tenant_id.strip():
            raise ValueError("tenant_id is required")
        if not self.agent_name.strip():
            raise ValueError("agent_name is required")
        if not self.voice_id.strip():
            raise ValueError("voice_id is required")
    # -- gerbang fitur ----------------------------------------------------
    def voice_cloning_allowed(self) -> bool:
        """Voice cloning is available whenever the deployment enabled it."""
        return self.enable_voice_cloning

    def kb_documents_allowed(self, current: int = 0) -> int:
        """Sisa slot dokumen KB; ``None`` = tanpa cap."""
        if self.kb_limit is None:
            return 2_147_483_647
        return max(0, int(self.kb_limit) - int(current))

    # -- payload API ------------------------------------------------------
    def to_agent_payload(self) -> dict[str, Any]:
        """Payload ``POST/PATCH /v1/convai/agents`` (tanpa API key, tanpa secret)."""
        payload: dict[str, Any] = {
            "name": self.agent_name,
            "conversation_config": {
                "agent": {
                    "first_message": self.first_message or "",
                    "language": self.language,
                    "prompt": {"prompt": self.system_prompt or ""},
                },
                "tts": {"voice_id": self.voice_id, "model_id": self.tts_model},
                "asr": {"user_input_audio_format": "pcm_16000"},
                "turn": {"turn_timeout": 7},
            },
            "platform_settings": {
                "privacy": self.privacy.to_payload(),
                # OpenAPI 29 Nov 2026: ``overrides.conversation_config_override``
                # adalah objek (ConversationConfigClientOverrideConfig), bukan
                # boolean. Objek kosong = tidak ada override dari klien.
                # ``text_behavior_overrides`` bukan milik platform_settings
                # (letaknya di conversation_config.agent), jadi tidak dikirim.
                "overrides": {"conversation_config_override": {}},
            },
            "tags": list(self.tags) or [f"tenant:{self.tenant_id}"],
        }
        if self.data_collection:
            payload["platform_settings"]["data_collection"] = {
                field.key: field.to_payload() for field in self.data_collection
            }
        return payload


# ---------------------------------------------------------------------------
# Profil kecerdasan (2 preset ramah bisnis)
# ---------------------------------------------------------------------------

LLMPresetCode = Literal["hemat", "mendalam"]


@dataclass(frozen=True, slots=True)
class LLMPreset:
    code: str
    model_id: str
    label_id: str
    description_id: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label_id,
            "description": self.description_id,
            "model_label": (
                "Cepat & hemat" if self.code == "hemat" else "Penalaran mendalam"
            ),
        }


LLM_PRESETS: Final = MappingProxyType(
    {
        "hemat": LLMPreset(
            code="hemat",
            model_id=LLM_MODEL_FAST,
            label_id="Cepat & Hemat",
            description_id=(
                "Jawaban cepat dan biaya paling ringan. Cocok untuk sebagian besar bisnis."
            ),
        ),
        "mendalam": LLMPreset(
            code="mendalam",
            model_id=LLM_MODEL_DEEP_DEFAULT,
            label_id="Penalaran Mendalam",
            description_id=(
                "Untuk pertanyaan berlapis dan penanganan keluhan rumit. Biaya lebih tinggi."
            ),
        ),
    }
)


def resolve_deep_llm(available: Sequence[str] | None = None) -> str | None:
    """Model preset "mendalam" yang aman-margin.

    ``available=None`` → model default terkunci; daftar kosong/tak cocok → ``None``
    supaya pemanggil bisa menurunkan preset ke "hemat" dengan peringatan jujur.
    """
    if available is None:
        return LLM_MODEL_DEEP_DEFAULT
    items = [str(item) for item in available]
    for candidate in LLM_DEEP_CANDIDATES:
        if candidate in items:
            return candidate
    return None


# ---------------------------------------------------------------------------
# SOP / Procedures
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AgentProcedure:
    procedure_id: str
    name: str
    trigger: str = ""
    steps: tuple[str, ...] = ()
    enabled: bool = True

    def __post_init__(self) -> None:
        _require_identifier(self.procedure_id, "SOP ID")
        _require_text(self.name, "SOP name", max_len=80)
        if len(self.trigger or "") > 200:
            raise ValueError("SOP usage notes are limited to 200 characters")
        if not 1 <= len(self.steps) <= PROCEDURE_MAX_STEPS:
            raise ValueError(f"SOP butuh 1–{PROCEDURE_MAX_STEPS} langkah")
        for step in self.steps:
            _require_text(step, "SOP step", max_len=400)

    def to_dict(self) -> dict[str, Any]:
        return {
            "procedure_id": self.procedure_id,
            "name": self.name,
            "trigger": self.trigger,
            "steps": list(self.steps),
            "enabled": self.enabled,
        }

    def to_payload(self) -> dict[str, Any]:
        return {
            "procedure": {
                "name": self.name,
                "trigger": self.trigger,
                "enabled": self.enabled,
                "steps": [
                    {"order": index + 1, "instruction": text}
                    for index, text in enumerate(self.steps)
                ],
            }
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AgentProcedure":
        row = _mapping_row(data, "SOP")
        allowed = {"procedure_id", "name", "trigger", "steps", "enabled", "id"}
        _reject_unknown(row, allowed, prefix="SOP")
        procedure_id = row.get("procedure_id") or row.get("id")
        if not procedure_id:
            procedure_id = _slugify(row.get("name"), fallback="sop")
        return cls(
            procedure_id=_normalize_identifier(procedure_id, fallback="sop"),
            name=str(row.get("name") or ""),
            trigger=str(row.get("trigger") or ""),
            steps=tuple(str(step) for step in _rows(row.get("steps"), "SOP step")),
            enabled=bool(row.get("enabled", True)),
        )

"""Kontrak data D-24: agent ElevenLabs, event kanal, dan status usage.

Kontrak ini adalah *bahasa bersama* antara tiga lapisan yang didekomposisi pada
sprint `feat/elevenlabs-pivot`:

* ``src/elevenlabs/`` — provisioning & webhook ElevenLabs ElevenAgents.
* ``src/channels/`` — ingress/egress omnichannel (Meta WhatsApp aktif, kanal lain
  sebagai *seam*).
* ``src/control_plane/`` — usage metering and concurrency leases.

Semuanya murni (tanpa I/O) kecuali dinyatakan lain, supaya mudah diuji dan tidak
menarik dependensi jaringan ke unit test.
"""

from __future__ import annotations

# Re-exported stdlib names: ``src.contracts.d24.X`` was importable before the
# split into this package, and the public-API lock compares the whole namespace.
import math  # noqa: F401
import re  # noqa: F401
from dataclasses import dataclass, field  # noqa: F401
from datetime import datetime  # noqa: F401
from types import MappingProxyType  # noqa: F401
from typing import Any, Final, Literal, Mapping, Sequence  # noqa: F401

from .agent import (  # noqa: F401
    AgentProcedure,
    ElevenLabsAgentConfig,
    LLMPreset,
    LLMPresetCode,
    LLM_PRESETS,
    resolve_deep_llm,
)
from .audio import (  # noqa: F401
    TTS_STYLE_PRESETS,
    AudioConfig,
    QueueConfig,
    TurnConfig,
    TtsStyleCode,
    TtsStylePreset,
    _TURN_EAGERNESS,
)
from .blueprint import AgentBlueprint, CompiledAgent, _BLUEPRINT_KEYS  # noqa: F401
from .catalog import (  # noqa: F401
    AgentTestScenario,
    TemplatePreviewTurn,
    TemplateStep,
)
from .channel import (  # noqa: F401
    CHANNEL_CAPABILITIES,
    LEGACY_PAUSED_QUOTA,
    PAUSED_USAGE_LIMIT,
    ChannelCapability,
    ChannelInboundEvent,
    ChannelKind,
    InboundKind,
    _HANDOFF_REASON_ALIASES,
    _PAUSED_LIMIT,
    normalize_handoff_reason,
)
from .constants import (  # noqa: F401
    DEFAULT_DEMO_VOICE_ID,
    DEFAULT_REALTIME_MODEL,
    DEFAULT_TTS_MODEL,
    EVALUATION_MAX_CRITERIA,
    GUARDRAIL_CUSTOM_MAX,
    GUARDRAIL_CUSTOM_MAX_CHARS,
    KB_CRAWL_MAX_PAGES,
    LLM_DEEP_CANDIDATES,
    LLM_MODEL_DEEP_DEFAULT,
    LLM_MODEL_FAST,
    PROCEDURE_MAX_STEPS,
    TOOL_WEBHOOK_TIMEOUT_S,
    WORKFLOW_MAX_EDGES,
    WORKFLOW_MAX_NODES,
    WORKFLOW_NODE_TYPES,
)
from .media import MediaRef  # noqa: F401
from .privacy import (  # noqa: F401
    PRIVACY_V17,
    AgentPrivacy,
    DataCollectionField,
    privacy_v17,
)
from .quality import (  # noqa: F401
    EvaluationConfig,
    EvaluationCriterion,
    GuardrailsConfig,
    _CONTENT_CATEGORIES,
    _MODERATION_CATEGORIES,
    _guardrail_categories,
)
from .reports import PostCallReport  # noqa: F401
from .templates import AgentTemplate  # noqa: F401
from .tools import (  # noqa: F401
    MANAGED_TOOL_KINDS,
    ManagedToolConfig,
    ManagedToolKind,
)
from .usage import UsageState  # noqa: F401
from .validation import (  # noqa: F401
    _ID_RE,
    _SLUG_RE,
    _id_number,
    _mapping_row,
    _normalize_identifier,
    _number,
    _optional_mapping,
    _reject_unknown,
    _require_identifier,
    _require_slug,
    _require_text,
    _rows,
    _slugify,
)
from .workflow import (  # noqa: F401
    AgentWorkflow,
    WorkflowEdge,
    WorkflowNode,
    WorkflowNodeType,
)

__all__ = [
    "CHANNEL_CAPABILITIES",
    "DEFAULT_DEMO_VOICE_ID",
    "EVALUATION_MAX_CRITERIA",
    "GUARDRAIL_CUSTOM_MAX",
    "GUARDRAIL_CUSTOM_MAX_CHARS",
    "KB_CRAWL_MAX_PAGES",
    "LLM_DEEP_CANDIDATES",
    "LLM_MODEL_DEEP_DEFAULT",
    "LLM_MODEL_FAST",
    "LLM_PRESETS",
    "MANAGED_TOOL_KINDS",
    "PRIVACY_V17",
    "PROCEDURE_MAX_STEPS",
    "TOOL_WEBHOOK_TIMEOUT_S",
    "TTS_STYLE_PRESETS",
    "WORKFLOW_MAX_EDGES",
    "WORKFLOW_MAX_NODES",
    "WORKFLOW_NODE_TYPES",
    "AgentBlueprint",
    "AgentPrivacy",
    "AgentProcedure",
    "AgentTemplate",
    "AgentTestScenario",
    "AgentWorkflow",
    "AudioConfig",
    "ChannelCapability",
    "ChannelInboundEvent",
    "ChannelKind",
    "CompiledAgent",
    "DEFAULT_REALTIME_MODEL",
    "DEFAULT_TTS_MODEL",
    "DataCollectionField",
    "ElevenLabsAgentConfig",
    "EvaluationConfig",
    "EvaluationCriterion",
    "GuardrailsConfig",
    "InboundKind",
    "LLMPreset",
    "LLMPresetCode",
    "ManagedToolConfig",
    "ManagedToolKind",
    "MediaRef",
    "PostCallReport",
    "QueueConfig",
    "UsageState",
    "TemplatePreviewTurn",
    "TemplateStep",
    "TurnConfig",
    "TtsStyleCode",
    "TtsStylePreset",
    "WorkflowEdge",
    "WorkflowNode",
    "WorkflowNodeType",
    "privacy_v17",
    "resolve_deep_llm",
]

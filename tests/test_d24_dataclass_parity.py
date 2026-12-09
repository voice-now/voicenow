"""Parity lock for every dataclass exported by :mod:`src.contracts.d24`.

The snapshot below was captured from the single-module contract as it stood on
``main`` before this slice (``src/contracts/d24.py``, base commit ``f6b1223``).
It pins, per class, the ``frozen`` flag and every field's name, annotation
string, default and default-factory presence, so moving code between modules
cannot silently reorder fields, change a default, or loosen a dataclass.

The same file must pass against the old single-module tree and against the
split package: run it with ``PYTHONPATH`` pointing at either checkout.
"""

from __future__ import annotations

import dataclasses
from typing import Final

import pytest

import src.contracts.d24 as d24

EXPECTED: Final = {
    "AgentBlueprint": {
        "frozen": True,
        "fields": (
            ('agent_name', 'str', '<MISSING>', None),
            ('greeting', 'str', '<MISSING>', None),
            ('business_focus', 'str', '<MISSING>', None),
            ('workflow', 'AgentWorkflow', '<MISSING>', None),
            ('audio', 'AudioConfig', '<MISSING>', None),
            ('template_id', 'str | None', 'None', None),
            ('language', 'str', "'id'", None),
            ('procedures', 'tuple[AgentProcedure, ...]', '()', None),
            ('turn', 'TurnConfig', '<MISSING>', 'TurnConfig'),
            ('queue', 'QueueConfig', '<MISSING>', 'QueueConfig'),
            ('llm_preset', 'str', "'hemat'", None),
            ('data_collection', 'tuple[DataCollectionField, ...]', '()', None),
            ('evaluation', 'EvaluationConfig', '<MISSING>', 'EvaluationConfig'),
            ('guardrails', 'GuardrailsConfig', '<MISSING>', 'GuardrailsConfig'),
            ('tools', 'tuple[ManagedToolConfig, ...]', '()', None),
        ),
    },
    "AgentPrivacy": {
        "frozen": True,
        "fields": (
            ('record_voice', 'bool', 'False', None),
            ('retention_days', 'int', '0', None),
            ('delete_audio', 'bool', 'True', None),
            ('delete_transcript_and_pii', 'bool', 'True', None),
        ),
    },
    "AgentProcedure": {
        "frozen": True,
        "fields": (
            ('procedure_id', 'str', '<MISSING>', None),
            ('name', 'str', '<MISSING>', None),
            ('trigger', 'str', "''", None),
            ('steps', 'tuple[str, ...]', '()', None),
            ('enabled', 'bool', 'True', None),
        ),
    },
    "AgentTemplate": {
        "frozen": True,
        "fields": (
            ('template_id', 'str', '<MISSING>', None),
            ('vertical', 'str', '<MISSING>', None),
            ('name', 'str', '<MISSING>', None),
            ('tagline', 'str', '<MISSING>', None),
            ('industries', 'tuple[str, ...]', '<MISSING>', None),
            ('greeting', 'str', '<MISSING>', None),
            ('business_focus', 'str', '<MISSING>', None),
            ('steps', 'tuple[TemplateStep, ...]', '<MISSING>', None),
            ('data_fields', 'tuple[DataCollectionField, ...]', '()', None),
            ('evaluation', 'tuple[EvaluationCriterion, ...]', '()', None),
            ('procedures', 'tuple[AgentProcedure, ...]', '()', None),
            ('guardrails_custom', 'tuple[str, ...]', '()', None),
            ('knowledge_suggestions', 'tuple[str, ...]', '()', None),
            ('test_scenarios', 'tuple[AgentTestScenario, ...]', '()', None),
            ('preview_turns', 'tuple[TemplatePreviewTurn, ...]', '()', None),
            ('recommended_plan', 'str', "''", None),
        ),
    },
    "AgentTestScenario": {
        "frozen": True,
        "fields": (
            ('test_id', 'str', '<MISSING>', None),
            ('name', 'str', '<MISSING>', None),
            ('description', 'str', "''", None),
            ('utterances', 'tuple[str, ...]', '()', None),
            ('expected_behavior', 'str', "''", None),
            ('template_id', 'str | None', 'None', None),
        ),
    },
    "AgentWorkflow": {
        "frozen": True,
        "fields": (
            ('nodes', 'tuple[WorkflowNode, ...]', '<MISSING>', None),
            ('edges', 'tuple[WorkflowEdge, ...]', '<MISSING>', None),
            ('prevent_subagent_loops', 'bool', 'True', None),
        ),
    },
    "AudioConfig": {
        "frozen": True,
        "fields": (
            ('voice_id', 'str', '<MISSING>', None),
            ('voice_name', 'str', "''", None),
            ('style', 'str', "'ramah'", None),
            ('speed', 'float | None', 'None', None),
            ('stability', 'float | None', 'None', None),
        ),
    },
    "ChannelCapability": {
        "frozen": True,
        "fields": (
            ('kind', 'ChannelKind', '<MISSING>', None),
            ('label', 'str', '<MISSING>', None),
            ('active', 'bool', '<MISSING>', None),
            ('voice', 'bool', 'False', None),
            ('messaging', 'bool', 'True', None),
            ('coexistence', 'bool', 'False', None),
            ('notes', 'str', "''", None),
        ),
    },
    "ChannelInboundEvent": {
        "frozen": True,
        "fields": (
            ('channel', 'ChannelKind', '<MISSING>', None),
            ('tenant_id', 'str', '<MISSING>', None),
            ('event_id', 'str', '<MISSING>', None),
            ('kind', 'InboundKind', '<MISSING>', None),
            ('sender', 'str', '<MISSING>', None),
            ('recipient', 'str', '<MISSING>', None),
            ('occurred_at', 'datetime', '<MISSING>', None),
            ('text', 'str | None', 'None', None),
            ('media', 'tuple[MediaRef, ...]', '()', None),
            ('provider_thread_id', 'str | None', 'None', None),
            ('raw', 'Mapping[str, Any]', '<MISSING>', 'ChannelInboundEvent.<lambda>'),
        ),
    },
    "CompiledAgent": {
        "frozen": True,
        "fields": (
            ('agent_payload', 'dict[str, Any]', '<MISSING>', None),
            ('procedures', 'tuple[dict[str, Any], ...]', '()', None),
            ('tools', 'tuple[dict[str, Any], ...]', '()', None),
            ('secrets', 'tuple[dict[str, Any], ...]', '()', None),
            ('knowledge_base', 'tuple[dict[str, Any], ...]', '()', None),
            ('tests', 'tuple[dict[str, Any], ...]', '()', None),
            ('notes', 'tuple[str, ...]', '()', None),
        ),
    },
    "DataCollectionField": {
        "frozen": True,
        "fields": (
            ('key', 'str', '<MISSING>', None),
            ('type', "Literal['string', 'number', 'boolean', 'enum']", "'string'", None),
            ('description', 'str', "''", None),
            ('required', 'bool', 'False', None),
            ('values', 'tuple[str, ...]', '()', None),
        ),
    },
    "ElevenLabsAgentConfig": {
        "frozen": True,
        "fields": (
            ('tenant_id', 'str', '<MISSING>', None),
            ('agent_name', 'str', '<MISSING>', None),
            ('voice_id', 'str', '<MISSING>', None),
            ('language', 'str', "'en'", None),
            ('first_message', 'str | None', 'None', None),
            ('system_prompt', 'str | None', 'None', None),
            ('kb_limit', 'int | None', 'None', None),
            ('concurrency_cap', 'int', '2', None),
            ('data_collection', 'tuple[DataCollectionField, ...]', '()', None),
            ('privacy', 'AgentPrivacy', '<MISSING>', 'AgentPrivacy'),
            ('realtime_model', 'str', "'realtime-v1'", None),
            ('tts_model', 'str', "'tts-v1'", None),
            ('llm', 'str', "'qwen36-35b-a3b'", None),
            ('enable_booking', 'bool', 'False', None),
            ('enable_voice_cloning', 'bool', 'False', None),
            ('tags', 'tuple[str, ...]', '()', None),
        ),
    },
    "EvaluationConfig": {
        "frozen": True,
        "fields": (
            ('criteria', 'tuple[EvaluationCriterion, ...]', '()', None),
        ),
    },
    "EvaluationCriterion": {
        "frozen": True,
        "fields": (
            ('criterion_id', 'str', '<MISSING>', None),
            ('name', 'str', '<MISSING>', None),
            ('description', 'str', "''", None),
            ('pass_condition', 'str', "''", None),
        ),
    },
    "GuardrailsConfig": {
        "frozen": True,
        "fields": (
            ('focus', 'bool', 'True', None),
            ('prompt_injection', 'bool', 'True', None),
            ('content', 'bool', 'False', None),
            ('moderation', 'bool', 'True', None),
            ('custom', 'tuple[str, ...]', '()', None),
        ),
    },
    "LLMPreset": {
        "frozen": True,
        "fields": (
            ('code', 'str', '<MISSING>', None),
            ('model_id', 'str', '<MISSING>', None),
            ('label_id', 'str', '<MISSING>', None),
            ('description_id', 'str', '<MISSING>', None),
        ),
    },
    "ManagedToolConfig": {
        "frozen": True,
        "fields": (
            ('kind', 'str', '<MISSING>', None),
            ('enabled', 'bool', 'True', None),
            ('label', 'str', "''", None),
            ('webhook_url', 'str', "''", None),
            ('webhook_name', 'str', "''", None),
            ('notify_channel', 'str', "'whatsapp'", None),
            ('notify_target', 'str', "''", None),
            ('secret_ref', 'str', "''", None),
        ),
    },
    "MediaRef": {
        "frozen": True,
        "fields": (
            ('kind', "Literal['image', 'audio', 'video', 'document', 'sticker', 'unknown']", "'unknown'", None),
            ('mime_type', 'str | None', 'None', None),
            ('provider_id', 'str | None', 'None', None),
            ('caption', 'str | None', 'None', None),
        ),
    },
    "PostCallReport": {
        "frozen": True,
        "fields": (
            ('tenant_id', 'str', '<MISSING>', None),
            ('conversation_id', 'str', '<MISSING>', None),
            ('duration_seconds', 'int', '<MISSING>', None),
            ('answered', 'bool', 'True', None),
            ('channel', 'ChannelKind', "'whatsapp'", None),
            ('data_collection', 'Mapping[str, Any]', '<MISSING>', 'PostCallReport.<lambda>'),
        ),
    },
    "QueueConfig": {
        "frozen": True,
        "fields": (
            ('enabled', 'bool', 'False', None),
            ('wait_timeout_seconds', 'int', '60', None),
            ('hold_audio', 'str', "'none'", None),
            ('hold_audio_url', 'str', "''", None),
        ),
    },
    "TemplatePreviewTurn": {
        "frozen": True,
        "fields": (
            ('customer', 'str', '<MISSING>', None),
            ('agent', 'str', '<MISSING>', None),
        ),
    },
    "TemplateStep": {
        "frozen": True,
        "fields": (
            ('kind', 'str', '<MISSING>', None),
            ('label', 'str', '<MISSING>', None),
            ('instruction', 'str', "''", None),
            ('next_label', 'str | None', 'None', None),
            ('tool_kind', 'str | None', 'None', None),
        ),
    },
    "TtsStylePreset": {
        "frozen": True,
        "fields": (
            ('code', 'str', '<MISSING>', None),
            ('label_id', 'str', '<MISSING>', None),
            ('description_id', 'str', '<MISSING>', None),
            ('stability', 'float', '<MISSING>', None),
            ('speed', 'float', '<MISSING>', None),
            ('similarity_boost', 'float', '<MISSING>', None),
            ('expressive_mode', 'bool', '<MISSING>', None),
        ),
    },
    "TurnConfig": {
        "frozen": True,
        "fields": (
            ('style', 'str', "'normal'", None),
            ('turn_timeout_s', 'float', '7.0', None),
            ('noisy_environment_detection', 'bool', 'False', None),
            ('soft_timeout_enabled', 'bool', 'True', None),
        ),
    },
    "UsageState": {
        "frozen": True,
        "fields": (
            ('tenant_id', 'str', '<MISSING>', None),
            ('balance', 'int', '<MISSING>', None),
            ('limit_units', 'int', '<MISSING>', None),
            ('used_units', 'int', '<MISSING>', None),
            ('concurrency_active', 'int', '0', None),
            ('concurrency_cap', 'int', '2', None),
        ),
    },
    "WorkflowEdge": {
        "frozen": True,
        "fields": (
            ('source', 'str', '<MISSING>', None),
            ('target', 'str', '<MISSING>', None),
            ('condition', 'str', "''", None),
        ),
    },
    "WorkflowNode": {
        "frozen": True,
        "fields": (
            ('node_id', 'str', '<MISSING>', None),
            ('type', 'WorkflowNodeType', '<MISSING>', None),
            ('label', 'str', '<MISSING>', None),
            ('instruction', 'str', "''", None),
            ('tool_kind', 'str | None', 'None', None),
            ('transfer_to', 'str | None', 'None', None),
        ),
    },
}


def _describe(cls: type) -> dict:
    return {
        "frozen": cls.__dataclass_params__.frozen,
        "fields": tuple(
            (
                item.name,
                str(item.type),
                "<MISSING>"
                if item.default is dataclasses.MISSING
                else repr(item.default),
                None
                if item.default_factory is dataclasses.MISSING
                else item.default_factory.__qualname__,
            )
            for item in dataclasses.fields(cls)
        ),
    }


def _exported_dataclasses() -> dict[str, type]:
    return {
        name: obj
        for name, obj in vars(d24).items()
        if isinstance(obj, type) and dataclasses.is_dataclass(obj)
    }


def test_every_exported_dataclass_is_locked() -> None:
    """A new or renamed dataclass must update the snapshot deliberately."""
    assert set(_exported_dataclasses()) == set(EXPECTED)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_dataclass_field_parity(name: str) -> None:
    cls = getattr(d24, name)
    assert dataclasses.is_dataclass(cls), f"{name} is no longer a dataclass"
    assert _describe(cls) == EXPECTED[name]

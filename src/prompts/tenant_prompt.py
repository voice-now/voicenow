"""Compatibility facade for the tenant prompt API.

The greeting/text helpers now live in :mod:`src.prompts.blocks.greeting`, the
workflow/flow renderers in :mod:`src.prompts.blocks.workflow` and
:mod:`src.prompts.blocks.flow`, and the builder itself in
:mod:`src.prompts.compose`. Every name callers import from
``src.prompts.tenant_prompt`` stays importable from here unchanged.
"""

from __future__ import annotations

from src.prompts.blocks.capture import _COLLECT_LABELS
from src.prompts.blocks.flow import (
    _render_flow_sections,
    _vertical_label,
    tenant_has_flow,
)
from src.prompts.blocks.greeting import (
    AGENT_NAME_TOKEN,
    GREETING_HEAD,
    S2S_GREETING_LINE,
    _FROM,
    _HELLO,
    _REGISTER_BAIT,
    _SALAM_BANDS,
    _WITH_NAME,
    _address_reg_or_default,
    _greeting_now,
    _loc,
    apply_agent_name,
    build_tenant_greeting,
    business_name_for_speech,
    default_greeting,
    greeting_from_kb_identity,
    greeting_variants_for_identity,
    greeting_variants_for_tenant,
    greeting_variants_from_kb_identity,
    resolve_agent_name,
    time_salutation,
)
from src.prompts.blocks.guardrails import (
    _AFTER_HOURS_LINES,
    _HUMAN_REQUEST_LINES,
    _RETRIEVAL_RULES,
    _UNSURE_LINES,
)
from src.prompts.blocks.workflow import (
    _WORKFLOW_FALLBACK_LINE,
    _WORKFLOW_INTENT_LINES,
    _render_workflow_sections,
)
from src.prompts.compose import build_tenant_system_prompt

__all__ = [
    "AGENT_NAME_TOKEN",
    "apply_agent_name",
    "build_tenant_greeting",
    "build_tenant_system_prompt",
    "business_name_for_speech",
    "default_greeting",
    "greeting_from_kb_identity",
    "greeting_variants_for_identity",
    "greeting_variants_for_tenant",
    "greeting_variants_from_kb_identity",
    "resolve_agent_name",
    "tenant_has_flow",
    "time_salutation",
]

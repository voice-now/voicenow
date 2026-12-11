"""Compatibility facade for the tenant prompt API.

The greeting/text helpers live in :mod:`src.prompts.blocks.greeting`, the
workflow/flow renderers in :mod:`src.prompts.blocks.workflow` and
:mod:`src.prompts.blocks.flow`, and the builder itself in
:mod:`src.prompts.compose`. Public names and the renderer seams that tests pin
stay importable from here unchanged.
"""

from __future__ import annotations

from src.prompts.blocks.flow import (
    _render_flow_sections,
    _vertical_label,
    tenant_has_flow,
)
from src.prompts.blocks.greeting import (
    AGENT_NAME_TOKEN,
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
from src.prompts.blocks.workflow import _render_workflow_sections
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
    "_render_flow_sections",
    "_render_workflow_sections",
    "_vertical_label",
]

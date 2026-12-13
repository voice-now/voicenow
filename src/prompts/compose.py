"""Compose a system prompt from the ordered section registry.

``build_system_prompt`` decides which sections are selected for an intent and
prompt mode, renders each one through the block modules, and substitutes the
identity tokens once at the end. The inputs that change the output are
``intent``, ``mode`` (legacy/s2s), ``locale``, the demo flags, and the
persona/tone/tool overrides.

The old monolithic body is split into named decisions: option resolution,
section ordering, name selection, renderer table, demo content, standard
section rendering and token substitution.

Split layout (``src/prompts/parts/compose/``), imported in this order:

  registry         the ordered section tables and ``selected_section_names``
  system           ``_Options``, section order/selection and ``build_system_prompt``
  tenant_persona   vertical profile, persona template, call goal, exemplars
  tenant_sections  the ``## SECTION`` renderers and ``build_tenant_system_prompt``

Every name the parts define is re-exported here unchanged, so
``from src.prompts.compose import ...`` and ``dir()`` keep working, and the
``src.prompts.tenant_prompt`` / ``src.prompts.sections`` compatibility facades
keep importing the same objects.
"""

from __future__ import annotations

# registry
from src.prompts.parts.compose.registry import (
    SECTIONS,
    _ANGKA_FN,
    _BAHASA_FN,
    _BICARA_FN,
    _CONTOH_DIALOG_FN,
    _KONFIRMASI_FN,
    _MODE_SECTIONS,
    _S2S_ONLY_SECTIONS,
    _S2S_SECTIONS,
    _SITUASI_FN,
    _WAKTU_FN,
    selected_section_names,
)

# system
from src.prompts.parts.compose.system import (
    _DEMO_SALES_SECTIONS,
    _DEMO_SKIP_SECTIONS,
    _Options,
    _demo_content,
    _demo_context,
    _demo_info_inti,
    _render_standard,
    _renderer_table,
    _resolve_options,
    _section_order,
    _section_record,
    _selected_names,
    _substitute_identity_tokens,
    build_system_prompt,
)

# tenant_persona
from src.prompts.parts.compose.tenant_persona import (
    _TENANT_LOCATION_FALLBACK,
    _build_tenant_persona,
    _clean_exemplars,
    _load_vertical_profile,
    _resolve_tenant_persona,
)

# tenant_sections
from src.prompts.parts.compose.tenant_sections import (
    _substitute_tenant_tokens,
    _tenant_after_hours_section,
    _tenant_base_parts,
    _tenant_business_info_section,
    _tenant_collect_section,
    _tenant_escalation_section,
    _tenant_examples_section,
    _tenant_goal_section,
    _tenant_greeting_section,
    _tenant_kb_basic,
    _tenant_rule_sections,
    _tenant_workflow_config,
    build_tenant_system_prompt,
)

__all__ = [
    "SECTIONS",
    "_ANGKA_FN",
    "_BAHASA_FN",
    "_BICARA_FN",
    "_CONTOH_DIALOG_FN",
    "_DEMO_SALES_SECTIONS",
    "_DEMO_SKIP_SECTIONS",
    "_KONFIRMASI_FN",
    "_MODE_SECTIONS",
    "_Options",
    "_S2S_ONLY_SECTIONS",
    "_S2S_SECTIONS",
    "_SITUASI_FN",
    "_TENANT_LOCATION_FALLBACK",
    "_WAKTU_FN",
    "_build_tenant_persona",
    "_clean_exemplars",
    "_demo_content",
    "_demo_context",
    "_demo_info_inti",
    "_load_vertical_profile",
    "_render_standard",
    "_renderer_table",
    "_resolve_options",
    "_resolve_tenant_persona",
    "_section_order",
    "_section_record",
    "_selected_names",
    "_substitute_identity_tokens",
    "_substitute_tenant_tokens",
    "_tenant_after_hours_section",
    "_tenant_base_parts",
    "_tenant_business_info_section",
    "_tenant_collect_section",
    "_tenant_escalation_section",
    "_tenant_examples_section",
    "_tenant_goal_section",
    "_tenant_greeting_section",
    "_tenant_kb_basic",
    "_tenant_rule_sections",
    "_tenant_workflow_config",
    "build_system_prompt",
    "build_tenant_system_prompt",
    "selected_section_names",
]

"""Compose a system prompt from the ordered section registry.

``build_system_prompt`` decides which sections are selected for an intent and
prompt mode, renders each one through the block modules, and substitutes the
identity tokens once at the end. The inputs that change the output are
``intent``, ``mode`` (legacy/s2s), ``locale``, the demo flags, and the
persona/tone/tool overrides.

The old monolithic body is split into named decisions: option resolution,
section ordering, name selection, renderer table, demo content, standard
section rendering and token substitution.

Split layout (``src/prompts/parts/compose/``), loaded in this order by
``src/_source_parts.py``:

  registry         the ordered section tables and ``selected_section_names``
  system           ``_Options``, section order/selection and ``build_system_prompt``
  tenant_persona   vertical profile, persona template, call goal, exemplars
  tenant_sections  the ``## SECTION`` renderers and ``build_tenant_system_prompt``

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.prompts.compose import ...``, ``dir()`` and every
monkeypatched name on this path keep working unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/compose",
    ("registry", "system", "tenant_persona", "tenant_sections"),
)

del load_parts

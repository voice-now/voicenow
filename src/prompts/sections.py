"""Compatibility facade for the legacy prompt-section module.

The implementation now lives in :mod:`src.prompts.compose` (section registry and
`build_system_prompt`) and in the :mod:`src.prompts.blocks` package (one module
per block family). Every name that callers and tests import from
``src.prompts.sections`` is re-exported here unchanged, so the refactor needs no
caller edits.
"""

from __future__ import annotations

from src.prompts.blocks.business_info import _render_info_inti
from src.prompts.blocks.demo import (
    _demo_sales_section,
    _effective_persona,
    render_objections,
)
from src.prompts.blocks.examples import _render_contoh_dialog, render_contoh_dialog
from src.prompts.blocks.kb_identity import (
    DEFAULT_PERSONA,
    _kb_address,
    _kb_agent_name,
    _kb_business_name,
    _kb_location,
)
from src.prompts.blocks.objective import _render_goal
from src.prompts.blocks.persona import _render_persona, agent_name_s2s
from src.prompts.blocks.speech import _render_angka, _render_bicara
from src.prompts.blocks.time import (
    _now,
    _render_tanggal_s2s,
    _render_waktu,
    _tz_wib_label,
    render_s2s_now_line,
)
from src.prompts.blocks.tools import _build_tools_section
from src.prompts.compose import (
    SECTIONS,
    _MODE_SECTIONS,
    _S2S_ONLY_SECTIONS,
    _S2S_SECTIONS,
    build_system_prompt,
    selected_section_names,
)
from src.prompts.locales import normalize_locale

__all__ = [
    "DEFAULT_PERSONA",
    "SECTIONS",
    "build_system_prompt",
    "selected_section_names",
    "normalize_locale",
    "render_objections",
    "render_contoh_dialog",
    "render_s2s_now_line",
    "agent_name_s2s",
]

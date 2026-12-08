"""Compatibility facade for the legacy prompt-section module.

The implementation now lives in :mod:`src.prompts.compose` (section registry and
``build_system_prompt``) and in the :mod:`src.prompts.blocks` package (one module
per block family). The public names and the section-helper seams that tests and
the /knowledge preview use stay importable from here unchanged.
"""

from __future__ import annotations

from src.prompts.blocks.business_info import _render_info_inti
from src.prompts.blocks.demo import _demo_sales_section, render_objections
from src.prompts.blocks.examples import _render_contoh_dialog, render_contoh_dialog
from src.prompts.blocks.kb_identity import DEFAULT_PERSONA, _kb_address
from src.prompts.blocks.objective import _render_goal
from src.prompts.blocks.persona import _render_persona, agent_name_s2s
from src.prompts.blocks.speech import _render_angka, _render_bicara
from src.prompts.blocks.time import (
    _now,
    _render_tanggal_s2s,
    _render_waktu,
    render_s2s_now_line,
)
from src.prompts.blocks.tools import _build_tools_section
from src.prompts.compose import SECTIONS, build_system_prompt, selected_section_names
from src.prompts.locales import normalize_locale

__all__ = [
    "DEFAULT_PERSONA",
    "SECTIONS",
    "agent_name_s2s",
    "build_system_prompt",
    "normalize_locale",
    "render_contoh_dialog",
    "render_objections",
    "render_s2s_now_line",
    "selected_section_names",
    "_build_tools_section",
    "_now",
    "_demo_sales_section",
    "_kb_address",
    "_render_angka",
    "_render_bicara",
    "_render_contoh_dialog",
    "_render_goal",
    "_render_info_inti",
    "_render_persona",
    "_render_tanggal_s2s",
    "_render_waktu",
]

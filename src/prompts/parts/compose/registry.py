"""The ordered section registry for the section-based system prompt.

Part of ``src/prompts/compose.py``; see ``src/_source_parts.py`` for why the parts
are executed into the facade's namespace instead of being imported.
"""
from __future__ import annotations

from typing import Callable

from src.prompts import knowledge
from src.prompts.blocks.business_info import _render_info_inti
from src.prompts.blocks.capture import konfirmasi_rules
from src.prompts.blocks.examples import _render_contoh_dialog
from src.prompts.blocks.kb_identity import _kb_address
from src.prompts.blocks.objective import _render_goal
from src.prompts.blocks.persona import _render_persona
from src.prompts.blocks.speech import (
    _render_angka,
    _render_bicara,
    angka_rules,
    bahasa_rules,
    situasi_rules,
)
from src.prompts.blocks.time import _render_tanggal_s2s, _render_waktu
from src.prompts.blocks.tools import _build_tools_section
from src.prompts.intent_router import select_sections


_BICARA_FN: Callable[[], str] = _render_bicara
_BAHASA_FN: Callable[[], str] = lambda: bahasa_rules()  # varian legacy (default)
_SITUASI_FN: Callable[[], str] = lambda: situasi_rules(_kb_address())
_CONTOH_DIALOG_FN: Callable[[], str] = _render_contoh_dialog
_KONFIRMASI_FN: Callable[[], str] = lambda: konfirmasi_rules(_kb_address())
_ANGKA_FN: Callable[[], str] = lambda: angka_rules()
_WAKTU_FN: Callable[[], str] = lambda: _render_waktu()

SECTIONS: list[tuple[str, Callable[[], str]]] = [
    ("PERSONA", _render_persona),
    # CTX-03: demo entry context — renders None when demo_context is absent
    # (skip, same pattern as TUJUAN_PANGGILAN); the real content is injected by
    # build_system_prompt.
    ("KONTEKS_PANGGILAN", lambda: None),
    ("TUJUAN_PANGGILAN", _render_goal),  # BT-04: None -> skipped (no pinned vertical)
    ("ATURAN_BICARA", _BICARA_FN),
    ("BAHASA", _BAHASA_FN),
    ("SITUASI", _SITUASI_FN),
    ("CONTOH_DIALOG", _CONTOH_DIALOG_FN),
    ("KONFIRMASI", _KONFIRMASI_FN),
    ("ANGKA", _ANGKA_FN),
    ("WAKTU", _WAKTU_FN),
    ("PENAWARAN", lambda: knowledge.render_section("offerings")),
    ("KEBIJAKAN", lambda: knowledge.render_section("policies")),
    ("FAQ", lambda: knowledge.render_section("faq")),
    # DEMO-KB-LEGAL: legal policies (terms/privacy/refund) and payment.
    ("LEGAL", lambda: knowledge.render_section("legal")),
    ("PEMBAYARAN", lambda: knowledge.render_section("payment")),
    ("TOOL", _build_tools_section),
]

# HUM-06 (§6.4): sections that exist ONLY in the S2S variant. Deliberately
# outside SECTIONS so the public section list (/api/knowledge -> preview chips)
# does not change; the legacy/demo variants never see these.
_S2S_ONLY_SECTIONS: dict[str, Callable[[], str]] = {
    "INFO_INTI": _render_info_inti,
    # Task 10: S2S date line — S2S drops the legacy WAKTU section, so the date
    # is injected here (exactly once, not appended per turn).
    "TANGGAL": lambda: _render_tanggal_s2s(),
}

# HUM-06 (§6.4): section order for the S2S variant, rendered by the SAME
# builder (`build_system_prompt(mode="s2s")`), not a second prompt system.
_S2S_SECTIONS: tuple[str, ...] = (
    "PERSONA",
    "INFO_INTI",
    "TANGGAL",
    "ATURAN_BICARA",
    "KONFIRMASI",
    "TUJUAN_PANGGILAN",
    "TOOL",
    "ANGKA",
    "CONTOH_DIALOG",
)

_MODE_SECTIONS: dict[str, Callable[[str, str], str]] = {
    # PERSONA: the persona_override/tone branch in build_system_prompt wins; outside
    # that, the S2S variant uses the staff shape + voice-aligned name (§6.1/§6.4).
    "PERSONA": lambda mode, locale: _render_persona(mode=mode, locale=locale),
    "TUJUAN_PANGGILAN": lambda mode, locale: _render_goal(mode, locale),
    "ATURAN_BICARA": _render_bicara,
    "BAHASA": lambda mode, locale: bahasa_rules(mode, locale=locale),
    "SITUASI": lambda mode, locale: situasi_rules(_kb_address(), locale=locale),
    "KONFIRMASI": lambda mode, locale: konfirmasi_rules(_kb_address(), mode=mode, locale=locale),
    "ANGKA": _render_angka,
    "CONTOH_DIALOG": _render_contoh_dialog,
    # TOOL: the `_tools is not None` branch in build_system_prompt handles
    # allowed_tools; this lambda renders TOOL without a filter (mode-aware).
    "TOOL": lambda mode, locale: _build_tools_section(mode=mode, locale=locale),
}


def selected_section_names(intent: str = "default") -> list[str]:
    """Section names rendered for ``intent``, in ``SECTIONS`` order.

    Used by the /knowledge preview and by tests. An unknown intent falls back to
    the router's default set, so the result is never empty.
    """
    selected = set(select_sections(intent))
    return [name for name, _ in SECTIONS if name in selected]

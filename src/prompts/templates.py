"""Compatibility facade over the prompt block modules.

Historically this file held every raw template and builder. The text now lives
in :mod:`src.prompts.blocks` (one module per block family) and in
:mod:`src.prompts.locales` (locale selection); every name that callers import
from ``src.prompts.templates`` is re-exported here unchanged.

Each builder's docstring in the owning block states what it produces and which
inputs change the output.
"""

from __future__ import annotations

from src.prompts.blocks.address import (
    ADDRESS_REGISTERS,
    PERSONALITY_BLOCKS,
    _ADDRESS,
    _ADDRESS_EN,
    _PERSONALITY_BLOCKS_ALT,
    _VARIANTS,
    _VARIANTS_EN,
    _address_or_default,
    address_block,
    address_en,
    closing_variant,
    personality_block,
    pick_variant,
)
from src.prompts.blocks.capture import (
    _KONFIRMASI_LEGACY_ASK,
    _KONFIRMASI_LEGACY_HEAD,
    _KONFIRMASI_S2S_ASK,
    _KONFIRMASI_S2S_HEAD,
    capture_followup_enabled,
    konfirmasi_rules,
)
from src.prompts.blocks.examples import (
    CONTOH_DIALOG,
    CONTOH_DIALOG_S2S,
    _CONTOH_DIALOG,
    _CONTOH_DIALOG_S2S,
    contoh_dialog,
    contoh_dialog_s2s,
)
from src.prompts.blocks.persona import (
    DEFAULT_VOICE_AGENT_NAME,
    PERSONA_TEMPLATE,
    STAFF_PERSONA_S2S,
    _PERSONA_TEMPLATE,
    _STAFF_PERSONA_S2S,
    agent_name_for_voice,
    persona_template,
    staff_persona_s2s,
    strip_location_clause,
    voice_agent_name,
)
from src.prompts.blocks.speech import (
    ANGKA_RULES,
    ANGKA_RULES_S2S,
    ATURAN_TOOL_S2S,
    BAHASA_RULES,
    BAHASA_RULES_S2S,
    PANDUAN_SUARA_S2S,
    _ANGKA_RULES,
    _ANGKA_RULES_S2S,
    _ATURAN_TOOL_S2S,
    _BAHASA_RULES,
    _BAHASA_RULES_S2S,
    _BICARA_BODY,
    _MARKUP_RULES,
    _PANDUAN_SUARA_S2S,
    _PAREN_RULE,
    _SAPAAN_S2S,
    _SITUASI_BODY,
    _SITUASI_MINI_S2S,
    _TAG_RULE,
    _TTS_BLOCK,
    _VERBOSITY_S2S,
    angka_rules,
    angka_rules_s2s,
    aturan_tool_s2s,
    bahasa_rules,
    bicara_rules,
    markup_rules,
    panduan_suara_s2s,
    situasi_mini_s2s,
    situasi_rules,
)
from src.prompts.blocks.tools import (
    TOOL_DESC_S2S,
    TOOL_PARAM_DROP_S2S,
    compact_tools_for_s2s,
    tool_desc_s2s,
)
from src.prompts.locales import LOCALES, localized as _localized, normalize_locale
from src.prompts.locales import normalize_locale as _locale

# Register-"kak" constants: raw consumers (tenant prompt, preview) rely on the
# exact pre-refactor text, so they are computed from the same builders.
BICARA_RULES = bicara_rules("kak")
SITUASI_RULES = situasi_rules("kak")
KONFIRMASI_RULES = konfirmasi_rules("kak")
MARKUP_RULES = _MARKUP_RULES["en"]

__all__ = [
    "LOCALES",
    "normalize_locale",
    "ADDRESS_REGISTERS",
    "PERSONALITY_BLOCKS",
    "PERSONA_TEMPLATE",
    "STAFF_PERSONA_S2S",
    "DEFAULT_VOICE_AGENT_NAME",
    "BICARA_RULES",
    "SITUASI_RULES",
    "KONFIRMASI_RULES",
    "MARKUP_RULES",
    "CONTOH_DIALOG",
    "CONTOH_DIALOG_S2S",
    "ANGKA_RULES",
    "ANGKA_RULES_S2S",
    "BAHASA_RULES",
    "BAHASA_RULES_S2S",
    "PANDUAN_SUARA_S2S",
    "ATURAN_TOOL_S2S",
    "TOOL_DESC_S2S",
    "TOOL_PARAM_DROP_S2S",
    "address_block",
    "address_en",
    "agent_name_for_voice",
    "angka_rules",
    "angka_rules_s2s",
    "aturan_tool_s2s",
    "bahasa_rules",
    "bicara_rules",
    "capture_followup_enabled",
    "closing_variant",
    "compact_tools_for_s2s",
    "contoh_dialog",
    "contoh_dialog_s2s",
    "konfirmasi_rules",
    "markup_rules",
    "panduan_suara_s2s",
    "persona_template",
    "personality_block",
    "pick_variant",
    "situasi_mini_s2s",
    "situasi_rules",
    "staff_persona_s2s",
    "strip_location_clause",
    "tool_desc_s2s",
    "voice_agent_name",
]

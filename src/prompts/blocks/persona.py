"""
Persona identity: who the agent is and which name is spoken.

Produces the persona template rows, the voice-aligned agent-name resolution and
the staff persona used by the S2S variant. ``name``/``business_name`` decide
whether the spoken name falls back to the configured voice name; ``locale``
selects the text.

"""

from __future__ import annotations

from typing import Callable

import os

from src.prompts.blocks.address import PERSONALITY_BLOCKS, personality_block
from src.prompts.locales import localized as _localized
from src.prompts.locales import normalize_locale, normalize_locale as _locale


# Fallback villa, Voice Now overrides via data/profiles/voice_now.yaml + knowledge.yaml identity (agent_name Novi)
_PERSONA_TEMPLATE: dict[str, str] = {
    "id": "Kamu adalah {agent_name}, resepsionis {business_name} di {location}.",
    "en": "You are {agent_name}, the receptionist at {business_name} in {location}.",
}
PERSONA_TEMPLATE = _PERSONA_TEMPLATE["en"]


def persona_template(locale: str = "en") -> str:
    """Persona template for ``locale`` (en default; id keeps the old text)."""
    return _localized(_PERSONA_TEMPLATE, locale)


def strip_location_clause(template: str, locale: str = "en") -> str:
    """NR-08: drop the location clause when the tenant has no address."""
    clause = " di {location}" if _locale(locale) == "id" else " in {location}"
    return template.replace(clause, "")

# Nama suara default omni (`OMNI_VOICE`). Nama yang diucapkan agen harus cocok
# dengan suara yang benar-benar terdengar — bukan nama bisnis hasil onboarding
# ("Kamu adalah This is Bali…", §5.3) dan bukan nama persona TTS legacy yang
# suaranya tak dipakai di mode S2S.
DEFAULT_VOICE_AGENT_NAME = "Rizky"


def voice_agent_name() -> str:
    """Nama agen selaras suara: env `OMNI_AGENT_NAME` (default nama suara)."""
    return (os.environ.get("OMNI_AGENT_NAME") or "").strip() or DEFAULT_VOICE_AGENT_NAME


def agent_name_for_voice(name: str | None, business_name: str | None = None) -> str:
    """HUM-06 (§6.4): nama yang diucapkan harus cocok suara.

    `name` kosong, placeholder lama ("Asisten"), ATAU sama dengan nama bisnis
    (patologi onboarding, §5.3 "Kamu adalah This is Bali, asisten restoran…")
    → `OMNI_AGENT_NAME` (default nama suara `Rizky`). Nama manusia yang memang
    diisi tenant dipertahankan apa adanya.
    """
    n = str(name or "").strip()
    b = str(business_name or "").strip()
    if not n or n == "Asisten" or (b and n.casefold() == b.casefold()):
        return voice_agent_name()
    return n


# §6.1 peran: staf yang mengangkat telepon — bukan "asisten digital"/"asisten
# restoran". Nama diisi `agent_name` hasil resolusi (voice name bila KB tak
# memberi nama manusia — sections.agent_name_s2s).
_STAFF_PERSONA_S2S: dict[str, str] = {
    "id": "Kamu adalah {agent_name}, staf yang mengangkat telepon di {business_name} di {location}.",
    "en": "You are {agent_name}, the staff member who answers the phone at {business_name} in {location}.",
}
STAFF_PERSONA_S2S = _STAFF_PERSONA_S2S["en"]


def staff_persona_s2s(locale: str = "en") -> str:
    """Staff-shape persona template for the S2S variant in ``locale``."""
    return _localized(_STAFF_PERSONA_S2S, locale)


def agent_name_s2s(name: str | None, business_name: str | None = None) -> str:
    """HUM-06 (§6.4): nama agen yang diucapkan harus cocok suara —
    `identity.agent_name` kosong ATAU sama dengan nama bisnis (patologi
    onboarding, §5.3: "Kamu adalah This is Bali, asisten restoran…") → env
    `OMNI_AGENT_NAME`, default nama suara `Rizky`."""
    return agent_name_for_voice(name, business_name)


def _render_persona(
    personality_override: str | None = None,
    mode: str = "legacy",
    agent_name: str | None = None,
    locale: str = "en",
) -> str:
    """B2B-07: identitas bisnis datang dari knowledge.yaml `identity`, bukan
    hardcode Python. DEFAULT_PERSONA hanya fallback untuk key yang tak ada.

    Explicit agent_name overrides the spoken identity itself; token substitution
    later also covers authored examples. None retains the existing KB identity.

    MKT-01: `personality_override` non-None mengganti personality dari
    identity KB untuk build ini (None = perilaku lama). String kosong = tanpa
    blok personality — dipakai build_system_prompt saat `tone` eksplisit agar
    blok tone tidak dobel dengan identity.personality.

    HUM-06 (§6.1/§6.4): mode="s2s" memakai bentuk STAF ("Kamu adalah {nama},
    staf yang mengangkat telepon di {bisnis}"), tanpa paragraf "Tentang bisnis"
    (fakta bisnis ada di INFO INTI) — dan nama hasil `agent_name_s2s` supaya
    yang diucapkan cocok dengan suara. Legacy byte-identik.
    """
    import os

    from src.prompts.blocks.kb_identity import DEFAULT_PERSONA, _kb_address
    from src.prompts.knowledge import identity

    ident = dict(identity())
    ident["business_name"] = ident.pop("name", None) or DEFAULT_PERSONA["business_name"]
    merged = {**DEFAULT_PERSONA, **ident}
    explicit_name = agent_name.strip() if isinstance(agent_name, str) else ""
    if explicit_name:
        merged["agent_name"] = explicit_name
    loc = normalize_locale(locale)
    if mode == "s2s":
        merged["agent_name"] = agent_name_s2s(explicit_name or ident.get("agent_name"), merged["business_name"])
        # §6.4 "buang aturan TTS/tanda seru": blok personality KB (Sapaan/nada +
        # aturan tanda baca untuk TTS legacy) dilewati — perilaku suara diatur
        # panduan suara §6.1 + register di dalamnya. `tone` eksplisit dari admin
        # (jalur demo) tetap ditambahkan build_system_prompt di luar sini.
        return staff_persona_s2s(loc).format(**merged)
    vertical = os.environ.get("TENANT_VERTICAL")
    base: str | None = None
    if vertical:
        # The vertical playbook ships one persona per locale: `persona_template`
        # is the tuned Indonesian text and `persona_template_en` its English
        # mirror. A profile without the English row falls back to the generic
        # English template below rather than leaking Indonesian into an English
        # prompt; an unknown locale normalises to English.
        try:
            import re as _re

            if not _re.fullmatch(r"[a-z_]{1,40}", vertical):
                raise ValueError("unknown vertical")
            from src.booking import load_profile

            profile = load_profile(vertical)
            layer = profile.get("prompt_layer") or {}
            tmpl = layer.get("persona_template_en") if loc == "en" else layer.get("persona_template")
            if isinstance(tmpl, str) and tmpl.strip():
                base = tmpl.format(**merged)
        except Exception:
            pass
    if base is None:
        base = persona_template(loc).format(**merged)
    personality = (
        personality_override
        if personality_override is not None
        else ident.get("personality")
    )
    if isinstance(personality, str) and personality in PERSONALITY_BLOCKS:
        base = base + "\n" + personality_block(personality, _kb_address(), locale=loc)
    about = str(ident.get("description") or "").strip()
    if about:
        head = "About the business: " if loc == "en" else "Tentang bisnis: "
        base = base + f"\n{head}{about}"
    return base


_PERSONA_FN: Callable[[], str] = _render_persona


# Heading used when the tenant adds free-text personality on top of the persona.
EXTRA_PERSONA_HEAD: dict[str, str] = {
    "en": "Personality: ",
    "id": "Kepribadian: ",
}

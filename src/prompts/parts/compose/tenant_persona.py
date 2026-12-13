"""Tenant PERSONA resolution: vertical profile, template, goal, exemplars.

Part of the :mod:`src.prompts.compose` split; the facade re-exports every name here.
"""
from __future__ import annotations

from src.prompts.blocks.address import PERSONALITY_BLOCKS, personality_block
from src.prompts.blocks.greeting import apply_agent_name
from src.prompts.blocks.persona import (
    EXTRA_PERSONA_HEAD,
    agent_name_s2s,
    persona_template,
    staff_persona_s2s,
    strip_location_clause,
)


# --------------------------------------------------------------------------- #
# Tenant prompt: agent_config-driven system prompt
# --------------------------------------------------------------------------- #

# Fallback location phrase when the tenant has no address.
_TENANT_LOCATION_FALLBACK: dict[str, str] = {
    "en": "our business",
    "id": "bisnis kami",
}


def _clean_exemplars(raw) -> dict[str, str] | None:
    """Keep only non-empty ``id``/``en`` exemplar strings; ``None`` if empty."""
    if not isinstance(raw, dict):
        return None
    cleaned = {
        key: value
        for key, value in raw.items()
        if key in ("id", "en") and isinstance(value, str) and value.strip()
    }
    return cleaned or None


def _load_vertical_profile(vertical: str, loc: str) -> tuple[str | None, dict, dict[str, str] | None]:
    """Read persona template, call goal and exemplars from a vertical profile.

    A missing/broken profile is recorded in provenance and degrades to the
    generic persona instead of failing the build. ``persona_template`` is the
    tuned Indonesian text and ``persona_template_en`` its English mirror; a
    profile without the requested row yields ``None`` so the caller keeps the
    locale's generic template.
    """
    from src import prompt_provenance as provenance

    try:
        from src.booking import load_profile

        profile = load_profile(vertical)
        if not profile:
            provenance.record("PROFIL", "fallback", "profil_tidak_ditemukan")
            profile = {}
        prompt_layer = profile.get("prompt_layer") or {}
        template = prompt_layer.get("persona_template_en" if loc == "en" else "persona_template")
        template = template if isinstance(template, str) and template.strip() else None
        goal = profile.get("call_goal") if isinstance(profile.get("call_goal"), dict) else {}
        return template, goal, _clean_exemplars(prompt_layer.get("exemplars"))
    except Exception:  # noqa: BLE001 - a broken profile must not kill the prompt
        provenance.record("PROFIL", "fallback", "profil_tidak_tersedia")
        return None, {}, None


def _resolve_tenant_persona(
    cfg: dict, vertical: str | None, loc: str,
) -> tuple[str, dict, dict[str, str] | None]:
    """Pick the persona template, call goal and exemplars for this tenant.

    The vertical profile supplies defaults; tenant-owned exemplars win over the
    profile's examples (same precedence as the KB provisioning renderer).
    """
    template = persona_template(loc)
    goal: dict = {}
    exemplars: dict[str, str] | None = None
    if vertical:
        profile_template, goal, exemplars = _load_vertical_profile(vertical, loc)
        if profile_template:
            template = profile_template
    own_exemplars = _clean_exemplars(cfg.get("exemplars"))
    if own_exemplars:
        exemplars = own_exemplars
    return template, goal, exemplars


def _build_tenant_persona(
    cfg: dict,
    template: str,
    agent_name: str,
    business_name: str,
    location: str,
    mode: str,
    loc: str,
) -> tuple[str, str]:
    """Render the PERSONA text; returns ``(text, spoken_agent_name)``.

    ``mode="s2s"`` swaps in the staff shape and the voice-aligned name and drops
    the personality block; an address-less tenant loses the location clause.
    """
    has_address = bool(str(cfg.get("address") or "").strip())
    if not has_address:
        template = strip_location_clause(template, loc)
    if mode == "s2s":
        agent_name = agent_name_s2s(agent_name, business_name)
        template = staff_persona_s2s(loc)
        if not has_address:
            template = strip_location_clause(template, loc)
    persona = template.format(
        agent_name=agent_name, business_name=business_name, location=location,
    )
    register = cfg.get("address_register") or "profesional"
    personality = cfg.get("personality")
    if mode != "s2s" and isinstance(personality, str) and personality in PERSONALITY_BLOCKS:
        persona += "\n" + personality_block(personality, register, locale=loc)
    extra_persona = cfg.get("persona")
    if isinstance(extra_persona, str) and extra_persona.strip():
        head = EXTRA_PERSONA_HEAD[loc]
        persona += f"\n{head}{apply_agent_name(extra_persona.strip(), agent_name)}"
    return persona, agent_name

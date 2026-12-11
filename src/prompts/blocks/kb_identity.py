"""Knowledge-base identity: business facts that fill prompt tokens.

Produces the default persona fallbacks, the address register resolved from the
knowledge file, and the agent/business/location values substituted into
``{agent_name}``/``{business_name}``/``{location}``. The knowledge file content
and ``mode`` (legacy/s2s) change the output; a missing or invalid KB degrades to
the documented defaults instead of raising.
"""

from __future__ import annotations

from src.prompts import knowledge
from src.prompts.blocks.address import ADDRESS_REGISTERS

DEFAULT_PERSONA = {
    "agent_name": "Rina",
    "business_name": "Villa Demo Seminyak",
    "location": "Seminyak, Bali",
}

def _kb_address() -> str:
    """NAR-01 + FX-05: register sapaan dari KB.

    Urutan: identity.address_register (field khusus) → legacy
    identity.address bila nilainya register valid → default "profesional".
    identity.address kini MURNI teks lokasi (ditulis onboarding/provision) —
    dulu dual-use sehingga register semua tenant jatuh ke fallback "kak".
    Default "profesional" = keputusan owner 29 Sep (Kak dianggap tidak
    seprofesional resepsionis).
    """
    try:
        ident = knowledge.load_yaml().get("identity", {}) or {}
    except Exception:
        return "profesional"
    reg = ident.get("address_register")
    if reg in ADDRESS_REGISTERS:
        return reg
    legacy = ident.get("address")
    if legacy in ADDRESS_REGISTERS:
        return legacy
    return "profesional"

def _kb_location() -> str:
    """Lokasi bisnis dari identitas KB — pengisi token `{location}`."""
    try:
        from src.prompts.knowledge import identity

        name = str((identity() or {}).get("location") or "").strip()
    except Exception:
        name = ""
    return name

def _kb_agent_name(mode: str = "legacy") -> str:
    """Nama agen dari identitas KB — fallback saat tidak ada persona.

    HUM-06 (§6.4): varian S2S memakai `agent_name_s2s` — nama bisnis (patologi
    onboarding) atau nama kosong tidak pernah diucapkan; suara yang terdengar
    di mode S2S adalah `OMNI_VOICE` (default Rizky).
    """
    try:
        from src.prompts.knowledge import identity

        ident = identity() or {}
        name = str(ident.get("agent_name") or "").strip()
    except Exception:
        ident, name = {}, ""
    if mode == "s2s":
        from src.prompts.blocks.persona import agent_name_s2s

        return agent_name_s2s(name, str(ident.get("name") or "").strip())
    return name or DEFAULT_PERSONA["agent_name"]


def _kb_business_name() -> str:
    """Nama bisnis dari identitas KB — pengisi token `{business_name}`."""
    try:
        from src.prompts.knowledge import identity

        name = str((identity() or {}).get("name") or "").strip()
    except Exception:
        name = ""
    return name or DEFAULT_PERSONA["business_name"]

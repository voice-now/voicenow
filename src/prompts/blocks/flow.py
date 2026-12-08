"""Published agent-flow sections.

Produces the ALUR AGEN sections from a tenant's published flow (with migration
from the legacy shape). ``tenant_has_flow`` is the single source of truth for
whether the legacy workflow sections must be suppressed. A renderer failure
degrades to no flow section and records the reason in provenance.
"""

from __future__ import annotations

from src.prompts.locales import normalize_locale as _loc

def tenant_has_flow(agent_config: dict | None) -> bool:
    """True bila tenant sudah punya Alur agen yang disimpan (bukan hasil konversi).

    D-19 §4: satu sumber. Untuk tenant beralur, section bentuk lama TIDAK dirender
    supaya agen tidak menerima dua instruksi yang saling bertentangan. Tenant tanpa
    alur tetap mendapat perilaku lama (byte-identik).
    """
    cfg = agent_config if isinstance(agent_config, dict) else {}
    flow = cfg.get("flow")
    return isinstance(flow, dict) and bool(flow.get("needs"))

def _vertical_label(vertical: str | None, locale: str = "en") -> str:
    """Label jenis bisnis untuk instruksi agen (katalog bersama)."""
    if not vertical:
        return "business" if _loc(locale) == "en" else "bisnis"
    try:
        from src.flow.schema import CATALOG

        for entry in CATALOG["verticals"]:
            if entry["id"] == vertical:
                return str(entry["label"]).lower()
    except Exception:
        return "business" if _loc(locale) == "en" else "bisnis"
    return str(vertical)


def _render_flow_sections(
    cfg: dict,
    workflow_config: dict | None,
    *,
    vertical: str | None,
    agent_name: str,
    tenant_name: str = "",
    locale: str = "en",
) -> list[str]:
    """Section Alur agen (D-19). [] bila tenant belum punya alur.

    Sumber: `agent_config.flow` (draf/terbit sudah dipisah pemanggil) lalu
    migrasi bentuk lama. Kegagalan renderer tidak boleh mematikan prompt:
    agen tetap bicara dengan konfigurasi lama, dan kegagalannya tercatat di
    provenance supaya terlihat saat diagnosis.
    """
    # TODO(en): the Alur agen sections are rendered by src/flow/render.py, which
    # still owns Indonesian section text. Wiring its locale through is a
    # separate change; the surrounding prompt stays English.
    try:
        from src.flow.render import flow_prompt_sections

        return flow_prompt_sections(
            cfg,
            workflow_config,
            tenant={
                # Nama bisnis dari sumber yang sama dengan pratinjau dan sapaan:
                # baris tenant (diteruskan pemanggil), lalu nama di agent_config.
                "name": tenant_name or cfg.get("business_name") or cfg.get("tenant_name") or "",
                "greeting": cfg.get("greeting"),
            },
            persona_name=agent_name,
            vertical_label=_vertical_label(vertical, locale),
        )
    except Exception:
        from src import prompt_provenance as _pp

        _pp.record("ALUR_AGEN", "fallback", "render_gagal")
        return []

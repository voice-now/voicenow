"""Renderer KB tenant murni (C3 VOICE-REFACTOR-20261107).

Dipindah apa adanya dari `src/control_plane/provision.py` supaya renderer KB
dapat dipakai dan diuji TANPA mengimpor modul provisioning/Docker/psql. Format
KB dan source selection tidak berubah (kontrak hum04/wa_time_context tetap).
`provision.py` menyimpan re-export untuk API kompatibilitas.
"""

from __future__ import annotations

import re
import sys

# P0-3: seed KB demo diputus total — tenant baru MULAI DARI KB KOSONG.
# Dulu vertical voice_now kwarg vertical="voice_now" mendapat offerings/policies/
# faq KB demo Voice Now (harga dsb.) sehingga tenant tanpa data menjawab fakta
# demo (insiden 2026-09-22). voice_now tetap valid sebagai vertical (kompatib.);
# biz "Voice Now" untuk voice_now boleh tetap (naming, bukan KB).
_VERTICAL_DEFAULTS: dict[str, dict] = {}

# Nama bisnis demo di exemplars profil vertikal (data/profiles/*.yaml).
_EXEMPLAR_DEMO_NAMES = ("Resto Demo Ubud", "Villa Demo Seminyak", "Toko Demo", "Demo Store", "Klinik Demo", "Demo Clinic")
# Batas nama offering dari kb_basic.services — selaras knowledge._INFO_INTI_NAME_MAX
# supaya "butir: harga" utuh sampai INFO INTI (teks lengkap tetap di policies.services).
_SERVICE_NAME_MAX = 120


def _validate_kb_text(text: str) -> None:
    import os as _os
    import tempfile
    import yaml as _yaml
    from src.prompts.knowledge import load_yaml

    fd, tmp = tempfile.mkstemp(suffix=".yaml")
    try:
        with _os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        load_yaml(tmp)
    except (ValueError, FileNotFoundError, _yaml.YAMLError) as e:
        raise ValueError(f"rendered knowledge.yaml invalid: {e}") from e
    finally:
        if _os.path.exists(tmp):
            _os.unlink(tmp)


def render_knowledge_yaml(
    *,
    tenant: str,
    vertical: str,
    agent_name: str,
    verbosity: str,
    language: str = "en",
    voice_id: str | None = None,
    personality: str | None = None,
    address: str | None = None,
    address_register: str | None = None,
    kb_basic: dict | None = None,
    greeting: str | None = None,
    description: str | None = None,
    exemplars: dict | None = None,
) -> str:
    """Render a valid knowledge.yaml string for the tenant.

    Reuses load_profile prompt_layer exemplars as exemplars source; falls back
    to vertical defaults if profile missing. Output passes src.prompts.knowledge._validate.

    OB-08: personality/address/kb_basic seeded into identity/policies/offerings.
    personality extra-key tolerated (no enum validation). Fakta bisnis HANYA dari
    tenant: kb_basic.business_hours → policies.business_hours, services →
    policies.services + offerings; tanpa kb_basic → offerings/faq kosong
    (_VERTICAL_DEFAULTS kosong sejak P0-3).
    GT-1: greeting → identity.greeting (sapaan audio per-tenant di container;
    key identity opsional, validasi KB menoleransi key ekstra).
    KB-02: `exemplars` (dari agent_config terbit — milik user) MENGGANTIKAN
    exemplar profil bila disediakan; substitusi nama demo tetap dijalankan.
    Shape salah → ValueError (render gagal = halt di tenant itu saat roll-out).

    English-first: `language` (agent default language in identity) now defaults
    to ``"en"``; pass ``"id"`` for an Indonesian agent. ``identity.language`` is
    the tenant-language source the KB data renderers read: ``knowledge.
    render_info_inti`` defaults to it, so a tenant configured as Indonesian keeps
    Indonesian KB labels without threading a locale through every call.
    Exemplar keys keep the existing ``id``/``en`` shape and no prompt string is
    removed here.
    """
    import yaml

    vd = _VERTICAL_DEFAULTS.get(vertical)
    biz = "Voice Now" if vertical == "voice_now" else (agent_name.strip() or tenant.replace("-", " ").title())
    loc = (address or "").strip() or (vd["loc"] if vd else "Indonesia")

    def _normalize_exemplars(ex: dict) -> dict[str, str]:
        if not isinstance(ex, dict):
            raise ValueError(f"exemplars must be a mapping, got {type(ex).__name__}")
        out = {k: v for k, v in ex.items() if k in ("id", "en") and isinstance(v, str) and v.strip()}
        if not out:
            raise ValueError("exemplars need at least one of id/en to contain text")
        for k, v in out.items():
            if len(v) > 8000:
                raise ValueError(f"exemplars.{k} exceeds 8000 characters")
        return out

    def _fill_placeholders(ex: dict[str, str]) -> dict[str, str]:
        """HUM-05: token contoh dialog ({business_name}/{agent_name}/{location})
        diisi di SATU titik render KB — sumbernya profil vertical ATAU exemplars
        milik user (KB-02). Token mentah tidak boleh lolos ke prompt tenant;
        jalur prompt (builder) tetap punya substitusi sendiri sebagai jaring.
        """
        _agent = str(agent_name or "").strip()
        out: dict[str, str] = {}
        for k, v in ex.items():
            if _agent:
                v = v.replace("{agent_name}", _agent)
            if biz:
                v = v.replace("{business_name}", biz)
            if loc:
                v = v.replace("{location}", loc)
            out[k] = v
        return out

    if exemplars is not None:
        exemplars = _normalize_exemplars(exemplars)
        for demo in _EXEMPLAR_DEMO_NAMES:
            exemplars = {k: v.replace(demo, biz) for k, v in exemplars.items()}
    else:
        exemplars = None
        try:
            from src.booking import load_profile

            profile = load_profile(vertical)
            pl = profile.get("prompt_layer") or {}
            ex = pl.get("exemplars") or {}
            if isinstance(ex, dict) and (ex.get("id") or ex.get("en")):
                exemplars = {k: v for k, v in ex.items() if k in ("id", "en") and isinstance(v, str)}
                for demo in _EXEMPLAR_DEMO_NAMES:
                    exemplars = {k: v.replace(demo, biz) for k, v in exemplars.items()}
        except Exception as e:
            print(f"[kb_render] load_profile failed: {e}", file=sys.stderr)
    if exemplars:
        exemplars = _fill_placeholders(exemplars)

    _policies: dict = dict(vd["policies"]) if vd else {}
    _offerings: list = list(vd["offerings"]) if vd else []
    if isinstance(kb_basic, dict) and kb_basic:
        _bh = kb_basic.get("business_hours")
        _sv = kb_basic.get("services")
        if isinstance(_bh, str) and _bh.strip():
            _policies["business_hours"] = _bh.strip()
        if isinstance(_sv, str) and _sv.strip():
            _sv_text = _sv.strip()
            _policies["services"] = _sv_text
            parts = [p.strip() for p in re.split(r"[;\n]|,(?!\d)", _sv_text) if p.strip()]
            if len(parts) > 1:
                custom = [{"id": f"svc-{i+1}", "name": p[:_SERVICE_NAME_MAX]} for i, p in enumerate(parts[:5])]
            else:
                custom = [{"id": "kb-services", "name": _sv_text[:_SERVICE_NAME_MAX], "desc": _sv_text}]
            _offerings = custom + _offerings

    data: dict = {
        "version": 1,
        "identity": {
            "name": biz,
            "location": loc,
            "agent_name": agent_name,
            "language": language,
            "verbosity": verbosity,
        },
        "offerings": _offerings,
        "policies": _policies,
        "faq": list(vd["faq"]) if vd else [],
    }
    if voice_id:
        data["identity"]["voice_id"] = voice_id
    if isinstance(personality, str) and personality.strip():
        data["identity"]["personality"] = personality.strip()
    if isinstance(address, str) and address.strip():
        data["identity"]["address"] = address.strip()
    if address_register:
        data["identity"]["address_register"] = str(address_register).strip()
    if isinstance(greeting, str) and greeting.strip():
        data["identity"]["greeting"] = greeting.strip()
    if isinstance(description, str) and description.strip():
        data["identity"]["description"] = description.strip()
    if exemplars:
        data["exemplars"] = exemplars

    text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    _validate_kb_text(text)
    return text

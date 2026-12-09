"""Per-workflow, per-vertical and per-tenant tool schema filters.

Part of :mod:`src.tools.schema`; see its package docstring.
"""
from __future__ import annotations

from src.tools.base import TENANT_TOOL_NAMES, _KNOWN_TOOLS
from src.tools.validation import required_for_tool

from .definitions import TOOLS_SCHEMA, _SLOT_ARGS, _VERTICAL_ARG
from .english import _base_tools_schema, localize_tools_schema

# --- Workflow declarative filter (INT-10, docs/17 §6) --------------------------

WORKFLOW_TOOL_MAP: dict[str, list[str]] = {
    "faq": ["search_business_info"],
    # HUM-04: check_availability dihapus dari peta — tenant hanya punya 3 tool
    # catat (TENANT_TOOL_NAMES) dan check_availability tidak diekspos lagi.
    "reservation": ["create_ticket"],
    "escalation": ["escalate"],
}


def tools_schema_for_names(names: list[str] | None, locale: str = "en") -> list[dict]:
    """Schema tool terfilter by nama eksplisit (MKT-01 demo tools.enabled).

    Returns a NEW list; global TOOLS_SCHEMA tak tersentuh. Nama tidak dikenal
    diabaikan; None → schema penuh (perilaku lama); list kosong → []
    (tanpa tool — stream LLM meng-omit param tools untuk list kosong,
    lihat src/services/llm.py). ``locale`` picks the English copy (default).
    """
    base = _base_tools_schema(locale)
    if not isinstance(names, list):
        return list(base)
    wanted = {n for n in names if isinstance(n, str) and n.strip()}
    return [t for t in base if t["function"]["name"] in wanted]


def tools_for_workflow(workflow_config: dict | None = None, locale: str = "en") -> list[dict]:
    """Per-tenant tool schema filtered by workflow intents.

    Returns a NEW list; the global TOOLS_SCHEMA is never mutated so
    concurrent tenants are unaffected. Absent/empty/all-true → set tenant
    (HUM-04: 3 tool catat, bukan schema penuh — tenant/demo tak boleh dikirimi
    check_availability/find_tickets/update_ticket/navigate_browser).
    """
    base = tools_schema_for_names(list(TENANT_TOOL_NAMES), locale)
    if not isinstance(workflow_config, dict):
        return base
    intents = workflow_config.get("intents")
    if not isinstance(intents, dict):
        return base
    hidden = {
        tool
        for intent, tools in WORKFLOW_TOOL_MAP.items()
        if intents.get(intent) is False
        for tool in tools
    }
    if not hidden:
        return base
    return [t for t in base if t["function"]["name"] not in hidden]


# --- BT-01/BT-02: schema per vertical ----------------------------------------

# HUM-04 (K3): dulu "tanyakan dulu bila belum disebut" — bertabrakan dengan
# aturan permintaan capture-only. Tool ini TIDAK diekspos ke tenant; deskripsi
# tetap dibersihkan untuk jalur eval/demo yang memilihnya eksplisit.
_CHECK_AVAILABILITY_DESC_HEAD = (
    "Cek ketersediaan untuk tanggal & slot yang diminta. Pakai untuk "
    "'ada kamar/meja/dokter kosong?'. JANGAN panggil untuk pertanyaan "
    "harga saja — itu search_business_info. Butuh: "
)
_CHECK_AVAILABILITY_DESC_TAIL = (
    " — isi apa adanya dari ucapan penelepon bila sudah disebut; "
    "jangan menginterogasi detail satu per satu. "
    "Output: opsi tersedia + harga."
)


def _check_availability_entry(required: list[str], profile: dict, required_slots: set[str]) -> dict:
    """``check_availability`` entry with the profile's required + optional slots."""
    optional = [
        s
        for s in (profile.get("slots") or {})
        if s not in required_slots and s in _SLOT_ARGS
    ]
    props = {k: _SLOT_ARGS[k] for k in required if k in _SLOT_ARGS}
    props.update({k: _SLOT_ARGS[k] for k in optional})
    props.update(_VERTICAL_ARG)
    return {
        "type": "function",
        "function": {
            "name": "check_availability",
            "description": _CHECK_AVAILABILITY_DESC_HEAD + ", ".join(required) + _CHECK_AVAILABILITY_DESC_TAIL,
            "parameters": {
                "type": "object",
                "properties": props,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


def tools_schema_for_vertical(vertical: str, locale: str = "en") -> list[dict]:
    """Schema tool terfilter + required per profil vertical (BT-01/BT-02).

    Tool di luar daftar `tools` profil dibuang (mis. retail/logistik tanpa
    check_availability); required dua tool slot dihitung dari slots required
    profil. Return list BARU; TOOLS_SCHEMA global tak tersentuh. ``locale``
    localizes the model-facing descriptions (en default; id keeps the schema).
    """
    from src.booking import load_profile

    prof = load_profile(vertical)
    allowed = set(prof.get("tools") or _KNOWN_TOOLS)
    req_slots_set = {s for s, spec in (prof.get("slots") or {}).items() if spec.get("required")}
    out: list[dict] = []
    for t in TOOLS_SCHEMA:
        name = t["function"]["name"]
        if name not in allowed:
            continue
        if name == "check_availability":
            out.append(_check_availability_entry(required_for_tool(name, vertical), prof, req_slots_set))
        else:
            out.append(t)
    return localize_tools_schema(out, locale) or []


def tools_schema_for_tenant(locale: str = "en") -> list[dict] | None:
    """Schema per vertical HANYA bila vertical di-pin server (contextvar/env).

    Tanpa pin → None (pemanggil pakai TOOLS_SCHEMA penuh — perilaku lama untuk
    demo/eval). Container tenant dan call tenant in-process otomatis dapat
    schema vertical-nya masing-masing.
    """
    from src.booking import pinned_vertical

    v = pinned_vertical()
    if not v:
        return None
    try:
        return tools_schema_for_vertical(v, locale)
    except (FileNotFoundError, ValueError):
        return None

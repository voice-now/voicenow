"""Tool-call validation: unknown-tool trap, required slots per vertical, clamps."""
from __future__ import annotations

from src.tools.base import _KNOWN_TOOLS, _VALID_VERTICALS, arg_int

_TOOL_REQUIRED: dict[str, list[str]] = {
    "check_availability": ["tanggal", "pax"],
    "find_tickets": [],
    "create_ticket": [],  # NR-16: catat apa adanya; kebutuhan kosong diisi transkrip (orchestrator)
    "update_ticket": ["id"],
    "escalate": ["reason"],
    "search_business_info": ["query"],
    # DEMO-V2: target (enum) atau url lama — diperiksa navigate_browser sendiri.
    "navigate_browser": ["reason"],
    "fill_calculator": ["orders_per_week", "order_value"],
    "preview_ticket": ["request"],
}

# --- BT-02: required per vertical ---------------------------------------------

_SLOT_TOOL_REQUIRED_UNIVERSAL = {
    "check_availability": ["tanggal", "pax"],
}


def required_for_tool(name: str, vertical: str) -> list[str]:
    """Slot wajib tool untuk satu vertical — diturunkan dari slots required
    profil (satu sumber kebenaran), bukan tabel statis.

    create_ticket: selalu nama+confirmed; tanggal hanya bila profil required;
    sisanya slot required profil (jam/keluhan/kebutuhan/resi/pax...).
    villa hasilnya == _TOOL_REQUIRED statis (byte-identik dengan pra-BT).
    """
    # NR-16: create_ticket = pencatat permintaan (kebutuhan saja) untuk semua vertical.
    if name != "check_availability":
        return list(_TOOL_REQUIRED.get(name, []))
    from src.booking import load_profile

    try:
        prof = load_profile(vertical)
    except (FileNotFoundError, ValueError):
        return list(_SLOT_TOOL_REQUIRED_UNIVERSAL.get(name, _TOOL_REQUIRED.get(name, [])))
    req_slots = [
        s for s, spec in (prof.get("slots") or {}).items() if spec.get("required")
    ]
    if "check_availability" not in (prof.get("tools") or []):
        return list(_TOOL_REQUIRED.get(name, []))
    return ["tanggal"] + [s for s in req_slots if s not in ("nama", "tanggal")]


def validate_tool_call(name: str, args: dict) -> dict:
    if not isinstance(name, str) or name not in _KNOWN_TOOLS:
        return {"ok": False, "error": f"unknown tool: {name}"}
    if not isinstance(args, dict):
        return {"ok": False, "error": "args must be object"}
    missing = _missing_required_slots(name, args)
    if missing:
        return {"ok": False, "error": f"slot wajib belum ada: {', '.join(missing)}. Tanyakan nilainya ke caller, jangan mengarang."}
    invalid_vertical = _invalid_vertical(args.get("vertical"))
    if invalid_vertical is not None:
        return invalid_vertical
    if name == "search_business_info":
        _clamp_search_args(args)
    return {"ok": True}


def _missing_required_slots(name: str, args: dict) -> list[str]:
    """Required slots that are absent, null or blank — per vertical (BT-02).

    A server-side vertical pin wins over the LLM's ``args.vertical``; without a
    pin the legacy path follows ``args.vertical`` (→ villa).
    """
    from src.booking import active_vertical

    required = required_for_tool(name, active_vertical(args))
    missing: list[str] = []
    for key in required:
        if key not in args:
            missing.append(key)
            continue
        val = args[key]
        if val is None:
            missing.append(key)
        elif isinstance(val, str) and not val.strip():
            missing.append(key)
    return missing


def _invalid_vertical(raw: object) -> dict | None:
    """Reject a vertical outside the known enum; absent/blank passes."""
    if raw is None or not str(raw).strip():
        return None
    if str(raw).strip() in _VALID_VERTICALS:
        return None
    return {"ok": False, "error": f"vertical harus salah satu dari {', '.join(sorted(_VALID_VERTICALS))}. Jangan isi nilai lain."}


def _clamp_search_args(args: dict) -> None:
    """Clamp search_business_info (mutate args in place, never error)."""
    args["top_k"] = max(1, min(10, arg_int(args.get("top_k"), 5)))
    args["max_chars"] = max(500, min(4000, arg_int(args.get("max_chars"), 2400)))

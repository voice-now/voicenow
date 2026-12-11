"""Declarative tool policy: effect classes, timeouts, known names, error envelope.

Split out of the former ``src/tools.py`` monolith. Nothing here calls a tool;
this module owns the shared vocabulary the other tool modules build on.
"""
from __future__ import annotations

import os
from typing import Any, Callable

ToolFn = Callable[[dict], Any]

# A4 VOICE-REFACTOR-20261107: klasifikasi efek samping tool — satu pemilik
# definisi untuk allowlist, retry, konteks server, barge guard, dan event.
# escalate MENULIS tiket (domain write), navigate_browser efek eksternal
# non-tiket; keduanya tidak digolongkan "baca" hanya karena namanya bukan
# create/update.
WRITE_TOOLS: set[str] = {"create_ticket", "update_ticket", "escalate"}
# DEMO-V2: fill_calculator mengubah UI pengunjung (slider kalkulator) — efek eksternal, bukan baca.
# LANDING-V3-T2: preview_ticket menampilkan ringkasan roleplay di layar pengunjung (tanpa DB).
EXTERNAL_TOOLS: set[str] = {"navigate_browser", "fill_calculator", "preview_ticket"}
READ_ONLY_TOOLS: set[str] = {"search_business_info", "check_availability", "find_tickets"}
# Alias kompatibilitas untuk caller lama; kini mencakup escalate (menulis tiket
# → barge guard menahannya seperti tulis lainnya). Shim dipindahkan di sprint C.
MUTATING_TOOLS = WRITE_TOOLS

# HUM-04 (keputusan owner 7 Okt + sprint §2): agen panggilan = penangkap
# permintaan di atas CRM. SET TOOL TENANT/DEMO final — dipakai jalur tenant
# (schema profil) dan fallback tanpa pin (legacy/eval/demo S2S). Tool lain
# (`check_availability`, `find_tickets`, `update_ticket`, `navigate_browser`)
# tetap ada di kode/`TOOLS_SCHEMA` untuk dashboard/REST/demo marketing
# (dipilih eksplisit lewat `allowed_tools`), TIDAK dikirim ke jalur tenant.
TENANT_TOOL_NAMES: tuple[str, ...] = ("create_ticket", "escalate", "search_business_info")


class ToolError(Exception):
    """Envelope for tool failures — never leak stack trace to LLM/user.

    Raise inside a tool fn with a friendly user_message; run_with_timeout
    converts it to {"ok": False, "error": user_message} and preserves
    retryable for read-timeout retries.
    """

    def __init__(self, user_message: str, retryable: bool = False) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.retryable = retryable


# --- Timeout config ----------------------------------------------------------

try:
    TOOL_TIMEOUT_DEFAULT_S: int = int(os.environ.get("TOOL_TIMEOUT_DEFAULT_S", "15"))
except (TypeError, ValueError):
    TOOL_TIMEOUT_DEFAULT_S = 15

TOOL_TIMEOUTS: dict[str, int] = {
    "search_business_info": 4,  # NR-03: embed ≤3 dtk + RPC ≤4 dtk dipotong di sini
    "check_availability": 10,
    "find_tickets": 10,
    "create_ticket": 30,
    "update_ticket": 30,
    "escalate": 5,
    "navigate_browser": 5,
    "fill_calculator": 3,
    "preview_ticket": 3,
}

# --- Known names -------------------------------------------------------------

# P2-2: sinkron dengan provision.VALID_VERTICALS (retail/properti/logistik).
_VALID_VERTICALS = {"villa", "restaurant", "sales_meeting", "clinic", "voice_now",
                    "retail", "properti", "logistik"}

_KNOWN_TOOLS = {
    "check_availability",
    "find_tickets",
    "create_ticket",
    "update_ticket",
    "escalate",
    "search_business_info",
    "navigate_browser",
    "fill_calculator",
    "preview_ticket",
}


# --- Small coercers shared by validation and knowledge -----------------------


def arg_int(raw: object, default: int) -> int:
    """Model-supplied number; ``default`` when absent, blank or not an integer."""
    try:
        return int(raw) if raw is not None and str(raw).strip() != "" else default
    except Exception:
        return default


def env_int(name: str, default: int) -> int:
    """Integer environment override; unreadable values keep ``default``."""
    try:
        return int(os.environ.get(name, str(default)) or str(default))
    except Exception:
        return default

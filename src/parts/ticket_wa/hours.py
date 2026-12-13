"""Ticket WhatsApp — tenant business-hours state (fail-closed).

Part of the :mod:`src.ticket_wa` split; the facade re-exports every name here.
"""
from __future__ import annotations

import os
import sys


def _load_business_hours() -> str:
    """Authority jam buka tenant (knowledge.yaml container terbit). Dipisah agar
    bisa di-monkeypatch test; REVIEW-01 R4."""
    from src.prompts import knowledge

    return str((knowledge.load_yaml().get("policies") or {}).get("business_hours") or "").strip()


def detect_hours_state(slots: dict) -> tuple[str, str | None]:
    """Keadaan jam buka utk slot yang diminta: 'inside' | 'outside' | 'unknown'.

    REVIEW-01 R4 (fail-closed): error load/parse, jam buka kosong, atau jam
    tiket kosong → 'unknown' — BUKAN dianggap di dalam jam. Hanya container
    (env TENANT_ID) yang punya authority knowledge.yaml tenant; di host dev
    tanpa TENANT_ID → 'unknown' (tidak pernah final).
    """
    if not os.environ.get("TENANT_ID"):
        return "unknown", None
    try:
        from src.prompts.hours import requested_slot_status

        hours = _load_business_hours()
        if not hours or not slots.get("jam"):
            return "unknown", hours or None
        now = None
        if os.environ.get("NFX_NOW_ISO"):
            from datetime import datetime as _dt

            now = _dt.fromisoformat(os.environ["NFX_NOW_ISO"])
        # REVIEW-02 R4a: mapping eksplisit tiga state kanonis — HANYA "open"
        # yang inside; "closed" = outside; "unknown" (jam/knowledge tak
        # terparse, padahal nonkosong) TETAP unknown — tidak pernah final.
        verdict = requested_slot_status(hours, slots.get("tanggal"), str(slots["jam"]), now=now)
        if verdict == "open":
            return "inside", hours
        if verdict == "closed":
            return "outside", hours
        return "unknown", hours
    except Exception as e:
        print(f"[ticket-wa] cek jam buka gagal (fail-closed: unknown): {e}", file=sys.stderr)
        return "unknown", None


def detect_outside_hours(slots: dict) -> tuple[bool, str | None]:
    """Kompatibilitas lama: wrapper detect_hours_state (True = outside)."""
    state, hours = detect_hours_state(slots)
    return state == "outside", hours

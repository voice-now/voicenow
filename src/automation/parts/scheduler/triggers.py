"""Trigger entry points: call ended/dropped, request events and the agent handoff.

Part of ``src/automation/scheduler.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from src.automation.scheduler import TriggerInput, handle


def call_ended(tenant_id: str, *, call_id: str, variables: dict[str, Any] | None = None,
               outcome: str = "all", **kw: Any) -> list[dict[str, Any]]:
    """Panggilan selesai. `outcome` = all|request|staff (filter pemicu)."""
    return handle(
        TriggerInput(
            trigger_type="call_ended",
            tenant_id=tenant_id,
            trigger_ref=str(call_id or ""),
            variables=dict(variables or {}),
            outcome=str(outcome or "all"),
            recipient=str((variables or {}).get('nomor') or ''),
            recipient_verified=bool((variables or {}).get('nomor')),
        ),
        **kw,
    )


def call_dropped(tenant_id: str, *, call_id: str, variables: dict[str, Any] | None = None,
                 **kw: Any) -> list[dict[str, Any]]:
    """Pelanggan menutup sebelum percakapan selesai."""
    return handle(
        TriggerInput(
            trigger_type="call_dropped",
            tenant_id=tenant_id,
            trigger_ref=str(call_id or ""),
            variables=dict(variables or {}),
            recipient=str((variables or {}).get('nomor') or ''),
            recipient_verified=bool((variables or {}).get('nomor')),
        ),
        **kw,
    )


def request_event(tenant_id: str, *, kind: str, request_id: str,
                   variables: dict[str, Any] | None = None,
                   recipient: str = "", recipient_verified: bool = True,
                   request_when: datetime | None = None,
                   **kw: Any) -> list[dict[str, Any]]:
    """`request_new` | `request_confirmed` | `request_done` untuk satu permintaan."""
    if kind not in ("request_new", "request_confirmed", "request_done"):
        raise ValueError(f"pemicu permintaan tidak dikenal: {kind}")
    return handle(
        TriggerInput(
            trigger_type=kind,
            tenant_id=tenant_id,
            trigger_ref=f"{request_id}:{kind}",
            variables=dict(variables or {}),
            request_id=str(request_id or ""),
            recipient=str(recipient or ""),
            recipient_verified=bool(recipient_verified),
            request_when=request_when,
        ),
        **kw,
    )


def agent_called(tenant_id: str, *, need_id: str, variables: dict[str, Any] | None = None,
                 recipient: str = "", recipient_verified: bool = True,
                 call_id: str = "", automation_id: str = "", **kw: Any) -> list[dict[str, Any]]:
    """Pemicu "Dipanggil agen": otomasi yang dipanggil Alur agen setelah tindak lanjut."""
    return handle(
        TriggerInput(
            trigger_type="agent",
            tenant_id=tenant_id,
            trigger_ref=f"{call_id}:{need_id}" if call_id else "",
            variables=dict(variables or {}),
            need_id=str(need_id or ""),
            automation_id=automation_id,
            recipient=str(recipient or ""),
            recipient_verified=bool(recipient_verified),
        ),
        **kw,
    )

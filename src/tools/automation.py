"""Automation trigger after a ticket-writing tool succeeds.

Fire-and-forget by design: the request is already recorded, so the scheduling
call runs on its own thread (zero latency on the voice path) and its failures
are visible only in the log.
"""
from __future__ import annotations

import os
import sys


def _automation_variables(result: dict, tenant_id: str) -> dict:
    """Variabel template otomasi dari hasil tool (bukan tebakan)."""
    slots = result.get("slots") if isinstance(result.get("slots"), dict) else {}
    out = {
        "bisnis": os.environ.get("TENANT_NAME", "") or "",
        "jam_buka": "",
        "nama": str(slots.get("nama") or ""),
        "nomor": str(slots.get("telepon") or slots.get("nomor") or ""),
        "kebutuhan": str(slots.get("kebutuhan") or ""),
        "tanggal": str(slots.get("tanggal") or ""),
        "jam": str(slots.get("jam") or ""),
        "jumlah": str(slots.get("pax") or ""),
        "status": str(result.get("status") or "Perlu keputusan"),
        "ringkasan": str(result.get("ai_summary") or slots.get("kebutuhan") or ""),
        "durasi": "",
        "hasil": str(result.get("status") or ""),
    }
    return {k: v for k, v in out.items() if v != ""}


def _fire_automation(kind: str, result: dict, args: dict) -> None:
    """Picu otomasi di latar belakang; TIDAK pernah menahan atau menggagalkan tool.

    Otomasi adalah efek samping dari permintaan yang sudah tercatat, jadi ia
    berjalan di thread sendiri: penambahan latensi pada jalur suara = nol, dan
    kegagalannya hanya terlihat di log.
    """
    try:
        if not _automation_enabled(result):
            return
        tenant = _automation_tenant(args)
        if not tenant:
            return
        ticket_id = result.get("id") or result.get("ticket_id") or ""
        if not ticket_id:
            return
        variables = _recipient_variables(_automation_variables(result, tenant), result, args, tenant, str(ticket_id))
        _spawn_request_event(kind, tenant, str(ticket_id), variables, _request_when(result))
    except Exception as exc:  # noqa: BLE001 — efek samping tidak boleh menjatuhkan tool
        print(f"[automation] jadwal gagal: {type(exc).__name__}", file=sys.stderr)


def _automation_enabled(result: object) -> bool:
    """Automation runs only for a successful tool result and an enabled scheduler."""
    if not result or not isinstance(result, dict) or not result.get("ok"):
        return False
    from src.automation import scheduler

    return bool(scheduler.enabled())


def _automation_tenant(args: dict) -> str:
    """Tenant from the tool args, then the call context; empty when unknown."""
    tenant = args.get("__tenant_id__") or args.get("_tenant_id") or ""
    if not tenant or tenant == "unknown":
        from src.call_context import tenant_id_var

        tenant = tenant_id_var.get()
    if not tenant or tenant == "unknown":
        return ""
    return str(tenant)


def _recipient_variables(variables: dict, result: dict, args: dict, tenant: str, ticket_id: str) -> dict:
    """Recipient number (only when verified) plus the ticket provenance."""
    from src import ticket_wa
    from src.storage import ticket_wa as ticket_store

    call_id = str(args.get('__call_id__') or args.get('_call_id') or result.get('call_id') or '')
    recipient = ticket_wa.resolve_recipient(call_id, tenant)
    variables.pop('nomor', None)
    if recipient and not recipient.startswith('name:'):
        variables['nomor'] = recipient
    if call_id:
        try:
            variables['ticket_source'] = ticket_store.ticket_source(tenant, call_id, int(ticket_id))
            variables['ticket_call_id'] = call_id
        except (ValueError, TypeError):
            pass  # Operational steps that require a canonical request fail closed.
    return variables


def _request_when(result: dict):
    """Ticket date slot as a datetime; unreadable dates mean "no date"."""
    try:
        from datetime import datetime as _dt

        raw = str((result.get("slots") or {}).get("tanggal") or "")
        return _dt.fromisoformat(raw) if raw else None
    except Exception:
        return None


def _spawn_request_event(kind: str, tenant: str, ticket_id: str, variables: dict, request_when: object) -> None:
    """Schedule the event on its own daemon thread; failures only reach the log."""
    import threading as _threading

    from src.automation import scheduler

    def _run() -> None:
        try:
            scheduler.request_event(
                tenant,
                kind=kind,
                request_id=ticket_id,
                variables=variables,
                recipient=variables.get('nomor', ''),
                recipient_verified=bool(variables.get('nomor')),
                request_when=request_when,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[automation] {kind} gagal: {type(exc).__name__}", file=sys.stderr)

    _threading.Thread(target=_run, daemon=True, name=f"automation-{kind}").start()

"""Ticket routes — list, create, detail, replay, delete and call follow-ups.

Imported by :mod:`src.unified_server_tickets_routes`; see the package docstring
of :mod:`src.routes.tickets` for the split layout.
"""
from __future__ import annotations

import os
import sys

from fastapi import HTTPException, Request

import src.unified_server_tickets_routes as _facade  # late-bound patch seam
from src import storage
from src.booking import load_profile
from src.ticket import create_ticket as _create, update_ticket as _update

from src.routes.tickets.common import (
    _emit_ops_event,
    _local_fallback_allowed,
    _proxied_response,
    _proxy_tenant_wa,
    _ticket_for_staff_or_404,
    _ticket_source,
    router,
)
from src.routes.tickets.schemas import (
    CreateTicketBody,
    ManualCallFollowupBody,
    UpdateTicketBody,
)


@router.get("")
def list_tickets(request: Request, vertical: str | None = None, status: str | None = None,
                 nama: str | None = None, limit: int = 50) -> list[dict]:
    tid = _facade.resolve_tenant(request)
    if tid is None:
        return []
    filters = {}
    if nama:
        filters["nama"] = nama
    fetch_limit = limit * 4 if status else limit
    rows = storage.find_tickets(vertical=vertical, filters=filters, limit=fetch_limit, tenant_id=tid)
    if status:
        rows = [r for r in rows if r["status"] == status]
    return rows[:limit]


@router.post("")
def create(request: Request, body: CreateTicketBody) -> dict:
    tid = _facade.resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    profile = load_profile(body.vertical)
    # Resolve the tenant before insertion and never trust a slot supplied by
    # the caller as the ticket's tenant. Stamping after insertion can move a
    # different tenant's deduplicated ticket into the current tenant.
    args = {**body.slots, "confirmed": True, "_call_id": body.call_id, "_tenant_id": tid}
    result = _create(args, profile)
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result)
    _emit_ops_event({
        "type": "ticket_created",
        "tenant_id": tid,
        "ticket_id": result.get("id"),
        "vertical": body.vertical,
        "call_id": body.call_id,
        "correlation_id": f"{body.call_id or 'api'}:{result.get('id')}",
        "slots": result.get("slots"),
    })
    return result


@router.get("/{ticket_id}")
def get_one(request: Request, ticket_id: int) -> dict:
    tid = _facade.resolve_tenant(request)
    t = storage.get_ticket_by_id(ticket_id)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    if tid is None or t.get("tenant_id") != tid:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    return t


def _update_local(request: Request, ticket_id: int, body: UpdateTicketBody) -> dict:
    tid = _facade.resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    t = storage.get_ticket_by_id(ticket_id)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    if t.get("tenant_id") != tid:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    profile = load_profile(t["vertical"])
    prior_status = t.get("status")
    if body.slots:
        args = {**body.slots, "id": ticket_id, "_tenant_id": tid}
        result = _update(args, profile)
        if not result["ok"]:
            raise HTTPException(status_code=400, detail=result)
        _emit_ops_event({
            "type": "ticket_updated",
            "tenant_id": tid,
            "ticket_id": ticket_id,
            "vertical": t["vertical"],
            "call_id": t.get("call_id"),
            "correlation_id": f"{t.get('call_id') or 'api'}:{ticket_id}",
            "slots": result.get("slots"),
        })
    if body.status or body.notes:
        updated = storage.update_ticket(
            ticket_id,
            status=body.status,
            notes=body.notes,
            tenant_id=tid,
        )
        if not updated:
            raise HTTPException(status_code=404, detail={"error": "not found"})
        evt_type = "ticket_escalated" if body.status == "escalated" else "ticket_updated"
        _emit_ops_event({
            "type": evt_type,
            "tenant_id": tid,
            "ticket_id": ticket_id,
            "vertical": t["vertical"],
            "call_id": t.get("call_id"),
            "correlation_id": f"{t.get('call_id') or 'api'}:{ticket_id}",
            "status": body.status,
            "prior_status": prior_status,
        })
    return storage.get_ticket_by_id(ticket_id)


@router.patch('/{ticket_id}')
async def update(request: Request, ticket_id: int, body: UpdateTicketBody) -> dict:
    tid, ticket = _ticket_for_staff_or_404(request, ticket_id)
    if ticket.get('call_id'):
        remote = await _proxy_tenant_wa(request, 'PATCH', '/api/tickets/actions/state', {
            'ticket_call_id': ticket['call_id'], 'ticket_source': _ticket_source(tid, ticket),
            'changes': body.model_dump(exclude_none=True)})
        if remote is not None and remote.status_code != 200:
            return _proxied_response(remote)
    updated = _update_local(request, ticket_id, body)
    if body.status in ('confirmed', 'completed'):
        from src.automation.host_effects import schedule_ticket_transition
        schedule_ticket_transition(tid, updated, body.status)
    return updated


@router.get("/{ticket_id}/replay")
def replay(request: Request, ticket_id: int) -> dict:
    """Reconstruct ticket + call metadata for ops replay.

    DATA-PRIV: transkrip tidak dipersist (privacy Pasal 9) — `transcript`
    selalu kosong; field dipertahankan agar kontrak UI tidak berubah."""
    tid = _facade.resolve_tenant(request)
    t = storage.get_ticket_by_id(ticket_id)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    if tid is None or t.get("tenant_id") != tid:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    call_meta: dict | None = None
    call_id = t.get("call_id")
    if call_id:
        try:
            with storage._conn() as c:
                row = c.execute(
                    "SELECT call_id, started_at, ended_at, caller, turns, e2e_median_ms FROM calls WHERE call_id = ? AND tenant_id = ?",
                    (call_id, tid),
                ).fetchone()
                if row:
                    call_meta = dict(row)
        except Exception as e:
            print(f"[server] suppressed exception: {e}", file=sys.stderr)
    return {"ticket": t, "call": call_meta, "transcript": []}


@router.delete("/{ticket_id}")
async def delete(request: Request, ticket_id: int) -> dict:
    from contextlib import nullcontext
    from src import retention
    from src.storage import delete_ticket as _storage_delete
    tid = _facade.resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    t = storage.get_ticket_by_id(ticket_id)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    if t.get("tenant_id") != tid:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    # Real tenant deletions must enter the external restore journal before
    # either copy changes. Anonymous local fixtures have no cloud identity.
    fixture = not retention.UUID_RE.fullmatch(tid) and _local_fallback_allowed()
    try:
        with (nullcontext(True) if fixture else retention.ticket_deletion_intent(tid, ticket_id)) as found:
            if not found:
                raise HTTPException(status_code=404, detail={'error': 'not found'})
            if t.get('call_id'):
                remote = await _proxy_tenant_wa(request, 'POST', '/api/tickets/actions/delete', {
                    'ticket_call_id': t['call_id'], 'ticket_source': _ticket_source(tid, t)})
                if remote is not None and remote.status_code != 200:
                    raise HTTPException(status_code=remote.status_code,
                                        detail={'code': 'tenant_ticket_delete_failed'})
            if fixture:
                _storage_delete(ticket_id)
    except (retention.RetentionError, OSError, ValueError):
        raise HTTPException(status_code=409, detail={'code': 'ticket_delete_requires_reconciliation'})
    if t.get("call_id"):
        _emit_ops_event({
            "type": "ticket_updated",
            "tenant_id": tid,
            "ticket_id": ticket_id,
            "vertical": t["vertical"],
            "call_id": t["call_id"],
            "correlation_id": f"{t['call_id']}:{ticket_id}",
            "deleted": True,
        })
    return {"ok": True, "id": ticket_id}


def _manual_followup_payload(row: dict) -> dict:
    return {key: row[key] for key in ('id', 'ticket_id', 'outcome', 'note', 'actor_id', 'created_at')}


@router.get("/{ticket_id}/manual-call-followups")
def list_manual_call_followups(request: Request, ticket_id: int) -> list[dict]:
    tenant = _facade.resolve_tenant(request)
    if not tenant:
        raise HTTPException(status_code=403, detail="no tenant")
    try:
        return [_manual_followup_payload(row) for row in storage.list_manual_call_followups(tenant, ticket_id)]
    except LookupError:
        raise HTTPException(status_code=404, detail="not found")


@router.post("/{ticket_id}/manual-call-followups")
def record_manual_call_followup(request: Request, ticket_id: int, body: ManualCallFollowupBody):
    from fastapi.responses import JSONResponse
    from src.tenant_scope import _sub_from_request

    tenant = _facade.resolve_tenant(request)
    if not tenant:
        raise HTTPException(status_code=403, detail="no tenant")
    actor = _sub_from_request(request)
    if os.environ.get('SUPABASE_URL') and not actor:
        raise HTTPException(status_code=401, detail="verified user required")
    try:
        row, created = storage.record_manual_call_followup(
            tenant, ticket_id, body.idempotency_key, body.outcome, body.note, actor)
    except LookupError:
        raise HTTPException(status_code=404, detail="not found")
    except ValueError as e:
        code = 409 if str(e) == 'idempotency conflict' else 422
        raise HTTPException(status_code=code, detail=str(e))
    return JSONResponse(_manual_followup_payload(row), status_code=201 if created else 200)

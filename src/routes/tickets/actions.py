"""Ticket routes — container-addressed /actions/* endpoints.

Part of the module above; see src/_source_parts.py.
"""
from __future__ import annotations

from fastapi import HTTPException, Request

from src import storage
from src.storage import ticket_wa as twa
from src.tenant_scope import resolve_tenant

from src.unified_server_tickets_routes import (  # shared namespace: bound before this part
    TicketSourceBody, TicketStateBody, WaIntentContainerBody, WaIntentContainerResolveBody,
    WaIntentContainerReviseBody, _WA_ACTIONS, _create_intent_local, _customer_last_message_at,
    _draft_payload, _intent_payload, _local_fallback_allowed, _reviewed_message, _sender_info,
    _update_local, _wa_staff_email, router,
)


@router.patch('/actions/state')
def container_ticket_state(request: Request, body: TicketStateBody):
    tid = resolve_tenant(request)
    ticket = twa.get_ticket_by_source(tid, body.ticket_call_id, body.ticket_source) if tid else None
    if not ticket:
        raise HTTPException(status_code=404, detail={'error': 'ticket missing or ambiguous'})
    return _update_local(request, ticket['id'], body.changes)


@router.post('/actions/delete')
def container_ticket_delete(request: Request, body: TicketSourceBody):
    from src import retention
    tid = resolve_tenant(request)
    if not tid:
        raise HTTPException(status_code=403, detail='no tenant')
    ticket = twa.get_ticket_by_source(tid, body.ticket_call_id, body.ticket_source)
    if not ticket:
        key = storage.ticket_request_hashes(tid, body.ticket_call_id, body.ticket_source)[1]
        with storage._conn() as c:
            if c.execute('SELECT 1 FROM ticket_request_tombstones WHERE tenant_id=? AND source_hash=?',
                         (tid, key)).fetchone():
                return {'ok': True, 'duplicate': True}
        raise HTTPException(status_code=404, detail={'error': 'ticket missing or ambiguous'})
    try:
        if not retention.UUID_RE.fullmatch(tid) and _local_fallback_allowed():
            storage.delete_ticket(ticket['id'])
        else:
            retention.delete_ticket_authorized(tid, ticket['id'])
    except (retention.RetentionError, OSError, ValueError):
        raise HTTPException(status_code=409, detail={'code': 'ticket_delete_requires_reconciliation'})
    return {'ok': True, 'duplicate': False}


@router.post("/actions/wa-intents")
def wa_intent_container_create(request: Request, body: WaIntentContainerBody) -> dict:
    """Container: buat intent di SQLite container utk tiket milik (tenant, call_id).

    REVIEW-01 R4: keputusan bisnis (final vs clarification) dihitung penuh
    server-side dari tiket + knowledge authority di _create_intent_local —
    flag klien tidak bisa memaksa final pada tiket incomplete/outside/
    unknown-hours. created_by = email dari JWT terverifikasi (body bebas
    diabaikan). follow_up tanpa isi → 422 di jalur direct-container juga."""
    tid = resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    t = twa.get_ticket_by_source(tid, body.ticket_call_id, body.ticket_source)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    created_by = _wa_staff_email(request)  # dari JWT terverifikasi, bukan body
    intent, clar, duplicate = _create_intent_local(
        tid, body.ticket_call_id, body.action, body.message, body.idempotency_key,
        created_by, body.set_ticket_status,
        client_clarification=body.clarification,
        ticket_source=body.ticket_source,
    )
    return {
        "intent": _intent_payload(intent, with_events=True),
        "clarification": clar or bool(intent["clarification"]),
        "duplicate": duplicate,
        "sender": _sender_info(),
    }


@router.patch("/actions/wa-intents/{intent_id}")
def wa_intent_container_revise(request: Request, intent_id: int, body: WaIntentContainerReviseBody) -> dict:
    """Container: revisi isi intent pending (addressing by call_id — id tiket
    host ≠ container). Tiket & intent diverifikasi milik (tenant, call_id)."""
    tid = resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    t = twa.get_ticket_by_source(tid, body.ticket_call_id, body.ticket_source)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    intent = twa.get_intent(intent_id, tid)
    if not intent or intent["ticket_call_id"] != body.ticket_call_id or intent['ticket_id'] != t['id']:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    message = _reviewed_message(body.message)
    revised = twa.revise_intent(intent_id, message, actor=_wa_staff_email(request))
    if not revised:
        raise HTTPException(status_code=409, detail={"code": "not_pending"})
    return {"intent": _intent_payload(revised)}


@router.post("/actions/wa-intents/{intent_id}/resolve")
def wa_intent_container_resolve(request: Request, intent_id: int, body: WaIntentContainerResolveBody) -> dict:
    """Container: rekonsiliasi staf utk unknown/failed (addressing by call_id)."""
    tid = resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    t = twa.get_ticket_by_source(tid, body.ticket_call_id, body.ticket_source)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    intent = twa.get_intent(intent_id, tid)
    if not intent or intent["ticket_call_id"] != body.ticket_call_id or intent['ticket_id'] != t['id']:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    resolved = twa.resolve_intent(intent_id, tid, body.outcome, body.note)
    if not resolved:
        raise HTTPException(status_code=409, detail={"code": "not_resolvable"})
    return {"ok": True, "intent": _intent_payload(resolved)}


@router.get("/actions/wa-draft")
def wa_draft_container(request: Request, call_id: str, action: str = "confirm",
                       ticket_source: str | None = None) -> dict:
    tid = resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    if action not in _WA_ACTIONS:
        raise HTTPException(status_code=422, detail={"code": "bad_action"})
    t = twa.get_ticket_by_source(tid, call_id, ticket_source)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "ticket missing or ambiguous"})
    full = storage.get_ticket_by_id(int(t["id"])) or t
    return {**_draft_payload(tid, full, action), "authority": "container"}


@router.get("/actions/wa-intents")
def wa_intent_container_list(request: Request, call_id: str, ticket_source: str | None = None) -> dict:
    tid = resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    t = twa.get_ticket_by_source(tid, call_id, ticket_source)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "ticket missing or ambiguous"})
    rows = twa.list_intents(tid, call_id, ticket_id=t['id'])
    return {
        "intents": [_intent_payload(r, with_events=True) for r in rows],
        "sender": _sender_info(),
        "customer_last_message_at": _customer_last_message_at(tid, rows),
    }

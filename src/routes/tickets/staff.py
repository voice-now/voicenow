"""Ticket routes — staff-facing /{ticket_id}/wa-* endpoints.

Imported by :mod:`src.unified_server_tickets_routes`; see the package docstring
of :mod:`src.routes.tickets` for the split layout.
"""
from __future__ import annotations

import sys

from fastapi import HTTPException, Request

from src import storage
from src.storage import ticket_wa as twa

from src.routes.tickets.common import (
    _WA_ACTIONS,
    _intent_payload,
    _proxied_json,
    _proxied_response,
    _proxy_tenant_wa,
    _reviewed_message,
    _sender_info,
    _ticket_for_staff_or_404,
    _ticket_source,
    _wa_staff_email,
    router,
)
from src.routes.tickets.intents import (
    _create_intent_local,
    _draft_payload,
)
from src.routes.tickets.schemas import (
    WaIntentBody,
    WaIntentResolveBody,
    WaIntentReviseBody,
)


@router.get("/{ticket_id}/wa-draft")
async def wa_draft(request: Request, ticket_id: int, action: str = "confirm", body: str = ""):
    """Draft server-side utk ditinjau staf (Trust & Control docs/16).

    Authority = container tenant (sama dgn sender): host tanpa TENANT_ID selalu
    menilai jam buka 'unknown' sehingga draft host meminta klarifikasi padahal
    container mengirim konfirmasi final (temuan 3 Nov); penerima pun dibaca dari
    calls container yang dipakai pengirim."""
    tid, t = _ticket_for_staff_or_404(request, ticket_id)
    if action not in _WA_ACTIONS:
        raise HTTPException(status_code=422, detail={"code": "bad_action"})
    if t.get("call_id"):
        from urllib.parse import quote

        proxied = await _proxy_tenant_wa(
            request, "GET",
            f"/api/tickets/actions/wa-draft?call_id={quote(t['call_id'], safe='')}&action={action}"
            f"&ticket_source={quote(_ticket_source(tid, t), safe='')}", None)
        # Image lama: rute belum ada (404 "Not Found") atau tertangkap sebagai
        # /{ticket_id}/wa-draft (422 validasi). Error milik endpoint baru
        # selalu ber-detail objek ({"code"|"error": …}) dan diteruskan apa adanya.
        old_image = proxied is not None and proxied.status_code in (404, 422) and \
            not isinstance(_proxied_json(proxied).get("detail"), dict)
        if proxied is not None and not old_image:
            return _proxied_response(proxied)
        if old_image:
            # Image tenant lebih lama (belum punya /actions/wa-draft): draf host
            # tetap disajikan tapi ditandai — keputusan final tetap dihitung
            # container saat intent dibuat. Rebuild image + recreate container.
            print("[ticket-wa] container 404 utk wa-draft — image tenant lebih lama; draf host",
                  file=sys.stderr)
    return {**_draft_payload(tid, t, action, body), "authority": "host"}


@router.post("/{ticket_id}/wa-intents")
async def wa_intents_create(request: Request, ticket_id: int, body: WaIntentBody) -> dict:
    """Kirim pesan WA tiket: intent durable+idempotent pada authority tenant
    (container), atau SQLite host pada dev fixture eksplisit. Token sama →
    intent sama; intent aktif lain → 409. Sukses ≠ diterima handset."""
    tid, t = _ticket_for_staff_or_404(request, ticket_id)
    call_id = t.get("call_id")
    if not call_id:
        raise HTTPException(status_code=422, detail={"code": "no_recipient"})
    _reviewed_message(body.message)
    created_by = _wa_staff_email(request)
    source = _ticket_source(tid, t)
    proxied = await _proxy_tenant_wa(request, "POST", "/api/tickets/actions/wa-intents", {
        "ticket_call_id": call_id,
        "ticket_source": source,
        "action": body.action,
        "message": body.message,
        "idempotency_key": body.idempotency_key,
        "created_by": created_by,
        "set_ticket_status": body.set_ticket_status,
        "clarification": body.clarification,
    })
    if proxied is not None:
        resp = _proxied_json(proxied)
        # R3: sinkron status tiket HOST HANYA setelah keputusan sah di container
        # (2xx) — respons 409/422 container tidak boleh menaikkan status host,
        # dan response loss/failure tidak membuat confirmed palsu.
        if (proxied.status_code == 200 and body.action == "confirm"
                and resp.get("duplicate") is False
                and resp.get("clarification") is False
                and body.set_ticket_status is not False):
            twa.resolve_ticket_status(tid, call_id, "confirmed", ticket_id=ticket_id)
        if proxied.status_code == 200 and body.action == 'confirm' and body.set_ticket_status is not False:
            current = storage.get_ticket_by_id(ticket_id)
            if current and current.get('status') == 'confirmed' and not resp.get('clarification'):
                from src.automation.host_effects import schedule_ticket_transition
                schedule_ticket_transition(tid, current, 'confirmed')
        return _proxied_response(proxied)
    intent, clarification, duplicate = _create_intent_local(
        tid, call_id, body.action, body.message, body.idempotency_key,
        created_by, body.set_ticket_status,
        client_clarification=body.clarification,
        ticket_source=source,
    )
    if body.action == 'confirm' and body.set_ticket_status is not False and not clarification:
        current = storage.get_ticket_by_id(ticket_id)
        if current and current.get('status') == 'confirmed':
            from src.automation.host_effects import schedule_ticket_transition
            schedule_ticket_transition(tid, current, 'confirmed')
    return {
        "intent": _intent_payload(intent, with_events=True),
        "clarification": clarification or bool(intent["clarification"]),
        "duplicate": duplicate,
        "sender": _sender_info(),
    }


@router.get("/{ticket_id}/wa-intents")
async def wa_intents_list(request: Request, ticket_id: int) -> dict:
    tid, t = _ticket_for_staff_or_404(request, ticket_id)
    call_id = t.get("call_id")
    if not call_id:
        return {"intents": [], "sender": _sender_info()}
    from urllib.parse import urlencode
    query = urlencode({'call_id': call_id, 'ticket_source': _ticket_source(tid, t)})
    proxied = await _proxy_tenant_wa(
        request, "GET", f"/api/tickets/actions/wa-intents?{query}", None
    )
    if proxied is not None:
        return _proxied_response(proxied)
    rows = twa.list_intents(tid, call_id, ticket_id=ticket_id)
    return {"intents": [_intent_payload(r, with_events=True) for r in rows], "sender": _sender_info()}


@router.patch("/{ticket_id}/wa-intents/{intent_id}")
async def wa_intent_revise(request: Request, ticket_id: int, intent_id: int, body: WaIntentReviseBody) -> dict:
    """Revisi isi intent saat masih pending (revision+1, audit 'revised').
    REVIEW-01 R3: authority = container (addressing by call_id); fallback
    SQLite host hanya dev fixture eksplisit."""
    tid, t = _ticket_for_staff_or_404(request, ticket_id)
    call_id = t.get("call_id")
    message = _reviewed_message(body.message)
    if call_id:
        proxied = await _proxy_tenant_wa(request, "PATCH",
                                         f"/api/tickets/actions/wa-intents/{intent_id}", {
                                             "ticket_call_id": call_id, "ticket_source": _ticket_source(tid, t),
                                             "message": message})
        if proxied is not None:
            return _proxied_response(proxied)
    intent = twa.get_intent(intent_id, tid)
    if not intent or intent["ticket_call_id"] != call_id or intent['ticket_id'] != ticket_id:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    revised = twa.revise_intent(intent_id, message, actor=_wa_staff_email(request))
    if not revised:
        raise HTTPException(status_code=409, detail={"code": "not_pending"})
    return {"intent": _intent_payload(revised)}


@router.post("/{ticket_id}/wa-intents/{intent_id}/resolve")
async def wa_intent_resolve(request: Request, ticket_id: int, intent_id: int, body: WaIntentResolveBody) -> dict:
    """Rekonsiliasi staf utk unknown/failed (TIDAK mengirim apa pun).
    REVIEW-01 R3: authority = container (addressing by call_id); fallback
    SQLite host hanya dev fixture eksplisit."""
    tid, t = _ticket_for_staff_or_404(request, ticket_id)
    call_id = t.get("call_id")
    if call_id:
        proxied = await _proxy_tenant_wa(request, "POST",
                                         f"/api/tickets/actions/wa-intents/{intent_id}/resolve", {
                                             "ticket_call_id": call_id,
                                             "ticket_source": _ticket_source(tid, t),
                                             "outcome": body.outcome, "note": body.note})
        if proxied is not None:
            return _proxied_response(proxied)
    intent = twa.get_intent(intent_id, tid)
    if not intent or intent["ticket_call_id"] != call_id or intent['ticket_id'] != ticket_id:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    resolved = twa.resolve_intent(intent_id, tid, body.outcome, body.note)
    if not resolved:
        raise HTTPException(status_code=409, detail={"code": "not_resolvable"})
    return {"ok": True, "intent": _intent_payload(resolved)}

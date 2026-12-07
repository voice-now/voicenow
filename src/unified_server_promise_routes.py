"""Staff-facing ticket promises on the dashboard and verified tenant-container receipts."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime
from typing import Literal
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from src import storage, ticket_promises as promises
from src.storage import ticket_wa
from src.tenant_staff_access import StaffAccess, require_staff_member, resolve_staff_access
from src import unified_server_tickets_routes as tickets

router = APIRouter(tags=['ticket promises'])
log = logging.getLogger(__name__)
Actor = Depends(resolve_staff_access)


class PromiseFields(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=0)


class PromiseSetup(PromiseFields):
    question: str = Field(min_length=1, max_length=1000)
    assignee_id: UUID
    due_at: datetime


class CheckedAnswer(PromiseFields):
    checked_source: str = Field(min_length=1, max_length=300)
    answer: str = Field(min_length=1, max_length=1000)


class Acknowledgment(PromiseFields):
    note: str = Field(min_length=1, max_length=400)


def _host():
    if os.environ.get('VN_TENANT_RUNTIME') == '1':
        raise HTTPException(404, 'dashboard_required')


def _result(value):
    if isinstance(value, Response):
        body = json.loads(value.body) if value.body else {}
        if value.status_code >= 400:
            raise HTTPException(value.status_code, body.get('detail', 'send_failed'))
        return body
    return value


@router.get('/api/ticket-promises')
def promise_queue(actor: StaffAccess = Actor, offset: int = Query(default=0, ge=0), view: str = Query('all',pattern='^(all|mine|unassigned|overdue|ready)$')):
    _host()
    return promises.queue(actor.tenant_id, actor.user_id, offset=offset, view=view)


@router.get('/api/tickets/{ticket_id}/promise')
async def promise_detail(request: Request, ticket_id: int, actor: StaffAccess = Actor):
    _host()
    row = promises.get(actor.tenant_id, ticket_id)
    if row and row['send_key'] and row['status'] in ('sending','queued','unknown'):
        # An open ticket can show newer evidence while the periodic bridge is catching up.
        try:
            history = _result(await tickets.wa_intents_list(request, ticket_id))
        except HTTPException:
            history = {}
        for intent in history.get('intents', []):
            if intent.get('idempotency_key') == row['send_key']:
                row = promises.observe_intent(actor.tenant_id, ticket_id, intent)
                break
    return {'promise': row}


@router.put('/api/tickets/{ticket_id}/promise')
def save_promise(ticket_id: int, body: PromiseSetup, actor: StaffAccess = Actor):
    _host()
    assignee = str(body.assignee_id)
    if assignee != actor.user_id and not require_staff_member(actor.tenant_id, assignee):
        raise HTTPException(422, 'assignee_not_in_team')
    return promises.save(actor.tenant_id, ticket_id, actor.user_id, actor.role, revision=body.revision,
                         assignee=assignee, due=body.due_at, question=body.question)


@router.post('/api/tickets/{ticket_id}/promise/answer')
def checked_answer(ticket_id: int, body: CheckedAnswer, actor: StaffAccess = Actor):
    _host()
    return promises.answer(actor.tenant_id, ticket_id, actor.user_id, actor.role, body.revision,
                           body.checked_source, body.answer)


@router.post('/api/tickets/{ticket_id}/promise/manual')
def answered_manually(ticket_id: int, body: PromiseFields, actor: StaffAccess = Actor):
    _host()
    return promises.manual(actor.tenant_id, ticket_id, actor.user_id, actor.role, body.revision)


@router.post('/api/tickets/{ticket_id}/promise/receipt')
def customer_acknowledged(ticket_id: int, body: Acknowledgment, actor: StaffAccess = Actor):
    _host()
    return promises.customer_ack(actor.tenant_id, ticket_id, actor.user_id, actor.role, body.revision, body.note)


@router.post('/api/tickets/{ticket_id}/promise/send')
async def send_answer(request: Request, ticket_id: int, body: PromiseFields, actor: StaffAccess = Actor):
    _host()
    tenant = actor.tenant_id
    row = promises.begin_send(tenant, ticket_id, actor.user_id, actor.role, body.revision)
    if row['status'] != 'sending':
        return row
    try:
        result = _result(await tickets.wa_intents_create(request, ticket_id, tickets.WaIntentBody(
            action='follow_up', message=row['answer'], idempotency_key=row['send_key'], set_ticket_status=False)))
    except HTTPException as exc:
        if exc.status_code in (404, 409, 422):
            code = exc.detail.get('code') if isinstance(exc.detail, dict) else None
            promises.rejected(tenant, ticket_id, row['send_key'], code or 'enqueue_rejected')
        raise
    intent = result.get('intent')
    if not isinstance(intent, dict) or intent.get('idempotency_key') != row['send_key']:
        raise HTTPException(503, 'enqueue_unconfirmed')
    return promises.observe_intent(tenant, ticket_id, intent)


def _thread_sources(tenant: str, conversation: str):
    from src.inbox_text import number_digits
    from src.inbox_wa import staff_verified_conversation
    with storage._conn() as c:
        found = staff_verified_conversation(c, tenant, conversation)
        if not found or found[0] != conversation:
            return []
        # Match only the pinned identity or a ticket linked to the inbound chat.
        c.create_function('vn_phone_digits', 1, number_digits)
        rows = c.execute("""SELECT t.id,t.call_id FROM tickets t
              LEFT JOIN calls a ON a.tenant_id=t.tenant_id AND a.call_id=t.call_id
              LEFT JOIN inbox_ticket_links l ON l.tenant_id=t.tenant_id AND l.ticket_id=t.id
              WHERE t.tenant_id=? AND t.call_id IS NOT NULL
              AND (l.conversation_id=? OR (a.caller IS NOT NULL AND vn_phone_digits(a.caller)=?)
                   OR (a.call_id LIKE 'wa-meta-%' AND a.caller=?))
              ORDER BY t.id DESC LIMIT 30""", (tenant, conversation, conversation, conversation)).fetchall()
    out = []
    for row in rows:
        # D-24: `ticket_wa.ticket_source` dihapus bersama jalur container. Sumber
        # diturunkan dari bentuk call_id: chat Meta memakai prefix `wa-meta-`,
        # selebihnya panggilan suara.
        call_id = str(row['call_id'] or '')
        source = 'chat' if call_id.startswith('wa-meta-') else 'voice'
        out.append({'call_id': call_id, 'source': source})
    return out


@router.get('/api/ticket-promises/thread-sources')
def thread_sources(conversation_id: str = Query(min_length=1, max_length=256), actor: StaffAccess = Actor):
    return {'items': _thread_sources(actor.tenant_id, conversation_id)}


@router.get('/api/ticket-promises/thread')
async def thread_tickets(request: Request, conversation_id: str = Query(min_length=1, max_length=256),
                         actor: StaffAccess = Actor):
    _host()
    query = urlencode({'conversation_id': conversation_id})
    remote = await tickets._proxy_tenant_wa(request, 'GET', '/api/ticket-promises/thread-sources?' + query, None)
    sources = (_result(tickets._proxied_response(remote)).get('items', []) if remote is not None
               else _thread_sources(actor.tenant_id, conversation_id))
    items = []
    for source in sources:
        ticket = ticket_wa.get_ticket_by_source(actor.tenant_id, source['call_id'], source['source'])
        if ticket:
            slots = json.loads(ticket.get('slots_json') or '{}')
            items.append({'ticket_id': ticket['id'], 'question': slots.get('kebutuhan') or '',
                          'created_at': ticket['created_at']})
    return {'items': items}


class IntentReport(BaseModel):
    key: str = Field(min_length=1, max_length=120)
    intent_id: int = Field(gt=0)
    answer_hash: str = Field(pattern='^[0-9a-f]{64}$')
    status: Literal['pending','unknown','failed','sent']
    provider_receipt: Literal['delivered','read'] | None = None
    official: bool = False


class SenderPoll(BaseModel):
    tenant_id: UUID
    after: str = Field(default='', max_length=120)
    reports: list[IntentReport] = Field(default_factory=list, max_length=100)


@router.post('/api/internal/tenant/promise-status')
def sender_poll(body: SenderPoll, authorization: str | None = Header(None)):
    from src.tenant_auth import _require_tenant_key
    _host()
    tenant = _require_tenant_key(str(body.tenant_id), authorization)
    for item in body.reports:
        with storage._conn() as c:
            row = c.execute('SELECT ticket_id FROM ticket_promises WHERE tenant_id=? AND send_key=?',
                            (tenant, item.key)).fetchone()
        if row:
            promises.observe_intent(tenant, row['ticket_id'], {'idempotency_key': item.key, 'id': item.intent_id,
                                    'answer_hash': item.answer_hash, 'status': item.status, 'provider_receipt':item.provider_receipt,
                                    'official':item.official})
    with storage._conn() as c:
        keys = c.execute("""SELECT send_key FROM ticket_promises WHERE tenant_id=? AND
              (status IN ('sending','queued','unknown') OR (status='sent' AND delivery_note='official_accepted'))
              AND send_key>? ORDER BY send_key LIMIT 100""",
                         (tenant, body.after)).fetchall()
    return {'keys': [row['send_key'] for row in keys]}


def _sync_sender(after):
    """D-24: sinkronisasi promise lewat container dihapus; host adalah satu-satunya runtime."""
    return ''


def _sync_sender_removed(after):  # pragma: no cover - D-24
    return ''

async def maintain_promises():
    """Loop pemeliharaan janji tiket (dipanggil lifespan API).

    D-24: tidak ada lagi sinkronisasi container (`_sync_sender`); host hanya
    menjalankan tick janji yang sudah jatuh tempo.
    """
    while True:
        try:
            await asyncio.to_thread(promises.tick_due)
        except Exception:
            log.exception('Ticket promise worker could not complete this pass')
        await asyncio.sleep(30)


def promise_metrics(actor: StaffAccess = Actor):
    _host()
    return promises.metrics(actor.tenant_id)


class ChatRequest(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=256)
    # Accepted from older consoles. The verified incoming row supplies the question.
    question: str | None = Field(default=None, max_length=1000)
    # Anchor came from the last incoming message displayed in this conversation.
    message_id: str = Field(min_length=1,max_length=512)


def _create_from_chat(tenant: str, body: ChatRequest) -> dict:
    """Buat tiket dari satu pesan chat yang sudah terbukti masuk (D-24 stateless).

    Verifikasi memakai inbox Supabase (bukan lagi DOM/QR): thread harus ada,
    dan ``message_id`` harus benar-benar pesan masuk pada thread itu. Handoff
    dicatat stateless, lalu tiket dibuat di penyimpanan lokal dengan catatan
    pertanyaan pelanggan — tanpa menyalin isi percakapan ke log.
    """
    from src import inbox_wa, storage
    from src.tenant_scope import resolve_tenant  # noqa: F401  (kontrak tenant tetap dipakai)

    conversation = body.conversation_id
    if not inbox_wa.thread(tenant, conversation):
        raise HTTPException(409, "recipient_unverified")
    items = inbox_wa.list_messages(tenant, conversation, limit=500).get("items") or []
    row = next(
        (m for m in items
         if str(m.get("provider_message_id") or "") == body.message_id
         and str(m.get("direction") or "") == "inbound"),
        None,
    )
    if row is None:
        raise HTTPException(409, "incoming_message_unverified")
    question = str(row.get("body") or "").strip()[:1000]
    if not question:
        raise HTTPException(422, "missing_question")

    inbox_wa.handoff(tenant, conversation, "staff_promise", actor_id=None)
    vertical = "villa"
    try:
        from src.unified_server_agent_routes import _fetch_tenant_row

        vertical = str((_fetch_tenant_row(tenant) or {}).get("vertical") or vertical)
    except Exception:  # noqa: BLE001 - vertical hanya metadata tampilan
        pass
    ticket_id = storage.insert_ticket(
        vertical, None, "{}", status="open", notes=question, tenant_id=tenant,
        escalation_reason="staff_promise",
    )
    if not ticket_id:
        raise HTTPException(503, "ticket_store_unavailable")
    return {"call_id": str(ticket_id), "source": "chat"}


@router.post('/api/ticket-promises/chat-source')
def create_chat_source(body: ChatRequest, actor: StaffAccess = Actor):
    return _create_from_chat(actor.tenant_id,body)


@router.post('/api/ticket-promises/from-chat')
async def from_chat(request: Request, body: ChatRequest, actor: StaffAccess = Actor):
    """D-24: host adalah satu-satunya runtime — tidak ada proxy ke container."""
    source = _create_from_chat(actor.tenant_id, body)
    return {'ticket_id': int(source['call_id']), 'sync_pending': False}

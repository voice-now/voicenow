# src/unified_server_tickets_routes.py
"""PR-1: /api/tickets/* FastAPI routes. Extracted to avoid bloating unified_server.

N02 (24 Okt 2026): tindakan staf Confirm/Follow-up → intent pesan WhatsApp
durable+idempotent → dikirim worker sender via sesi WA tenant. Kontrak:
runs/N02-TICKET-WHATSAPP/contracts.md. Host = jalur staf (proxy ke container
bila termap); container = pelaksana (addressing by call_id — id tiket host ≠
container). Status transport: pending → sent | failed | unknown; `sent` = klik
kirim WA Web selesai (bukan bukti diterima handset); `unknown` tidak pernah
di-resend otomatis.
"""
from __future__ import annotations
import json
import os
import sys

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from src import storage
from src.booking import load_profile
from src.prompts.locales import normalize_locale
from src.tenant_scope import resolve_tenant
from src.ticket import create_ticket as _create, update_ticket as _update
from src.storage import ticket_wa as twa

router = APIRouter(prefix="/api/tickets", tags=["tickets"])

_WA_ACTIONS = ("confirm", "follow_up")
_MAX_WA_MESSAGE_LEN = 1000


def _tenant_locale(tid: str) -> str:
    """Tenant language from ``tenants.agent_config.language`` (English fallback).

    The ticket draft is tenant-facing text, so it must follow the tenant record
    rather than the process default. An unreadable row or an unset language
    falls back to English; the reader never breaks the draft endpoint.
    """
    try:
        from src.control_plane import db

        out = db.psql(
            "SELECT coalesce(agent_config->>'language', '') FROM public.tenants "
            f"WHERE id = {db.sql_literal(tid)}::uuid",
            tuples_only=True,
        )
    except Exception:
        return "en"
    for line in (out or "").splitlines():
        value = line.strip()
        if value:
            return normalize_locale(value)
    return "en"


def _reviewed_message(message: str | None) -> str:
    """Reject oversized drafts rather than altering the text staff reviewed."""
    value = message or ""
    if not value.strip():
        raise HTTPException(status_code=422, detail={"code": "empty_message"})
    if len(value) > _MAX_WA_MESSAGE_LEN:
        raise HTTPException(status_code=422, detail={"code": "message_too_long"})
    return value


def _emit_ops_event(evt: dict) -> None:
    """Lazy push to unified_server SSE queue — no circular import at import time."""
    try:
        from src.unified_server import push_event

        push_event(evt)
    except Exception as e:
        print(f"[server] suppressed exception: {e}", file=sys.stderr)


class CreateTicketBody(BaseModel):
    vertical: str = "villa"
    call_id: str | None = None
    slots: dict[str, Any]
    confirmed: bool = False


class UpdateTicketBody(BaseModel):
    slots: dict[str, Any] | None = None
    status: str | None = None
    notes: str | None = None


class ManualCallFollowupBody(BaseModel):
    outcome: str
    note: str
    idempotency_key: str


class WaIntentBody(BaseModel):
    action: str
    message: str | None = None
    idempotency_key: str
    set_ticket_status: bool | None = None
    # Flag klarifikasi yang direview staf di UI (draft server menandainya).
    # Disimpan di intent supaya pengiriman ulang pesan klarifikasi TIDAK
    # menaikkan status tiket ke confirmed (bug ditemukan E2E 24 Okt).
    clarification: bool | None = None


class WaIntentReviseBody(BaseModel):
    message: str


class WaIntentResolveBody(BaseModel):
    outcome: str
    note: str | None = None


class WaIntentContainerBody(BaseModel):
    """Body proxy host→container (addressing by call_id; auth = bearer tenant)."""
    ticket_call_id: str
    ticket_source: str | None = None
    action: str
    message: str | None = None
    idempotency_key: str
    created_by: str | None = None  # DIABAIKAN di container — audit dari JWT (R4)
    set_ticket_status: bool | None = None
    clarification: bool | None = None


class WaIntentContainerReviseBody(BaseModel):
    """Body proxy host→container utk revisi intent pending."""
    ticket_call_id: str
    ticket_source: str | None = None
    message: str


class WaIntentContainerResolveBody(BaseModel):
    """Body proxy host→container utk rekonsiliasi staf."""
    ticket_call_id: str
    ticket_source: str | None = None
    outcome: str
    note: str | None = None


@router.get("")
def list_tickets(request: Request, vertical: str | None = None, status: str | None = None,
                 nama: str | None = None, limit: int = 50) -> list[dict]:
    tid = resolve_tenant(request)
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
    tid = resolve_tenant(request)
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
    tid = resolve_tenant(request)
    t = storage.get_ticket_by_id(ticket_id)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    if tid is None or t.get("tenant_id") != tid:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    return t


def _update_local(request: Request, ticket_id: int, body: UpdateTicketBody) -> dict:
    tid = resolve_tenant(request)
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
    tid = resolve_tenant(request)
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
    tid = resolve_tenant(request)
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
    tenant = resolve_tenant(request)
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

    tenant = resolve_tenant(request)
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


# ---------------------------------------------------------------------------
# N02 — tindakan staf → intent pesan WhatsApp (kontrak contracts.md §4–§7)
# ---------------------------------------------------------------------------


def _intent_payload(intent: dict, with_events: bool = False) -> dict:
    d = dict(intent)
    d.pop("attempt_token", None)
    if d.get("status") == "unknown" and d.get("attempt_at"):
        # Rekonsiliasi staf ditolak selama lease attempt masih segar (R2) —
        # beri tahu UI kapan peninjauan bisa disimpan, bukan 409 misterius.
        from datetime import datetime, timedelta

        try:
            started = datetime.fromisoformat(str(d["attempt_at"]))
            d["reconcile_after"] = (started + timedelta(seconds=twa.attempt_lease_seconds())).isoformat()
        except ValueError:
            pass
    if with_events:
        d["events"] = twa.list_intent_events(intent["id"], limit=20)
    return d


def _wa_staff_email(request: Request) -> str | None:
    """Store a verified JWT subject for dispatch. Historical owner rows may carry an email."""
    try:
        from src.auth import get_bearer_token, verify_jwt

        token = get_bearer_token(request)
        if not token:
            return None
        from uuid import UUID
        return "user:" + str(UUID(str(verify_jwt(token)["sub"])))
    except Exception:
        return None


def _ticket_source(tid: str, ticket: dict) -> str:
    try:
        return twa.ticket_source(tid, ticket['call_id'], int(ticket['id']))
    except ValueError:
        raise HTTPException(status_code=409, detail={'code': 'ticket_source_ambiguous'})


def _create_intent_local(
    tid: str,
    call_id: str,
    action: str,
    message: str | None,
    idempotency_key: str,
    created_by: str | None,
    set_ticket_status: bool | None,
    client_clarification: bool | None = None,
    ticket_source: str | None = None,
) -> tuple[dict, bool, bool]:
    """Inti pembuatan intent di DB LOKAL (container authority ATAU host dev
    fixture). REVIEW-01 R4: keputusan bisnis (final vs clarification) dihitung
    SERVER dari tiket + knowledge authority — flag klien hanya bisa MENAMBAH
    klarifikasi, tidak pernah menghapusnya; incomplete/outside/unknown-hours
    tidak menjadi final. REVIEW-01 R1: guard aktif + idempotency + revision
    dalam satu transaksi atomik (twa.enqueue_intent).

    Return (intent, clarification, duplicate). Raise HTTPException utk semua
    kegagalan."""
    if action not in _WA_ACTIONS:
        raise HTTPException(status_code=422, detail={"code": "bad_action"})
    if not idempotency_key or len(idempotency_key) > 120:
        raise HTTPException(status_code=422, detail={"code": "bad_idempotency_key"})
    local = twa.get_ticket_by_source(tid, call_id, ticket_source)
    if not local:
        raise HTTPException(status_code=404, detail={'error': 'ticket missing or ambiguous'})
    if idempotency_key.startswith('promise:'):
        # A committed answer may be replayed after connectivity or recipient
        # evidence was lost. Return exactly its original intent in that case.
        previous = twa.get_intent_by_idempotency_key(idempotency_key)
        if previous:
            if (previous['tenant_id'], previous['ticket_id'], previous['ticket_call_id'],
                    previous['action'], previous['message']) != (tid, local['id'], call_id, action, message):
                raise HTTPException(409, {'code': 'idempotency_key_conflict'})
            return previous, bool(previous['clarification']), True
        from src.ticket_wa import recipient_view
        proof = recipient_view(call_id, tid)
        if proof.get('send_blocker'):
            raise HTTPException(422, {'code':proof['send_blocker']})
        if proof.get('recipient_status') != 'verified' or not proof.get('recipient'):
            raise HTTPException(422, {'code': 'recipient_unverified'})
        recipient = proof['recipient']
    else:
        recipient = _recipient_of(call_id, tid)
    if not recipient:
        raise HTTPException(status_code=422, detail={"code": "no_recipient"})
    message = _reviewed_message(message)
    # Keputusan server-side dari tiket + authority (selalu dihitung — R4).
    local_tid = int(local['id'])
    slots = json.loads(local["slots_json"] or "{}")
    created_at = local.get("created_at")
    try:
        from src.ticket_wa import (date_passed, detect_hours_state, normalize_time, resolve_request_date,
                                   slots_for_hours_check)

        hours_state, _hours = detect_hours_state(slots_for_hours_check(slots, created_at))
        if action == "confirm":
            # Tanggal relatif di-resolve dari waktu permintaan dicatat; tanggal
            # yang tak dapat dipastikan / jam tak terbaca = belum lengkap.
            when = resolve_request_date(slots.get("tanggal"), created_at)
            complete = when["basis"] in ("explicit", "relative") and bool(normalize_time(slots.get("jam")))
            if date_passed(when) and not client_clarification:
                # LF-074 (reviews 4 Nov): the text staff reviewed (a resend, or a draft cached
                # across midnight) confirms a date that has passed. Flagging it would still
                # send "sudah kami konfirmasi" to the customer — refuse; the panel reloads
                # the draft, which asks for a new date.
                raise HTTPException(status_code=422, detail={"code": "date_passed"})
            server_forced = (not complete) or hours_state != "inside" or date_passed(when)
        else:
            server_forced = False
    except HTTPException:
        raise
    except Exception as e:
        print(f"[server] suppressed exception: {e}", file=sys.stderr)
        raise HTTPException(status_code=422, detail={"code": "draft_unavailable"})
    # Flag klien hanya MENAMBAH klarifikasi (R4: forged/omitted flag tidak
    # bisa memaksa final pada tiket incomplete/outside/unknown-hours).
    clarification = bool(server_forced) or bool(client_clarification)
    # Enqueue atomik (R1): active-guard + idempotency + revision satu transaksi.
    intent, duplicate, conflict, err = twa.enqueue_intent(
        tid, local_tid, call_id, action, message, recipient,
        idempotency_key, created_by, clarification=clarification,
    )
    if err == "idempotency_key_conflict":
        raise HTTPException(status_code=409, detail={"code": "idempotency_key_conflict"})
    if err == 'ticket_not_found':
        raise HTTPException(status_code=404, detail={'code': 'ticket_not_found'})
    if conflict is not None:
        raise HTTPException(status_code=409, detail={"intent": _intent_payload(conflict)})
    # REVIEW-02 R4b: duplicate (retry identik) TIDAK menjalankan transisi
    # bisnis baru — hanya baris baru (action sama, pengiriman baru) yang boleh
    # menaikkan status tiket.
    if (action == "confirm" and not duplicate and not intent["clarification"]
            and set_ticket_status is not False):
        twa.resolve_ticket_status(tid, call_id, "confirmed", ticket_id=local_tid)
    _emit_ops_event({
        "type": "ticket_wa_intent",
        "tenant_id": tid,
        "ticket_id": intent.get("ticket_id"),
        "intent_id": intent["id"],
        "call_id": call_id,
        "action": action,
        "status": intent["status"],
        "correlation_id": f"{call_id}:{intent['id']}",
    })
    return intent, clarification, duplicate


def _sender_info() -> dict:
    """Status transport tiket. D-24: baca kanal Meta stateless, bukan file sesi WA-Web."""
    try:
        from src.ticket_wa import ticket_sender_enabled
        from src import meta_runtime
        from src.tenant_status import wa_status_for_tenant

        tenant = os.environ.get("TENANT_ID", "")
        if tenant and meta_runtime.managed(tenant) and meta_runtime.writer(tenant) in ("official", "validation"):
            return {"enabled": ticket_sender_enabled(), "wa_status": "official"}
        status = wa_status_for_tenant(tenant) if tenant else "offline"
        return {"enabled": ticket_sender_enabled(), "wa_status": status}
    except Exception:
        return {"enabled": False, "wa_status": "unknown"}


def _local_fallback_allowed() -> bool:
    """REVIEW-01 R3: fallback SQLite host HANYA dev fixture eksplisit —
    SUPABASE_URL tidak ter-set (dev tanpa deployment) ATAU env
    N02_LOCAL_WA_FALLBACK=1 (fixture lokal; jangan set di deployment)."""
    if os.environ.get("N02_LOCAL_WA_FALLBACK", "") == "1":
        return True
    return not os.environ.get("SUPABASE_URL")


async def _proxy_tenant_wa(request: Request, method: str, path: str, payload: dict | None):
    """DEPRECATED — dulu meneruskan aksi tiket ke container tenant.

    D-24 (28 November 2026) menghapus container per-tenant, tunnel SSH, dan placement
    host, jadi tidak ada endpoint container untuk diproxy. Seluruh state tiket tinggal
    di host (SQLite/DB) dan ditangani langsung oleh handler di modul ini. Fungsi
    dipertahankan (return ``None`` = "tangani lokal") supaya ketujuh call-site lama
    tidak perlu berubah, dan tidak ada lagi import mati ``src.control_plane.hosts``.

    Pengiriman WhatsApp untuk tiket kini lewat seam kanal Meta
    (:func:`src.ticket_wa.send_via_channel`).
    """
    return None


# --- container-addressed (diproxy host; addressing by call_id) ---------------


class TicketSourceBody(BaseModel):
    ticket_call_id: str
    ticket_source: str


class TicketStateBody(TicketSourceBody):
    changes: UpdateTicketBody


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


def _draft_payload(tid: str, t: dict, action: str, body: str = "") -> dict:
    """Draft + penerima dari authority yang SAMA dengan sender (container):
    slot tiket container, knowledge jam buka terbit, calls.caller container."""
    from src.ticket_wa import (build_draft, detect_hours_state, recipient_view,
                               slots_for_hours_check)

    slots = json.loads(t.get("slots_json") or "{}")
    hours_state, hours = detect_hours_state(slots_for_hours_check(slots, t.get("created_at")))
    locale = _tenant_locale(tid)
    d = build_draft(action, slots, body=body, business_hours=hours,
                    outside=hours_state == "outside", hours_state=hours_state,
                    created_at=t.get("created_at"), locale=locale)
    if t.get("call_id"):
        d.update(recipient_view(t["call_id"], tid))
    else:
        d.update({"recipient": None, "recipient_status": "missing", "recipient_label": None})
    d["hours_state"] = hours_state
    # Teks klarifikasi selalu tersedia: staf boleh memilih bertanya dulu
    # walau data lengkap (status tiket tidak naik).
    d["clarify_message"] = d["message"] if d["clarification"] else build_draft(
        "confirm", slots, hours_state="unknown", created_at=t.get("created_at"),
        locale=locale)["message"]
    return d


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


def _customer_last_message_at(tid: str, intents: list[dict]) -> str | None:
    """Pesan masuk terakhir di thread Inbox yang nomornya = penerima intent
    (relasi dibuktikan nomor). None = tidak ada bukti balasan (bukan 'belum
    membalas' — thread lain tidak terbaca oleh adapter)."""
    import re as _re

    numbers = {_re.sub(r"\D", "", str(r.get("recipient") or "")) for r in intents} - {""}
    if not numbers:
        return None
    def norm_text(value: object) -> str:
        """D-24: helper dulu di src/inbox_uat.py (WA-Web) — teks dinormalkan sama."""
        return " ".join(str(value or "").split())

    ours = {norm_text(r.get("message")) for r in intents}
    marks = ",".join("?" * len(numbers))
    try:
        with storage._conn() as c:
            ours |= {norm_text(x[0]) for x in c.execute(
                f"SELECT content FROM inbox_outbox WHERE tenant_id = ? AND conversation_id IN ({marks})",
                (tid, *sorted(numbers))).fetchall()}
            rows = c.execute(
                f"SELECT created_at, content FROM inbox_incoming WHERE tenant_id = ? AND conversation_id IN ({marks})",
                (tid, *sorted(numbers))).fetchall()
    except Exception:
        return None
    # Gema pesan kita sendiri (teks identik) bukan balasan pelanggan.
    replies = [r[0] for r in rows if norm_text(r[1]) not in ours]
    return max(replies, default=None)


# --- staff-facing (host; proxy ke container bila termap) ---------------------


def _ticket_for_staff_or_404(request: Request, ticket_id: int) -> tuple[str, dict]:
    tid = resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    t = storage.get_ticket_by_id(ticket_id)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    if t.get("tenant_id") != tid:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    if t.get('call_id'):
        try:
            twa.ticket_source(tid, t['call_id'], ticket_id)
        except ValueError:
            raise HTTPException(status_code=409, detail={"code": "ambiguous_call_ticket"})
    return tid, t


def _recipient_of(call_id: str, tenant_id: str) -> str | None:
    try:
        from src.ticket_wa import resolve_recipient

        return resolve_recipient(call_id, tenant_id)
    except Exception:
        return None


def _proxied_json(r) -> dict:
    try:
        return r.json()
    except Exception:
        return {"ok": True}


def _proxied_response(r):
    """Teruskan respons container DENGAN status code aslinya (REVIEW-01 R3):
    409/422/404 container tidak boleh diratakan jadi 200 oleh FastAPI — staf
    harus melihat penolakan yang sama (idempotensi/validasi) tanpa disamarkan."""
    from fastapi import Response as _Response

    return _Response(
        content=r.content,
        status_code=r.status_code,
        media_type=r.headers.get("content-type", "application/json"),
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

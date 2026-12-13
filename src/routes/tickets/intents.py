"""Ticket routes — WhatsApp intent creation and draft payloads (N02).

Imported by :mod:`src.unified_server_tickets_routes`; see the package docstring
of :mod:`src.routes.tickets` for the split layout.
"""
from __future__ import annotations

import json
import sys

from fastapi import HTTPException

from src import storage
from src.storage import ticket_wa as twa

import src.unified_server_tickets_routes as _facade  # late-bound patch seam
from src.routes.tickets.common import (
    _WA_ACTIONS,
    _emit_ops_event,
    _intent_payload,
    _recipient_of,
    _reviewed_message,
)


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


def _draft_payload(tid: str, t: dict, action: str, body: str = "") -> dict:
    """Draft + penerima dari authority yang SAMA dengan sender (container):
    slot tiket container, knowledge jam buka terbit, calls.caller container."""
    from src.ticket_wa import (build_draft, detect_hours_state, recipient_view,
                               slots_for_hours_check)

    slots = json.loads(t.get("slots_json") or "{}")
    hours_state, hours = detect_hours_state(slots_for_hours_check(slots, t.get("created_at")))
    locale = _facade._tenant_locale(tid)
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

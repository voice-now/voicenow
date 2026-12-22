"""Inbound and outbound message rows (dulu di :mod:`src.inbox_wa`)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Mapping

import src.inbox_wa as _pkg  # late-bound: callers patch these names on the package

from src.inbox_text import is_stop
from src.inbox_wa_errors import InboundRecord, InboxError
from src.inbox_wa_schema import CHANNEL, MAX_BODY, OUTBOUND_STATUSES
from src.inbox_wa_store import (
    conversation_id_of,
    jsonb,
    literal,
    tenant_uuid,
    timestamp,
)
from src.provider_errors import sanitize_provider_error


# ---------------------------------------------------------------------------
# Tulis: pesan masuk/keluar
# ---------------------------------------------------------------------------


def record_inbound(
    tenant_id: str,
    *,
    event_id: str,
    sender: str,
    text: str | None,
    occurred_at: datetime | None = None,
    media: Iterable[Mapping[str, Any]] = (),
    channel: str = CHANNEL,
) -> InboundRecord:
    """Simpan pesan masuk + perbarui thread. Aman dipanggil berulang (idempoten)."""
    tid = tenant_uuid(tenant_id)
    conversation = conversation_id_of(sender)
    if not conversation:
        raise InboxError("invalid sender")
    key = str(event_id or "").strip()
    if not key:
        raise InboxError("event_id is required (idempotency)")
    body = (text or "").strip()[:MAX_BODY] or None
    opt_out = bool(body and is_stop(body))
    media_rows = [dict(row) for row in media]
    at = timestamp(occurred_at)
    sql = f"""WITH thread AS (
      INSERT INTO public.inbox_threads AS t
        (tenant_id,channel,conversation_id,mode,state,opted_out,waiting_since,
         last_inbound_at,last_message_at)
      VALUES ('{tid}',{literal(channel)},{literal(conversation)},
              CASE WHEN {str(opt_out).lower()} THEN 'human' ELSE 'ai' END,
              CASE WHEN {str(opt_out).lower()} THEN 'human' ELSE 'ai_handling' END,
              {str(opt_out).lower()}, coalesce({at},now()), coalesce({at},now()), coalesce({at},now()))
      ON CONFLICT (tenant_id,channel,conversation_id) DO UPDATE SET
        last_inbound_at = greatest(coalesce(t.last_inbound_at, excluded.last_inbound_at),
                                   excluded.last_inbound_at),
        last_message_at = greatest(coalesce(t.last_message_at, excluded.last_message_at),
                                   excluded.last_message_at),
        opted_out = t.opted_out OR excluded.opted_out,
        mode = CASE
                 WHEN excluded.opted_out THEN 'human'
                 WHEN t.state = 'closed' AND t.assignee_id IS NULL THEN 'ai'
                 ELSE t.mode END,
        state = CASE
                  WHEN excluded.opted_out THEN 'human'
                  WHEN t.state = 'closed' THEN
                    CASE WHEN t.assignee_id IS NULL THEN 'ai_handling' ELSE 'human' END
                  ELSE t.state END,
        closed_at = NULL,
        waiting_since = coalesce(excluded.waiting_since, now()),
        updated_at = now()
      RETURNING mode,generation,opted_out), stored AS (
      INSERT INTO public.inbox_messages
        (tenant_id,channel,conversation_id,direction,sender,body,media,
         provider_message_id,idempotency_key,status)
      VALUES ('{tid}',{literal(channel)},{literal(conversation)},'inbound','customer',
              {literal(body)},{jsonb(media_rows)},{literal(key)},{literal("in:" + key)},'received')
      ON CONFLICT (tenant_id,channel,idempotency_key) DO NOTHING
      RETURNING id)
      SELECT jsonb_build_object('mode',thread.mode,'generation',thread.generation,
        'opted_out',thread.opted_out,'stored',(SELECT count(*) FROM stored) > 0) FROM thread"""
    row = _pkg._json(sql, {})
    return InboundRecord(
        stored=bool(row.get("stored")),
        duplicate=not bool(row.get("stored")),
        motif="opt_out" if opt_out else ("stored" if row.get("stored") else "duplicate"),
        mode=str(row.get("mode") or "ai"),
        generation=int(row.get("generation") or 0),
        opted_out=bool(row.get("opted_out") or opt_out),
    )


def record_outbound(
    tenant_id: str,
    *,
    conversation: str,
    text: str,
    sender: str,
    idempotency_key: str,
    status: str,
    provider_message_id: str | None = None,
    provider_error: str | None = None,
    actor_id: str | None = None,
    booking_offer: str | None = None,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Catat pesan keluar (AI/staf/sistem). Idempoten per ``idempotency_key``."""
    tid = tenant_uuid(tenant_id)
    conversation = str(conversation or "").strip()
    if not conversation:
        raise InboxError("invalid conversation")
    if status not in OUTBOUND_STATUSES:
        raise InboxError("unknown outbound message status")
    provider_error = sanitize_provider_error(provider_error)
    offer_column = ",booking_offer" if booking_offer else ""
    offer_value = "," + literal(booking_offer) if booking_offer else ""
    row = _pkg._json(
        f"""WITH stored AS (
          INSERT INTO public.inbox_messages
            (tenant_id,channel,conversation_id,direction,sender,body,provider_message_id,
             idempotency_key,status,provider_error,actor_id{offer_column})
          VALUES ('{tid}',{literal(channel)},{literal(conversation)},'outbound',
                  {literal(sender)},{literal((text or '')[:MAX_BODY])},
                  {literal(provider_message_id)},{literal(idempotency_key)},
                  {literal(status)},{literal(provider_error)},{literal(actor_id)}{offer_value})
          ON CONFLICT (tenant_id,channel,idempotency_key) DO UPDATE
            SET status = excluded.status, provider_message_id =
              coalesce(excluded.provider_message_id, public.inbox_messages.provider_message_id),
              provider_error = coalesce(excluded.provider_error,
                                        public.inbox_messages.provider_error),
              updated_at = now()
          RETURNING id,created_at), touch AS (
          UPDATE public.inbox_threads SET last_message_at = now(), updated_at = now()
          WHERE tenant_id='{tid}' AND channel={literal(channel)}
            AND conversation_id={literal(conversation)} RETURNING conversation_id)
          SELECT jsonb_build_object('id',(SELECT id FROM stored),
            'created_at',(SELECT created_at FROM stored))""",
        {},
    )
    return {"id": str(row.get("id") or ""), "created_at": row.get("created_at")}


def mark_receipt(
    tenant_id: str,
    provider_message_id: str,
    status: str,
    provider_error: str | None = None,
) -> int:
    """Perbarui status pesan keluar dari webhook ``statuses[]`` (tenant-scoped).

    A failed receipt may carry a bounded, sanitized provider error summary;
    successful receipts leave any existing error untouched.
    """
    if status not in ("sent", "delivered", "read", "failed"):
        return 0
    tid = tenant_uuid(tenant_id)
    key = str(provider_message_id or "").strip()
    if not key:
        return 0
    mapped = "sent" if status == "sent" else status
    error_sql = ""
    if provider_error:
        clean = sanitize_provider_error(provider_error)
        if clean:
            error_sql = f",provider_error={literal(clean)}"
    raw = _pkg._query(
        f"""WITH changed AS (UPDATE public.inbox_messages SET status={literal(mapped)}{error_sql},updated_at=now()
        WHERE tenant_id='{tid}' AND direction='outbound'
          AND provider_message_id={literal(key)} RETURNING 1)
        SELECT count(*) FROM changed"""
    )
    try:
        return int((raw or "0").strip() or 0)
    except ValueError:
        return 0


def record_ai_reply(
    tenant_id: str,
    *,
    conversation: str,
    text: str,
    inbound_event_id: str,
    provider_message_id: str | None,
    status: str = "sent",
    provider_error: str | None = None,
    channel: str = CHANNEL,
    booking_offer: str | None = None,
) -> dict[str, Any]:
    """Catat balasan AI (idempotensi mengikuti id pesan masuk → 1 unit usage/balasan)."""
    return _pkg.record_outbound(
        tenant_id,
        conversation=conversation,
        text=text,
        sender="ai",
        idempotency_key="ai:" + str(inbound_event_id),
        status=status,
        provider_message_id=provider_message_id,
        provider_error=provider_error,
        channel=channel,
        booking_offer=booking_offer,
    )

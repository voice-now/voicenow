"""AI gate and staff reply dispatch (dulu di :mod:`src.inbox_wa`)."""

from __future__ import annotations

from typing import Any, Mapping

import src.inbox_wa as _pkg  # late-bound: callers patch these names on the package

from src.inbox_wa_errors import InboxError
from src.inbox_wa_schema import CHANNEL, MAX_BODY
from src.inbox_wa_store import _parse_ts, literal, tenant_uuid
from src.provider_errors import sanitize_provider_error


# ---------------------------------------------------------------------------
# Keputusan AI + kirim staf (adapter WhatsApp)
# ---------------------------------------------------------------------------


def ai_allowed(
    tenant_id: str, conversation: str, *, channel: str = CHANNEL,
    expected_generation: int | None = None,
) -> dict[str, Any]:
    """Periksa opt-out, mode, jendela 24 jam, dan generasi thread bila diberikan."""
    data = _pkg.thread(tenant_id, conversation, channel=channel)
    if not data:
        return {"allowed": False, "reason": "thread_unknown", "window_open": False}
    inbound = _parse_ts(data.get("last_inbound_at"))
    # A web chat thread has no provider session window: the visitor is on the
    # page right now. WhatsApp keeps its 24-hour service window.
    if channel == "webchat":
        window_open = True
    elif channel in ("messenger", "instagram"):
        from src.channels.meta_social import service_window_open

        window_open = service_window_open(inbound)
    else:
        from src.channels.whatsapp_meta import service_window_open

        window_open = service_window_open(inbound)
    if data.get("opted_out"):
        return {"allowed": False, "reason": "opted_out", "window_open": window_open}
    if data.get("ai_disabled"):
        return {"allowed": False, "reason": "ai_disabled", "window_open": window_open}
    if data.get("mode") != "ai":
        return {"allowed": False, "reason": "human_mode", "window_open": window_open}
    if not window_open:
        return {"allowed": False, "reason": "window_closed", "window_open": False}
    if expected_generation is not None and data.get("generation") != expected_generation:
        return {"allowed": False, "reason": "ownership_changed", "window_open": True}
    return {"allowed": True, "reason": "ok", "window_open": True}


def _existing_outbound(
    tenant_id: str, idempotency_key: str, *, channel: str = CHANNEL
) -> dict[str, Any] | None:
    """Baris pesan keluar dengan kunci yang sama (idempotensi balasan staf)."""
    tid = tenant_uuid(tenant_id)
    row = _pkg._json(
        f"""SELECT coalesce(to_jsonb(q)::text,'null') FROM (
        SELECT id,status,provider_message_id FROM public.inbox_messages
        WHERE tenant_id='{tid}' AND channel={literal(channel)}
          AND idempotency_key={literal(idempotency_key)}) q""",
        None,
    )
    return row if isinstance(row, dict) and row.get("id") else None


async def send_staff_reply(
    tenant_id: str,
    conversation: str,
    text: str,
    *,
    actor_id: str,
    idempotency_key: str | None = None,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Kirim balasan staf lewat adapter WhatsApp resmi dan catat hasilnya.

    Hasil bertipe (tidak melempar untuk kasus wajar): ``sent``,
    ``template_required`` (di luar jendela 24 jam), ``blocked`` (opt-out),
    ``failed``. Idempoten per ``idempotency_key`` — kirim ulang dengan kunci sama
    mengembalikan baris lama tanpa memanggil Graph dua kali.
    """
    tid = tenant_uuid(tenant_id)
    body = str(text or "").strip()
    if not body:
        raise InboxError("pesan kosong")
    if len(body) > MAX_BODY:
        raise InboxError("message too long")
    key = str(idempotency_key or "").strip()
    if not key:
        raise InboxError("idempotency_key is required for staff replies")
    prior = _pkg._existing_outbound(tid, "out:" + key, channel=channel)
    if prior:
        return {
            "ok": prior.get("status") in ("sent", "delivered", "read"),
            "status": prior.get("status"),
            "provider_message_id": prior.get("provider_message_id"),
            "duplicate": True,
            "message_id": str(prior.get("id")),
        }
    data = _pkg.thread(tid, conversation, channel=channel)
    if not data:
        raise InboxError("thread not found")
    if data.get("opted_out"):
        record = _pkg.record_outbound(
            tid,
            conversation=conversation,
            text=body,
            sender="staff",
            idempotency_key="out:" + key,
            status="blocked",
            provider_error="opted_out",
            actor_id=actor_id,
            channel=channel,
        )
        return {
            "ok": False,
            "status": "blocked",
            "reason": "opted_out",
            "message_id": record["id"],
            "duplicate": False,
        }

    inbound = _parse_ts(data.get("last_inbound_at"))
    binding: Mapping[str, Any] | None = None
    try:
        if channel == "webchat":
            from src import webchat

            binding = webchat.binding_for_tenant(tid)
            if binding is not None:
                binding = {**binding, "sender": "human"}
        elif channel in ("messenger", "instagram"):
            from src import meta_social_channel

            binding = meta_social_channel.binding_for_tenant(tid, channel)
        else:
            from src.meta_channel import binding_for_tenant

            binding = binding_for_tenant(tid)
    except Exception:  # noqa: BLE001 — binding tak terbaca = status bertipe, bukan 500
        binding = None
    if binding is None:
        record = _pkg.record_outbound(
            tid,
            conversation=conversation,
            text=body,
            sender="staff",
            idempotency_key="out:" + key,
            status="failed",
            provider_error="channel_unavailable",
            actor_id=actor_id,
            channel=channel,
        )
        return {
            "ok": False,
            "status": "failed",
            "reason": "channel_unavailable",
            "message_id": record["id"],
            "duplicate": False,
        }

    if channel == "webchat":
        from src.channels.webchat import send_text as webchat_send_text

        result = await webchat_send_text(
            binding, conversation, body, last_inbound_at=inbound, idempotency_key=key
        )
    elif channel == "messenger":
        from src.channels.messenger import send_text as messenger_send_text

        result = await messenger_send_text(
            binding, conversation, body, last_inbound_at=inbound, idempotency_key=key
        )
    elif channel == "instagram":
        from src.channels.instagram import send_text as instagram_send_text

        result = await instagram_send_text(
            binding, conversation, body, last_inbound_at=inbound, idempotency_key=key
        )
    else:
        from src.channels.whatsapp_meta import send_text

        result = await send_text(
            binding, conversation, body, last_inbound_at=inbound, idempotency_key=key
        )
    status = "sent" if result.ok else result.status
    record = _pkg.record_outbound(
        tid,
        conversation=conversation,
        text=body,
        sender="staff",
        idempotency_key="out:" + key,
        status=status,
        provider_message_id=result.provider_message_id,
        provider_error=(
            None
            if result.ok
            else sanitize_provider_error(result.error_code or result.detail)
        ),
        actor_id=actor_id,
        channel=channel,
    )
    return {
        "ok": result.ok,
        "status": status,
        "reason": sanitize_provider_error(result.detail) or "",
        "provider_message_id": result.provider_message_id,
        "retryable": result.retryable,
        "message_id": record["id"],
        "duplicate": False,
    }

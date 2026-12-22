"""One inbound event: store → gate → AI/call → record usage.

Imported by ``src.meta_runtime``; see the package docstring of
``src.meta_runtime_parts``.
"""
from __future__ import annotations

import asyncio

import src.meta_runtime as _facade  # late-bound patch seam
from src.channels import gate
from src.contracts.d24 import ChannelInboundEvent, MediaRef
from src import inbox_wa, meta_voice

from src.meta_runtime_parts.calls import _process_call
from src.meta_runtime_parts.contracts import EventOutcome, log
from src.meta_runtime_parts.dispatch import _dispatch_reply, _last_inbound
from src.meta_runtime_parts.identity import LEDGER_HANDOFF, conversation_for
from src.meta_runtime_parts.inbox import _handoff, _store_inbound

async def process_event(tenant_id: str, event: ChannelInboundEvent) -> EventOutcome:
    """Proses satu event kanal: simpan → gate → AI/panggilan → catat usage."""
    if tenant_id != event.tenant_id:
        return EventOutcome(event.event_id, event.kind, "denied", "tenant_mismatch")
    if event.kind == "status":
        matched = 0
        from src import booking_notifications
        if booking_notifications.configured(tenant_id):
            try:
                await asyncio.to_thread(booking_notifications.receipt, tenant_id, str(event.raw.get("provider_id") or event.event_id.split(":")[0]),
                                              str(event.raw.get("callback") or ""), event.text or "")
            except Exception as exc:
                log.warning("Booking receipt unavailable (%s)", type(exc).__name__)
        provider_id = str(event.raw.get("provider_id") or event.event_id.split(":")[0])
        state = str(event.raw.get("status") or event.text or "").strip().lower()
        provider_error = None
        if state == "failed":
            from src.provider_errors import provider_error_summary, sanitize_provider_error

            raw_error = event.raw.get("provider_error")
            if isinstance(raw_error, str) and raw_error.strip():
                provider_error = sanitize_provider_error(raw_error)
            else:
                provider_error = provider_error_summary(event.raw.get("errors"))
        try:
            if provider_error:
                matched = inbox_wa.mark_receipt(
                    tenant_id, provider_id, state, provider_error=provider_error
                )
            else:
                matched = inbox_wa.mark_receipt(tenant_id, provider_id, state)
        except Exception as exc:  # noqa: BLE001
            log.warning("receipt update failed (%s)", type(exc).__name__)
        return EventOutcome(event.event_id, event.kind, "receipt", "matched" if matched else "unmatched")

    if event.kind in ("call_started", "call_ended"):
        return await _process_call(tenant_id, event)

    if event.kind == "unknown":
        # account_update / reconnect: dicatat, bukan dijawab AI.
        return EventOutcome(event.event_id, event.kind, "noted", str(event.text or ""))

    # -- pesan ---------------------------------------------------------
    try:
        record = _store_inbound(event)
    except inbox_wa.InboxStoreUnavailable as exc:
        return EventOutcome(event.event_id, event.kind, "failed", "inbox_unavailable", detail=str(exc))
    if record.duplicate:
        return EventOutcome(event.event_id, event.kind, "stored", "already_recorded")
    if record.opted_out:
        return EventOutcome(event.event_id, event.kind, "stored", "opted_out")

    decision = gate.preflight(
        tenant_id, event.event_id, channel=event.channel, reserve_call=False
    )
    if not decision.allow:
        if decision.human_inbox_fallback:
            _handoff(tenant_id, event, decision.reason)
        return EventOutcome(
            event.event_id,
            event.kind,
            "human_inbox",
            decision.reason,
            detail=decision.detail,
        )

    conversation = conversation_for(event.sender, channel=event.channel)
    try:
        allowed = inbox_wa.ai_allowed(
            tenant_id,
            conversation,
            channel=event.channel,
            expected_generation=record.generation,
        )
    except Exception as exc:  # noqa: BLE001
        return EventOutcome(event.event_id, event.kind, "stored", "inbox_unreadable", detail=type(exc).__name__)
    if not allowed["allowed"]:
        return EventOutcome(event.event_id, event.kind, "stored", str(allowed["reason"]))
    if not event.has_text and not _can_process_audio(event):
        _handoff(tenant_id, event, "unsupported_media")
        return EventOutcome(event.event_id, event.kind, "human_inbox", "unsupported_media")
    try:
        if inbox_wa.has_ai_reply(tenant_id, event.event_id, channel=event.channel):
            return EventOutcome(event.event_id, event.kind, "stored", "already_replied")
    except Exception:
        _handoff(tenant_id, event, "inbox_unreadable")
        return EventOutcome(event.event_id, event.kind, "human_inbox", "inbox_unreadable")
    denial = await asyncio.to_thread(_facade._chat_access_denial, tenant_id, event.channel)
    if denial:
        _handoff(tenant_id, event, denial)
        return EventOutcome(event.event_id, event.kind, "human_inbox", denial)

    initial_binding = await asyncio.to_thread(_facade._binding, tenant_id, event.channel)
    binding_issue = _facade._binding_issue(initial_binding, event.recipient)
    if binding_issue:
        _handoff(tenant_id, event, binding_issue)
        return EventOutcome(event.event_id, event.kind, "human_inbox", binding_issue)

    from src.booking_inbox import booking_reply
    reply = await asyncio.to_thread(booking_reply, tenant_id, conversation, event)
    if reply is None:
        reply = await meta_voice.reply_to_message(tenant_id, event)
    if not reply.ok:
        _handoff(tenant_id, event, f"ai_{reply.reason}")
        return EventOutcome(
            event.event_id,
            event.kind,
            "human_inbox",
            reply.reason,
            detail=reply.detail,
            retryable=reply.retryable,
        )

    # A staff takeover or access change can land while the provider is completing the turn.
    try:
        dispatch = await asyncio.to_thread(
            inbox_wa.ai_allowed,
            tenant_id,
            conversation,
            channel=event.channel,
            expected_generation=record.generation,
        )
    except Exception:
        return EventOutcome(event.event_id, event.kind, "stored", "inbox_unreadable")
    if not dispatch["allowed"]:
        return EventOutcome(event.event_id, event.kind, "stored", str(dispatch["reason"]))
    denial = await asyncio.to_thread(_facade._chat_access_denial, tenant_id, event.channel)
    if denial:
        _handoff(tenant_id, event, denial)
        return EventOutcome(event.event_id, event.kind, "human_inbox", denial)

    binding = await asyncio.to_thread(_facade._binding, tenant_id, event.channel)
    binding_issue = _facade._binding_issue(binding, event.recipient)
    if binding_issue:
        _handoff(tenant_id, event, binding_issue)
        return EventOutcome(event.event_id, event.kind, "human_inbox", binding_issue)

    # Record 1 usage unit per AI reply; idempotency key = inbound message id.
    try:
        from src.control_plane import usage_limits as ledger

        ledger.record_chat_reply(
            tenant_id,
            event.event_id,
            metadata={"channel": event.channel, "conversation": conversation},
        )
    except Exception as exc:  # noqa: BLE001 — tanpa catat usage, AI tidak boleh mengirim
        log.warning("chat usage record failed (%s)", type(exc).__name__)
        _handoff(tenant_id, event, LEDGER_HANDOFF)
        return EventOutcome(event.event_id, event.kind, "human_inbox", LEDGER_HANDOFF)

    adapter = _facade.get_adapter(event.channel)
    inbound_at = _last_inbound(tenant_id, conversation, channel=event.channel)
    result = await _dispatch_reply(
        adapter,
        binding,
        conversation,
        reply,
        last_inbound_at=inbound_at,
        idempotency_key=event.event_id,
    )
    from src.provider_errors import sanitize_provider_error

    safe_detail = sanitize_provider_error(result.detail) or ""
    try:
        inbox_wa.record_ai_reply(
            tenant_id,
            conversation=conversation,
            text=reply.text or "",
            inbound_event_id=event.event_id,
            channel=event.channel,
            **({"booking_offer": reply.booking_offer} if getattr(reply, "booking_offer", None) and result.ok else {}),
            provider_message_id=result.provider_message_id,
            status="sent" if result.ok else result.status,
            provider_error=(
                None
                if result.ok
                else sanitize_provider_error(result.error_code or result.detail)
            ),
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("ai reply audit failed (%s)", type(exc).__name__)
    if not result.ok:
        _handoff(tenant_id, event, "provider_send_failed")
    elif getattr(reply, "handoff_reason", None):
        # The Flow/agent asked for a staff handoff: move ownership after the reply landed.
        _handoff(tenant_id, event, str(reply.handoff_reason))
    return EventOutcome(
        event.event_id,
        event.kind,
        "ai_replied" if result.ok else "human_inbox",
        result.status,
        units_charged=1 if result.ok else 0,
        provider_message_id=result.provider_message_id,
        detail=safe_detail,
    )


def _audio_ref(event: ChannelInboundEvent) -> MediaRef | None:
    """Media audio pertama (voice note) pada event, atau ``None``."""
    return next((media for media in event.media if media.kind == "audio"), None)


def _stt_available() -> bool:
    """STT lokal siap? Tanpa ``STT_BASE_URL`` jawabannya ``False`` (bukan raise)."""
    try:
        from src.providers.registry import get_registry

        return get_registry().available("stt")
    except Exception:  # noqa: BLE001 — status provider tidak boleh memutus webhook
        return False


def _can_process_audio(event: ChannelInboundEvent) -> bool:
    """A voice note can be processed when STT or a wired replier is available."""
    if _audio_ref(event) is None:
        return False
    if _facade._stt_available() or meta_voice.has_registered_replier():
        return True
    return _facade.orchestrator_handles_audio()

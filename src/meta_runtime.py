"""Pipeline runtime stateless D-24: webhook → adapter → usage gate → ElevenLabs.

Tidak ada container per-tenant, tidak ada `tenant_bridge`, tidak ada Docker/SSH,
tidak ada QR/Playwright, dan tidak ada jalur Qwen. Satu proses control plane
memproses event masuk secara sinkron di request webhook:

1. :mod:`src.meta_events` memverifikasi payload lewat adapter kanal.
2. Adapter menormalkan event (`ChannelInboundEvent`).
3. Pesan **selalu** disimpan ke Human Inbox (Supabase) sebelum AI diputuskan.
4. :func:`src.channels.gate.preflight` menentukan AI boleh jalan atau tidak
   (usage habis → ``ai_paused_usage_limit``; ledger mati → fail-closed).
5. Balasan/panggilan diserahkan ke :mod:`src.meta_voice` (seam ElevenLabs).
6. Balasan chat mencatat 1 unit usage dengan id pesan masuk sebagai kunci idempotensi.

Fungsi `managed`/`writer` dipertahankan sebagai kompatibilitas baca untuk modul
lain (tiket/promise): sistem sekarang 100% official.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping

from src.channels import gate
from src.channels.base import ChannelSendResult
from src.channels.registry import get_adapter
from src.contracts.d24 import PAUSED_USAGE_LIMIT, ChannelInboundEvent, MediaRef
from src.providers.base import AudioClip
from src import inbox_wa, meta_voice
from src.orchestrator.whatsapp import orchestrator_handles_audio

log = logging.getLogger(__name__)

_PEER = re.compile(r"[A-Za-z0-9._:+-]{1,128}")
# Alasan handoff yang ditampilkan di Human Inbox. Baris lama masih menyimpan
# ejaan komersial sebelumnya; migration 0004 menulis ulang dan pembacaan
# memakai ``normalize_handoff_reason`` selama satu rilis.
USAGE_HANDOFF = PAUSED_USAGE_LIMIT
LEDGER_HANDOFF = "ledger_unavailable"

_worker = None  # kompatibilitas modul lama; runtime stateless tidak punya worker


@dataclass(frozen=True, slots=True)
class EventOutcome:
    """Hasil pemrosesan satu event (dikembalikan ke webhook/route, bukan exception)."""

    event_id: str
    kind: str
    action: str
    reason: str = "ok"
    units_charged: int = 0
    provider_message_id: str | None = None
    detail: str = ""
    # True when the same message can simply be sent again (slow/unreachable
    # provider). The web chat route exposes it so the UI can offer a retry
    # instead of a dead conversation.
    retryable: bool = False

    def to_payload(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "kind": self.kind,
            "action": self.action,
            "reason": self.reason,
            "units_charged": self.units_charged,
            "provider_message_id": self.provider_message_id,
            "detail": self.detail,
            "retryable": self.retryable,
        }


# ---------------------------------------------------------------------------
# Identitas percakapan
# ---------------------------------------------------------------------------


def _peer(value: Any) -> str | None:
    if isinstance(value, str) and _PEER.fullmatch(value):
        return value
    return None


def conversation_for(peer: str, *, channel: str = "whatsapp") -> str:
    """Identitas percakapan Human Inbox: digit nomor, ``meta:<id>``, atau id web chat.

    Web chat conversation ids are already canonical (``site:session``): the
    widget generates an opaque, site-scoped session id and the inbox keys on it.
    """
    value = str(peer or "").strip()
    if channel == "webchat":
        return value
    digits = re.sub(r"\D", "", value)
    if 8 <= len(digits) <= 15:
        return digits
    return "meta:" + value


# ---------------------------------------------------------------------------
# Kompatibilitas baca (official-only)
# ---------------------------------------------------------------------------


def managed(tenant: str | None) -> bool:
    """True bila tenant punya binding resmi (sistem 100% official)."""
    if not tenant:
        return False
    try:
        from src.meta_channel import binding_for_tenant

        return binding_for_tenant(str(tenant)) is not None
    except Exception:  # noqa: BLE001 — status baca tidak boleh memutus request
        return False


def writer(tenant: str | None) -> str | None:
    """Transport aktif tenant. Tidak ada lagi ``qr``/``validation``/``paused``."""
    return "official" if managed(tenant) else None


def calling_unproven() -> bool:
    """Calling API Meta belum terbukti (dipakai UI/health untuk tidak mengklaim)."""
    return not meta_voice.calling_status()["proven"]


# ---------------------------------------------------------------------------
# Pemrosesan event
# ---------------------------------------------------------------------------


def _store_inbound(event: ChannelInboundEvent) -> inbox_wa.InboundRecord:
    conversation = conversation_for(event.sender, channel=event.channel)
    return inbox_wa.record_inbound(
        event.tenant_id,
        event_id=event.event_id,
        sender=conversation,
        text=event.text,
        occurred_at=event.occurred_at,
        channel=event.channel,
        media=[
            {
                "kind": media.kind,
                "mime_type": media.mime_type,
                "provider_id": media.provider_id,
                "caption": media.caption,
            }
            for media in event.media
        ],
    )


def _handoff(tenant_id: str, event: ChannelInboundEvent, reason: str) -> None:
    """Simpan pesan terlihat staf + alasan handoff (AI tidak menjawab)."""
    try:
        inbox_wa.handoff(
            tenant_id, conversation_for(event.sender, channel=event.channel), reason,
            channel=event.channel,
        )
    except Exception as exc:  # noqa: BLE001 — handoff gagal tidak boleh 500 di webhook
        log.warning("Human Inbox handoff failed (%s)", type(exc).__name__)


def _chat_access_denial(tenant_id: str, channel: str = "whatsapp") -> str | None:
    from src.control_plane import ai_inbox_consent, inbox_entitlement
    from src.postgrest import tenant_owner

    if not inbox_entitlement.inbox_entitled(tenant_id=tenant_id):
        return "not_entitled"
    # The stored consent notice is the WhatsApp-link consent. First-party web
    # chat has no WhatsApp account to link, so a web-chat-only install must not
    # be pushed into the human inbox because that consent row is absent.
    if channel != "whatsapp":
        return None
    try:
        owner = tenant_owner(tenant_id)
        if ai_inbox_consent.activation_allowed(tenant_id=tenant_id, owner_id=owner):
            return None
    except Exception:
        log.warning("Chat authorization could not be confirmed")
    return "consent_unverified"


async def process_event(tenant_id: str, event: ChannelInboundEvent) -> EventOutcome:
    """Proses satu event kanal: simpan → gate → AI/panggilan → catat usage."""
    if tenant_id != event.tenant_id:
        return EventOutcome(event.event_id, event.kind, "denied", "tenant_mismatch")
    if event.kind == "status":
        matched = 0
        from src import booking_notifications
        try:
            await asyncio.to_thread(booking_notifications.receipt, tenant_id, str(event.raw.get("provider_id") or event.event_id.split(":")[0]),
                                          str(event.raw.get("callback") or ""), event.text or "")
        except Exception as exc:
            log.warning("Booking receipt unavailable (%s)", type(exc).__name__)
        try:
            matched = inbox_wa.mark_receipt(
                tenant_id,
                str(event.raw.get("provider_id") or event.event_id.split(":")[0]),
                event.text or "",
            )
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
    denial = await asyncio.to_thread(_chat_access_denial, tenant_id, event.channel)
    if denial:
        _handoff(tenant_id, event, denial)
        return EventOutcome(event.event_id, event.kind, "human_inbox", denial)

    initial_binding = await asyncio.to_thread(_binding, tenant_id, event.channel)
    binding_issue = _binding_issue(initial_binding, event.recipient)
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

    # Staff takeover or revoked consent can land while the provider is completing the turn.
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
    denial = await asyncio.to_thread(_chat_access_denial, tenant_id, event.channel)
    if denial:
        _handoff(tenant_id, event, denial)
        return EventOutcome(event.event_id, event.kind, "human_inbox", denial)

    binding = await asyncio.to_thread(_binding, tenant_id, event.channel)
    binding_issue = _binding_issue(binding, event.recipient)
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

    adapter = get_adapter(event.channel)
    inbound_at = _last_inbound(tenant_id, conversation, channel=event.channel)
    result = await _dispatch_reply(
        adapter,
        binding,
        conversation,
        reply,
        last_inbound_at=inbound_at,
        idempotency_key=event.event_id,
    )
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
            provider_error=None if result.ok else (result.error_code or result.detail)[:200],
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
        detail=result.detail,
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
    if _stt_available() or meta_voice.has_registered_replier():
        return True
    return orchestrator_handles_audio()


async def _dispatch_reply(
    adapter: Any,
    binding: Mapping[str, Any],
    conversation: str,
    reply: meta_voice.AgentReply,
    *,
    last_inbound_at: datetime | None,
    idempotency_key: str,
) -> ChannelSendResult:
    """Kirim balasan: voice note bila ada audio, selain itu (atau gagal) teks.

    Fallback teks wajib: audio yang ditolak Meta (mis. media upload error) tidak
    boleh membuat pelanggan tidak menerima balasan apa pun.
    """
    audio = getattr(reply, "audio", None)
    send_audio = getattr(adapter, "send_audio", None)
    if isinstance(audio, AudioClip) and audio.data and callable(send_audio):
        try:
            voice: ChannelSendResult | None = await send_audio(
                binding,
                conversation,
                audio.data,
                mime_type=audio.mime,
                voice_note=True,
                last_inbound_at=last_inbound_at,
                idempotency_key=idempotency_key,
            )
        except Exception as exc:  # noqa: BLE001 — audio gagal tidak boleh memutus webhook
            log.warning("voice reply dispatch failed (%s)", type(exc).__name__)
            voice = None
        if voice is not None and voice.ok:
            return voice
        if voice is not None:
            log.warning(
                "voice reply rejected (%s); fallback ke teks",
                voice.error_code or voice.status,
            )
    return await adapter.send_text(
        binding,
        conversation,
        reply.text or "",
        last_inbound_at=last_inbound_at,
        idempotency_key=idempotency_key,
    )


def _binding(tenant_id: str, channel: str = "whatsapp") -> Mapping[str, Any] | None:
    if channel == "webchat":
        try:
            from src import webchat

            return webchat.binding_for_tenant(tenant_id)
        except Exception:  # noqa: BLE001
            return None
    try:
        from src.meta_channel import binding_for_tenant

        return binding_for_tenant(tenant_id)
    except Exception:  # noqa: BLE001
        return None


def _binding_issue(binding: Mapping[str, Any] | None, recipient: str) -> str | None:
    if not binding:
        return "channel_unavailable"
    bound_phone = binding.get("phone_number_id") or binding.get("external_id")
    if not recipient or recipient != bound_phone:
        return "channel_changed"
    return None


def _last_inbound(
    tenant_id: str, conversation: str, *, channel: str = "whatsapp"
) -> datetime | None:
    try:
        return inbox_wa.last_inbound_at(tenant_id, conversation, channel=channel)
    except Exception:  # noqa: BLE001
        return None


def _handoff_call(tenant_id: str, event: ChannelInboundEvent, call_id: str, reason: str) -> bool:
    """Catat panggilan terlewat tanpa membuat pesan atau membuka jendela kirim WA."""
    from src import storage

    slots = {"kebutuhan": "Panggilan WhatsApp terlewat"}
    if re.fullmatch(r"\+?[0-9]{8,15}", event.sender):
        slots["telepon"] = event.sender
    source = "meta-call:" + hashlib.sha256(call_id.encode()).hexdigest()
    try:
        storage.init_db()
        storage.insert_call_ticket_if_absent(
            tenant_id, source, "general", json.dumps(slots), escalation_reason=reason
        )
    except Exception as exc:
        log.warning("missed call ticket unavailable (%s)", type(exc).__name__)
        return False
    return True


async def _process_call(tenant_id: str, event: ChannelInboundEvent) -> EventOutcome:
    """Verifikasi nomor dan gate usage untuk event Calling yang belum punya media."""
    call_id = event.raw.get("call_id")
    if not isinstance(call_id, str) or not call_id:
        return EventOutcome(event.event_id, event.kind, "denied", "invalid_call")
    if event.kind == "call_ended":
        await asyncio.to_thread(gate.release_call, tenant_id, call_id)
        return EventOutcome(event.event_id, event.kind, "call_ended", "release_requested")

    binding = await asyncio.to_thread(_binding, tenant_id, event.channel)
    binding_issue = _binding_issue(binding, event.recipient)
    if binding_issue:
        return EventOutcome(event.event_id, event.kind, "denied", binding_issue)
    if binding.get("mode") != "standard":
        return EventOutcome(event.event_id, event.kind, "denied", "calling_requires_standard")

    # A session ID is insufficient to answer a call. Without media, take no voice lease.
    decision = await asyncio.to_thread(
        gate.preflight, tenant_id, call_id, channel=event.channel, reserve_call=False
    )
    reason = "calling_unproven" if decision.allow else decision.reason
    if not decision.allow and not decision.human_inbox_fallback:
        return EventOutcome(event.event_id, event.kind, "denied", reason, detail=decision.detail)
    if not await asyncio.to_thread(_handoff_call, tenant_id, event, call_id, reason):
        return EventOutcome(event.event_id, event.kind, "failed", "staff_ticket_unavailable")
    return EventOutcome(event.event_id, event.kind, "staff_ticket", reason, detail=decision.detail)


async def process_events(
    tenant_id: str, events: list[ChannelInboundEvent] | tuple[ChannelInboundEvent, ...]
) -> list[EventOutcome]:
    """Proses satu batch event untuk satu tenant, urut panggilan dulu lalu pesan."""
    ordered = sorted(events, key=lambda e: (0 if e.kind in ("call_started", "call_ended") else 1, e.occurred_at))
    outcomes: list[EventOutcome] = []
    for event in ordered:
        try:
            outcomes.append(await process_event(tenant_id, event))
        except Exception as exc:  # noqa: BLE001 — satu event gagal tidak memutus batch
            log.exception("channel event could not be processed")
            outcomes.append(
                EventOutcome(event.event_id, event.kind, "failed", "internal_error", detail=type(exc).__name__)
            )
    return outcomes


async def run() -> None:
    """Kompatibilitas boot: D-24 stateless tidak punya poller container.

    Webhook memproses event secara sinkron, jadi task ini sengaja menganggur.
    Coordinator boleh menghapus pemanggilannya dari lifespan.
    """
    import asyncio

    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:  # pragma: no cover - jalur shutdown
        raise


__all__ = [
    "EventOutcome",
    "LEDGER_HANDOFF",
    "USAGE_HANDOFF",
    "calling_unproven",
    "conversation_for",
    "managed",
    "process_event",
    "process_events",
    "run",
    "writer",
]

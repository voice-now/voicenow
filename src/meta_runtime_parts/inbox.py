"""Human Inbox writes: store the inbound message, record a handoff.

Imported by ``src.meta_runtime``; see the package docstring of
``src.meta_runtime_parts``.
"""
from __future__ import annotations

from src.contracts.d24 import ChannelInboundEvent
from src import inbox_wa

from src.meta_runtime_parts.contracts import log
from src.meta_runtime_parts.identity import conversation_for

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

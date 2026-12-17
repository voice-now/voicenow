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
    record = inbox_wa.record_inbound(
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
    # Sales Lite: a brand-new conversation usually opens with a pre-filled
    # intro that carries the goal, volume and Meta readiness. Tagging it here
    # (only when the classifier is confident and the thread has no tag yet)
    # means a human sees "Hot" before taking over. A store failure must never
    # lose the message that was just stored.
    if record.stored and event.text:
        try:
            from src import lead_triage

            lead_triage.auto_tag_inbound(
                event.tenant_id, conversation, text=event.text, channel=event.channel
            )
        except Exception as exc:  # noqa: BLE001 - triage is best-effort
            log.warning("lead triage skipped (%s)", type(exc).__name__)
    return record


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
    from src.control_plane import inbox_entitlement

    if not inbox_entitlement.inbox_entitled(tenant_id=tenant_id):
        return "not_entitled"
    # The open-source core has no WhatsApp/AI Inbox consent record; an
    # existing, non-deleted tenant may answer on every bound channel.
    return None

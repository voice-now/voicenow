"""Messenger (Meta Page) manual adapter — text replies inside the 24h window.

This channel is configured manually with the operator's own Meta App, Page ID
and Page access token. All protocol details (webhook HMAC, identity
normalization, deduplication, staff-echo suppression, 24-hour window and the
Send API shape) live in :mod:`src.channels.meta_social`, so the Instagram DM
adapter (#74) can reuse them without duplicating logic.

MVP scope: text inbound → Human Inbox / optional AI → staff text reply →
human handoff. Attachments, broadcasts and voice notes are not part of it.
"""

from __future__ import annotations

from typing import Any, Mapping

from src.channels.base import ChannelSendResult
from src.channels.meta_social import (
    MAX_TEXT_CHARS,
    MetaSocialAdapter,
    parse_webhook as _parse_webhook,
    verify_meta_signature,
)
from src.contracts.d24 import ChannelInboundEvent


class MessengerAdapter(MetaSocialAdapter):
    kind = "messenger"
    display_name = "Messenger"


ADAPTER = MessengerAdapter()


def adapter() -> MessengerAdapter:
    return ADAPTER


def verify_webhook(headers: Mapping[str, str], raw_body: bytes) -> bool:
    return verify_meta_signature(headers, raw_body)


def parse_webhook(payload: Mapping[str, Any], *, tenant_id: str):
    return _parse_webhook(payload, channel="messenger", tenant_id=tenant_id)


def parse_inbound(payload: Mapping[str, Any], *, tenant_id: str) -> list[ChannelInboundEvent]:
    return parse_webhook(payload, tenant_id=tenant_id).event_list()


async def send_text(
    binding: Mapping[str, Any],
    to: str,
    text: str,
    *,
    last_inbound_at=None,
    idempotency_key: str | None = None,
) -> ChannelSendResult:
    return await ADAPTER.send_text(
        binding,
        to,
        text,
        last_inbound_at=last_inbound_at,
        idempotency_key=idempotency_key,
    )


__all__ = [
    "ADAPTER",
    "MAX_TEXT_CHARS",
    "MessengerAdapter",
    "adapter",
    "parse_inbound",
    "parse_webhook",
    "send_text",
    "verify_webhook",
]

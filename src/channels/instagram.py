"""Instagram DM (Page-linked Professional account) manual adapter.

Instagram DM shares every protocol detail with Messenger: webhook HMAC,
asset-scoped identity ``(channel='instagram', asset_id=ig_id, peer_id=igsid)``,
message deduplication, staff-echo suppression, 24-hour window and Send API
shape all live in :mod:`src.channels.meta_social`.

MVP scope: Instagram Professional accounts linked to a Facebook Page, text
inbound -> Human Inbox / optional AI -> staff text reply -> human handoff.
Instagram Login (without a Facebook Page) is explicitly out of scope.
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


class InstagramAdapter(MetaSocialAdapter):
    kind = "instagram"
    display_name = "Instagram DM"


ADAPTER = InstagramAdapter()


def adapter() -> InstagramAdapter:
    return ADAPTER


def verify_webhook(headers: Mapping[str, str], raw_body: bytes) -> bool:
    return verify_meta_signature(headers, raw_body)


def parse_webhook(payload: Mapping[str, Any], *, tenant_id: str):
    return _parse_webhook(payload, channel="instagram", tenant_id=tenant_id)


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
    "InstagramAdapter",
    "adapter",
    "parse_inbound",
    "parse_webhook",
    "send_text",
    "verify_webhook",
]

"""WhatsApp Cloud API — the concrete adapter instance and router helpers.

Imported by ``src.channels.whatsapp_meta``; see the package docstring of
``src.channels.parts.whatsapp_meta``.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

import src.channels.whatsapp_meta as _facade  # late-bound patch seam
from src.channels.base import ChannelAdapter, ChannelSendResult, InboundParse
from src.contracts.d24 import ChannelInboundEvent

from src.channels.parts.whatsapp_meta.egress import _EgressMixin
from src.channels.parts.whatsapp_meta.helpers import (  # noqa: F401 - re-exported
    calls_enabled,
    graph_version,
    normalize_recipient,
    service_window_open,
    window_expires_at,
)
from src.channels.parts.whatsapp_meta.ingress import _IngressMixin


class WhatsAppMetaAdapter(_IngressMixin, _EgressMixin, ChannelAdapter):
    """Implementasi penuh WhatsApp Cloud API di atas :class:`ChannelAdapter`."""

    kind = "whatsapp"
    display_name = "WhatsApp"


# The grouped mixins exist only to keep one responsibility per source part; they
# are deleted again so ``dir()`` and the exported surface stay exactly as before.
del _IngressMixin, _EgressMixin


ADAPTER = WhatsAppMetaAdapter()
"""Instance adapter proses-tunggal (stateless; aman dipakai bersama antar request)."""


def adapter() -> WhatsAppMetaAdapter:
    """Adapter WhatsApp untuk proses ini (alias :data:`ADAPTER`)."""
    return ADAPTER


def verify_webhook(headers: Mapping[str, str], raw_body: bytes) -> bool:
    """Helper router: verifikasi tanda tangan webhook WhatsApp."""
    return _facade.ADAPTER.verify_signature(headers, raw_body)


def parse_webhook(payload: Mapping[str, Any], *, tenant_id: str) -> InboundParse:
    """Helper router: normalisasi webhook WhatsApp untuk satu tenant."""
    return _facade.ADAPTER.parse(payload, tenant_id=tenant_id)


async def send_text(
    binding: Mapping[str, Any],
    to: str,
    text: str,
    *,
    last_inbound_at: datetime | None = None,
    idempotency_key: str | None = None,
) -> ChannelSendResult:
    """Kirim teks lewat adapter aktif (dipakai Human Inbox dan notifikasi staff)."""
    return await _facade.ADAPTER.send_text(
        binding, to, text, last_inbound_at=last_inbound_at, idempotency_key=idempotency_key
    )


async def send_audio(
    binding: Mapping[str, Any],
    to: str,
    audio: bytes,
    *,
    mime_type: str = "audio/ogg",
    voice_note: bool = True,
    last_inbound_at: datetime | None = None,
    idempotency_key: str | None = None,
) -> ChannelSendResult:
    """Kirim voice note lewat adapter aktif (dipakai pipeline giliran)."""
    return await _facade.ADAPTER.send_audio(
        binding,
        to,
        audio,
        mime_type=mime_type,
        voice_note=voice_note,
        last_inbound_at=last_inbound_at,
        idempotency_key=idempotency_key,
    )


def sort_key(event: ChannelInboundEvent) -> tuple[int, datetime]:
    """Urutan proses: panggilan (dering) dulu, lalu pesan; waktu sebagai tie-break."""
    return (0 if event.kind in ("call_started", "call_ended") else 1, event.occurred_at)

"""Dasar adapter kanal yang **belum aktif** (Segera Hadir).

Messenger, Instagram DM, dan TikTok memakai kelas ini sampai integrasinya
dikerjakan. Tujuannya bukan "seolah jalan", melainkan memastikan seam
`ChannelAdapter` tetap teruji: katalog menandai kanal non-aktif dan setiap upaya
kirim/parse menaikkan :class:`ChannelNotEnabled` yang bertipe.
"""

from __future__ import annotations

from typing import Any, Mapping

from src.channels.base import (
    ChannelAdapter,
    ChannelNotEnabled,
    ChannelSendResult,
    InboundParse,
)
from src.contracts.d24 import CHANNEL_CAPABILITIES, ChannelCapability, ChannelKind, ChannelInboundEvent


class DisabledChannelAdapter(ChannelAdapter):
    """Adapter kanal non-aktif: semua jalur ingress/egress menolak dengan tipe jelas."""

    kind: ChannelKind = "messenger"
    display_name = "Segera Hadir"

    def capabilities(self) -> ChannelCapability:
        return CHANNEL_CAPABILITIES[self.kind]

    def verify_signature(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        # Kanal belum punya rahasia aplikasi; tidak ada tanda tangan yang bisa sah.
        return False

    def parse(self, payload: Mapping[str, Any], *, tenant_id: str) -> InboundParse:
        raise ChannelNotEnabled(self.kind, detail="channel integration is not available yet (Coming Soon)")

    def parse_inbound(
        self, payload: Mapping[str, Any], *, tenant_id: str
    ) -> list[ChannelInboundEvent]:
        raise ChannelNotEnabled(self.kind, detail="channel integration is not available yet (Coming Soon)")

    async def send_text(
        self,
        binding: Mapping[str, Any],
        to: str,
        text: str,
        *,
        last_inbound_at: Any = None,
        idempotency_key: str | None = None,
    ) -> ChannelSendResult:
        raise ChannelNotEnabled(self.kind, detail="channel integration is not available yet (Coming Soon)")

    def resolve_tenant(self, binding_hint: Any) -> str | None:
        return None


__all__ = ["DisabledChannelAdapter"]

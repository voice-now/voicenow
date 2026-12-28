"""Normalized inbound channel events, channel capabilities, and handoff reasons."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Any, Final, Literal, Mapping

from .media import MediaRef

ChannelKind = Literal["webchat", "whatsapp", "messenger", "instagram", "tiktok"]
"""Kanal yang dikenal. ``webchat`` dan ``whatsapp`` aktif pada D-24 v1.

``webchat`` is the first-party channel: the embeddable widget on the operator's
own site talks to :mod:`src.unified_server_webchat_routes`, so a fresh install
can prove the whole pipeline without a Meta account.
"""

InboundKind = Literal["message", "call_started", "call_ended", "status", "unknown"]


# ---------------------------------------------------------------------------
# Event kanal masuk (normalisasi lintas kanal)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ChannelInboundEvent:
    """Event masuk yang sudah dinormalisasi dari webhook provider mana pun.

    ``event_id`` adalah kunci idempotensi provider (mis. ``messages[].id`` WhatsApp)
    sehingga retry webhook tidak menggandakan balasan atau baris usage.
    """

    channel: ChannelKind
    tenant_id: str
    event_id: str
    kind: InboundKind
    sender: str
    recipient: str
    occurred_at: datetime
    text: str | None = None
    media: tuple[MediaRef, ...] = ()
    provider_thread_id: str | None = None
    raw: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        if not self.tenant_id.strip():
            raise ValueError("tenant_id is required")
        if not self.event_id.strip():
            raise ValueError("event_id is required (idempotency)")

    @property
    def is_message(self) -> bool:
        return self.kind == "message"

    @property
    def has_text(self) -> bool:
        return bool(self.text and self.text.strip())


# Persisted handoff reason written when a tenant runs out of usage units. The
# neutral name replaced ``ai_paused_quota``; rows written before migration 0004
# still carry the old value, so :func:`normalize_handoff_reason` maps it on read.
PAUSED_USAGE_LIMIT: Final = "ai_paused_usage_limit"
LEGACY_PAUSED_QUOTA: Final = "ai_paused_quota"  # read-only alias, remove next release
_HANDOFF_REASON_ALIASES: Final[Mapping[str, str]] = MappingProxyType(
    {LEGACY_PAUSED_QUOTA: PAUSED_USAGE_LIMIT}
)

_PAUSED_LIMIT: Final = PAUSED_USAGE_LIMIT


def normalize_handoff_reason(value: str | None) -> str | None:
    """Map a pre-0004 persisted ``handoff_reason`` to its neutral name.

    The database migration rewrites stored rows, but a deployment that still
    runs the previous release can write the old value after the migration has
    been applied. Reading both spellings for one release keeps the Human Inbox
    honest during that window; the alias can be dropped with the next release.
    """
    if not value:
        return value
    return _HANDOFF_REASON_ALIASES.get(value, value)


# ---------------------------------------------------------------------------
# Kapabilitas kanal (seam omnichannel)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChannelCapability:
    """Kemampuan satu kanal. Kanal non-aktif tampil "Segera Hadir" di UI."""

    kind: ChannelKind
    label: str
    active: bool
    voice: bool = False
    messaging: bool = True
    coexistence: bool = False
    notes: str = ""


CHANNEL_CAPABILITIES: Final = MappingProxyType(
    {
        "webchat": ChannelCapability(
            kind="webchat",
            label="Web chat",
            active=True,
            voice=False,
            messaging=True,
            coexistence=False,
            notes="Embeddable widget on your own site. No third-party account required.",
        ),
        "whatsapp": ChannelCapability(
            kind="whatsapp",
            label="WhatsApp",
            active=True,
            voice=True,
            messaging=True,
            coexistence=True,
            notes="Meta Cloud API: Calling API (Standard) + Messaging/Coexistence.",
        ),
        "messenger": ChannelCapability(
            kind="messenger",
            label="Messenger",
            active=True,
            voice=False,
            messaging=True,
            notes="Manual Meta Page setup: text replies inside the 24-hour messaging window.",
        ),
        "instagram": ChannelCapability(
            kind="instagram",
            label="Instagram DM",
            active=True,
            voice=False,
            messaging=True,
            notes=(
                "Manual Meta Page setup for linked Instagram Professional accounts: "
                "text replies inside the 24-hour messaging window. Instagram Login "
                "without a Page is not available yet."
            ),
        ),
        "tiktok": ChannelCapability(
            kind="tiktok",
            label="TikTok",
            active=False,
            voice=False,
            messaging=True,
            notes="Segera Hadir — seam ChannelAdapter, belum diintegrasikan.",
        ),
    }
)

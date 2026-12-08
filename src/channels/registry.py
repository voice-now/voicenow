"""Registry adapter kanal + katalog UI ("Segera Hadir").

Satu sumber kebenaran untuk pertanyaan "kanal apa yang aktif?" — router webhook,
Human Inbox, dan kartu Integrasi di UI membaca dari sini, bukan dari flag lokal.
"""

from __future__ import annotations

from typing import Any

from src.channels.base import ChannelAdapter, ChannelNotEnabled
from src.channels.instagram import InstagramAdapter
from src.channels.messenger import MessengerAdapter
from src.channels.tiktok import TikTokAdapter
from src.channels.webchat import WebchatAdapter
from src.channels.whatsapp_meta import WhatsAppMetaAdapter, calls_enabled
from src.contracts.d24 import CHANNEL_CAPABILITIES, ChannelCapability, ChannelKind

# Urutan kartu UI: kanal aktif lebih dulu, sisanya "Segera Hadir" sesuai katalog.
# Web chat leads because it is the channel a fresh install can use with no
# third-party account.
CATALOG_ORDER: tuple[ChannelKind, ...] = (
    "webchat",
    "whatsapp",
    "messenger",
    "instagram",
    "tiktok",
)

_ADAPTERS: dict[ChannelKind, ChannelAdapter] = {
    "webchat": WebchatAdapter(),
    "whatsapp": WhatsAppMetaAdapter(),
    "messenger": MessengerAdapter(),
    "instagram": InstagramAdapter(),
    "tiktok": TikTokAdapter(),
}


def get_adapter(kind: str) -> ChannelAdapter:
    """Adapter untuk satu kanal (termasuk stub non-aktif, agar UI bisa introspeksi).

    Melempar :class:`ChannelNotEnabled` untuk kanal yang tidak dikenal supaya
    pemanggil tidak diam-diam memproses payload asing.
    """
    adapter = _ADAPTERS.get(str(kind))  # type: ignore[arg-type]
    if adapter is None:
        raise ChannelNotEnabled(str(kind), detail="unknown channel")
    return adapter


def adapter_or_none(kind: str) -> ChannelAdapter | None:
    return _ADAPTERS.get(str(kind))  # type: ignore[arg-type]


def active_channels() -> tuple[ChannelAdapter, ...]:
    """Adapter yang katalognya ``active=True`` (web chat + WhatsApp)."""
    return tuple(a for a in _ADAPTERS.values() if a.active)


def all_capabilities() -> tuple[ChannelCapability, ...]:
    return tuple(CHANNEL_CAPABILITIES[kind] for kind in CATALOG_ORDER)


def channel_catalog() -> list[dict[str, Any]]:
    """Katalog untuk kartu UI: kanal aktif + kartu "Segera Hadir" non-aktif."""
    rows: list[dict[str, Any]] = []
    for kind in CATALOG_ORDER:
        capability = CHANNEL_CAPABILITIES[kind]
        adapter = _ADAPTERS[kind]
        rows.append(
            {
                "kind": kind,
                "label": capability.label,
                "active": bool(capability.active),
                "voice": bool(capability.voice),
                "messaging": bool(capability.messaging),
                "coexistence": bool(capability.coexistence),
                "notes": capability.notes,
                "coming_soon": not capability.active,
                "send_supported": bool(adapter.active),
                # Voice hanya tersedia bila env mengaktifkan Calling API (belum terbukti).
                "voice_available": bool(capability.active and calls_enabled()),
            }
        )
    return rows


def is_active(kind: str) -> bool:
    adapter = adapter_or_none(kind)
    return bool(adapter and adapter.active)


__all__ = [
    "CATALOG_ORDER",
    "active_channels",
    "adapter_or_none",
    "all_capabilities",
    "channel_catalog",
    "get_adapter",
    "is_active",
]

"""Seam Messenger (belum aktif — "Segera Hadir").

Belum ada integrasi Meta Messenger/Direct di D-24 v1. Kelas ini hanya
membuktikan seam `ChannelAdapter` siap: katalog menandai ``active=False`` dan
setiap upaya kirim/parse menaikkan :class:`ChannelNotEnabled`.
"""

from __future__ import annotations

from src.channels._disabled import DisabledChannelAdapter


class MessengerAdapter(DisabledChannelAdapter):
    kind = "messenger"
    display_name = "Messenger"


__all__ = ["MessengerAdapter"]

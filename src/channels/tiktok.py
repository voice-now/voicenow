"""Seam TikTok DM (belum aktif — "Segera Hadir").

TikTok Business Messaging memakai API dan model persetujuan yang berbeda dari
Meta. Tidak ada kredensial, webhook, atau uji nyata pada D-24 v1; kanal ini
menolak semua ingress/egress dengan :class:`ChannelNotEnabled`.
"""

from __future__ import annotations

from src.channels._disabled import DisabledChannelAdapter


class TikTokAdapter(DisabledChannelAdapter):
    kind = "tiktok"
    display_name = "TikTok"


__all__ = ["TikTokAdapter"]

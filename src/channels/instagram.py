"""Seam Instagram DM (belum aktif — "Segera Hadir").

Instagram DM memakai Graph API yang sama dengan Messenger, tetapi izin aplikasi
dan bentuk webhook-nya belum diverifikasi. Kanal ini menolak semua ingress/egress
dengan :class:`ChannelNotEnabled` sampai integrasinya dikerjakan.
"""

from __future__ import annotations

from src.channels._disabled import DisabledChannelAdapter


class InstagramAdapter(DisabledChannelAdapter):
    kind = "instagram"
    display_name = "Instagram DM"


__all__ = ["InstagramAdapter"]

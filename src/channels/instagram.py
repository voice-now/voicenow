"""Seam Instagram DM (belum aktif — "Segera Hadir").

Instagram DM memakai Graph API yang sama dengan Messenger. Helper bersama
(signature, dedup, echo, jendela 24 jam, Send API) sudah tersedia di
:mod:`src.channels.meta_social`; kanal ini tetap menolak semua ingress/egress
dengan :class:`ChannelNotEnabled` sampai integrasi #74 dikerjakan.
"""

from __future__ import annotations

from src.channels._disabled import DisabledChannelAdapter


class InstagramAdapter(DisabledChannelAdapter):
    kind = "instagram"
    display_name = "Instagram DM"


__all__ = ["InstagramAdapter"]

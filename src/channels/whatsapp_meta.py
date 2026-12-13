"""Adapter WhatsApp — Meta Cloud API (Messaging + Coexistence + Calling).

Ini satu-satunya kanal yang **aktif** pada D-24 v1. Semua ingress/egress WhatsApp
melewati kelas di modul ini supaya sisa control plane tidak pernah menyentuh
Graph API secara langsung.

Batas bukti (28 November 2026):

* Messaging standar (teks, status, media) sudah terbukti di staging.
* Tiga field Coexistence (``history``, ``smb_app_state_sync``,
  ``smb_message_echoes``) masih menunggu izin Tech Provider/App Review Meta
  (subcode 1929002) — di sini diparse *defensif* dan dikembalikan sebagai
  ``PendingField``, bukan crash dan bukan klaim berhasil.
* **Calling API belum terbukti**: nomor staging masih ``TIER_250`` sehingga Meta
  menolak ``code=138015 / subcode=2593145``; panggilan Cloud API baru tersedia
  pada messaging limit ``>= 2.000``. Setiap bentuk payload panggilan ditandai
  ``TODO(verify)`` dan kendali panggilan digerbangi env ``META_CALLING_ENABLED``.

Keamanan: token akses tidak pernah dicetak/log. Dekripsi kredensial memakai jalur
tunggal :mod:`src.meta_channel` (Fernet dengan ``META_TOKEN_ENCRYPTION_KEY``) —
modul ini tidak membuka jalur kripto kedua.

Split layout (``src/channels/parts/whatsapp_meta/``), imported in this order:

  helpers  pure parse/format helpers and the three network primitives
  ingress  signature verification, ``parse`` and the per-envelope parsers
  egress   tenant/credential resolution, sending, media and call control
  exposed  the concrete adapter class, the ADAPTER singleton, router helpers

The adapter methods split cleanly by direction, so ``exposed`` composes two
non-exported mixins (``_IngressMixin``/``_EgressMixin``) into the same
:class:`WhatsAppMetaAdapter`.

This module is a monkeypatch seam: ``ADAPTER`` and the module-level helpers are
read and patched on this path (``src.parts.ticket_wa.sender`` resolves
``src.channels.whatsapp_meta.send_text`` at call time). The parts are ordinary
modules; this module imports them in order and re-exports every name. A call
site that must honour a patch made here reads the name from this module at call
time (``import src.channels.whatsapp_meta as _facade``), which keeps the seams
working while the code itself lives in a real module. It also stays the one file
under ``src/channels/`` that names the Graph host, which
``tests/test_inbox_boundary.py`` guards.
"""

from __future__ import annotations

import asyncio  # noqa: F401 - re-exported namespace
import hashlib  # noqa: F401 - re-exported namespace
import hmac  # noqa: F401 - re-exported namespace
import json  # noqa: F401 - re-exported namespace
import os  # noqa: F401 - re-exported namespace
import re
from datetime import datetime, timedelta, timezone  # noqa: F401 - re-exported namespace
from typing import Any, Mapping  # noqa: F401 - re-exported namespace
from urllib.parse import urlsplit  # noqa: F401 - re-exported namespace

from src.channels.base import (  # noqa: F401 - re-exported namespace
    ChannelAdapter,
    ChannelSendError,
    ChannelSendResult,
    ContactRef,
    InboundParse,
    PendingField,
    header_value,
    media_kind_of,
)
from src.contracts.d24 import (  # noqa: F401 - re-exported namespace
    CHANNEL_CAPABILITIES,
    ChannelCapability,
    ChannelInboundEvent,
    MediaRef,
)

GRAPH_BASE = "https://graph.facebook.com"
DEFAULT_GRAPH_VERSION = "v27.0"
SERVICE_WINDOW = timedelta(hours=24)
MAX_BODY_CHARS = 4096

# TODO(verify): not in docs/03-verified-api-reference.md yet. Media audio list
# from the public Cloud API docs (AAC/AMR/MP3/MP4/OGG-Opus, max 16 MB).
AUDIO_MIME_TYPES: frozenset[str] = frozenset(
    {"audio/aac", "audio/amr", "audio/mpeg", "audio/mp4", "audio/ogg"}
)
MAX_AUDIO_BYTES = 16 * 1024 * 1024
# Media-download hosts that may receive the Graph token.
_MEDIA_HOST_SUFFIXES = (".fbsbx.com", ".facebook.com", ".whatsapp.net")

# Field Coexistence yang sudah dipetakan tetapi masih menunggu izin Meta.
PENDING_COEXISTENCE_FIELDS: tuple[str, ...] = (
    "history",
    "smb_app_state_sync",
    "smb_message_echoes",
)

# Tolak pesan karena jendela 24 jam habis: Meta memakai 131047 (dan 470 pada
# jalur lama). Angka lain sengaja TIDAK dianggap kebutuhan template.
TEMPLATE_REQUIRED_CODES = frozenset({"131047", "470"})
RETRYABLE_CODES = frozenset({"131016", "131056", "1", "2"})

# Riwayat ditolak pelanggan saat share chat (bukti 27 Nov 2026).
HISTORY_DECLINED_CODE = "2593109"

CALL_EVENTS = {
    "connect": "call_started",
    "call_started": "call_started",
    "terminate": "call_ended",
    "call_ended": "call_ended",
    "ended": "call_ended",
}

_DIGITS = re.compile(r"^[0-9]{7,20}$")

_AUDIO_EXTENSIONS: Mapping[str, str] = {
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/aac": "aac",
    "audio/amr": "amr",
}
"""MIME audio yang didukung Meta → ekstensi berkas unggahan."""


# One responsibility per module; every name below is re-exported unchanged.
from src.channels.parts.whatsapp_meta.helpers import (  # noqa: F401,E402
    _audio_mime,
    _callback_of,
    _epoch,
    _error_of,
    _get_bytes,
    _media_of,
    _media_url_allowed,
    _post_json,
    _post_multipart,
    _rows,
    _text,
    calls_enabled,
    graph_version,
    normalize_recipient,
    service_window_open,
    window_expires_at,
)
from src.channels.parts.whatsapp_meta.ingress import _IngressMixin  # noqa: F401,E402
from src.channels.parts.whatsapp_meta.egress import _EgressMixin  # noqa: F401,E402
from src.channels.parts.whatsapp_meta.exposed import (  # noqa: F401,E402
    ADAPTER,
    WhatsAppMetaAdapter,
    adapter,
    parse_webhook,
    send_audio,
    send_text,
    sort_key,
    verify_webhook,
)

# The ingress/egress mixins are composed by ``exposed``; the facade never
# exported them.
del _IngressMixin, _EgressMixin

__all__ = [
    "ADAPTER",
    "AUDIO_MIME_TYPES",
    "DEFAULT_GRAPH_VERSION",
    "GRAPH_BASE",
    "MAX_AUDIO_BYTES",
    "PENDING_COEXISTENCE_FIELDS",
    "SERVICE_WINDOW",
    "WhatsAppMetaAdapter",
    "adapter",
    "calls_enabled",
    "graph_version",
    "normalize_recipient",
    "parse_webhook",
    "send_audio",
    "send_text",
    "service_window_open",
    "sort_key",
    "verify_webhook",
    "window_expires_at",
]

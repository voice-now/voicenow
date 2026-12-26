"""Conversation identity and the read-only compatibility helpers.

Imported by ``src.meta_runtime``; see the package docstring of
``src.meta_runtime_parts``.
"""
from __future__ import annotations

import re
from typing import Any

import src.meta_runtime as _facade  # late-bound patch seam
from src.contracts.d24 import PAUSED_USAGE_LIMIT
from src import meta_voice


_PEER = re.compile(r"[A-Za-z0-9._:+-]{1,128}")
# Alasan handoff yang ditampilkan di Human Inbox. Baris lama masih menyimpan
# ejaan komersial sebelumnya; migration 0004 menulis ulang dan pembacaan
# memakai ``normalize_handoff_reason`` selama satu rilis.
USAGE_HANDOFF = PAUSED_USAGE_LIMIT
LEDGER_HANDOFF = "ledger_unavailable"

_worker = None  # kompatibilitas modul lama; runtime stateless tidak punya worker


def _peer(value: Any) -> str | None:
    if isinstance(value, str) and _PEER.fullmatch(value):
        return value
    return None


def conversation_for(peer: str, *, channel: str = "whatsapp") -> str:
    """Identitas percakapan Human Inbox: digit nomor, ``meta:<id>``, atau id web chat.

    Web chat conversation ids are already canonical (``site:session``): the
    widget generates an opaque, site-scoped session id and the inbox keys on it.
    Meta-social channels key on the asset id as well as the peer id so two
    Pages/accounts on one install can never share a conversation.
    """
    value = str(peer or "").strip()
    if channel == "webchat":
        return value
    if channel in ("messenger", "instagram"):
        return f"{channel}:{value}"
    digits = re.sub(r"\D", "", value)
    if 8 <= len(digits) <= 15:
        return digits
    return "meta:" + value


def conversation_for_event(event: Any) -> str:
    """Conversation id for an inbound event, including the Meta-social asset."""
    channel = str(getattr(event, "channel", "whatsapp") or "whatsapp")
    if channel in ("messenger", "instagram"):
        raw = getattr(event, "raw", None)
        raw = raw if isinstance(raw, dict) or hasattr(raw, "get") else {}
        asset_id = raw.get("asset_id") or getattr(event, "recipient", "")
        peer_id = raw.get("peer_id") or getattr(event, "sender", "")
        from src.channels.meta_social import normalize_identity

        identity = normalize_identity(channel, asset_id, peer_id)
        if identity is not None:
            return identity.conversation_id
    return conversation_for(getattr(event, "sender", ""), channel=channel)


# ---------------------------------------------------------------------------
# Kompatibilitas baca (official-only)
# ---------------------------------------------------------------------------


def managed(tenant: str | None) -> bool:
    """True bila tenant punya binding resmi (sistem 100% official)."""
    if not tenant:
        return False
    try:
        from src.meta_channel import binding_for_tenant

        return binding_for_tenant(str(tenant)) is not None
    except Exception:  # noqa: BLE001 — status baca tidak boleh memutus request
        return False


def writer(tenant: str | None) -> str | None:
    """Transport aktif tenant. Tidak ada lagi ``qr``/``validation``/``paused``."""
    return "official" if _facade.managed(tenant) else None


def calling_unproven() -> bool:
    """Calling API Meta belum terbukti (dipakai UI/health untuk tidak mengklaim)."""
    return not meta_voice.calling_status()["proven"]

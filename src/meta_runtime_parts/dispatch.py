"""Channel binding, delivery window and reply dispatch.

Imported by ``src.meta_runtime``; see the package docstring of
``src.meta_runtime_parts``.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

from src.channels.base import ChannelSendResult
from src.providers.base import AudioClip
from src import inbox_wa, meta_voice

from src.meta_runtime_parts.contracts import log

async def _dispatch_reply(
    adapter: Any,
    binding: Mapping[str, Any],
    conversation: str,
    reply: meta_voice.AgentReply,
    *,
    last_inbound_at: datetime | None,
    idempotency_key: str,
) -> ChannelSendResult:
    """Kirim balasan: voice note bila ada audio, selain itu (atau gagal) teks.

    Fallback teks wajib: audio yang ditolak Meta (mis. media upload error) tidak
    boleh membuat pelanggan tidak menerima balasan apa pun.
    """
    audio = getattr(reply, "audio", None)
    send_audio = getattr(adapter, "send_audio", None)
    if isinstance(audio, AudioClip) and audio.data and callable(send_audio):
        try:
            voice: ChannelSendResult | None = await send_audio(
                binding,
                conversation,
                audio.data,
                mime_type=audio.mime,
                voice_note=True,
                last_inbound_at=last_inbound_at,
                idempotency_key=idempotency_key,
            )
        except Exception as exc:  # noqa: BLE001 — audio gagal tidak boleh memutus webhook
            log.warning("voice reply dispatch failed (%s)", type(exc).__name__)
            voice = None
        if voice is not None and voice.ok:
            return voice
        if voice is not None:
            log.warning(
                "voice reply rejected (%s); fallback ke teks",
                voice.error_code or voice.status,
            )
    return await adapter.send_text(
        binding,
        conversation,
        reply.text or "",
        last_inbound_at=last_inbound_at,
        idempotency_key=idempotency_key,
    )


def _binding(tenant_id: str, channel: str = "whatsapp") -> Mapping[str, Any] | None:
    if channel == "webchat":
        try:
            from src import webchat

            return webchat.binding_for_tenant(tenant_id)
        except Exception:  # noqa: BLE001
            return None
    if channel in ("messenger", "instagram"):
        try:
            from src import meta_social_channel

            return meta_social_channel.binding_for_tenant(tenant_id, channel)
        except Exception:  # noqa: BLE001
            return None
    try:
        from src.meta_channel import binding_for_tenant

        return binding_for_tenant(tenant_id)
    except Exception:  # noqa: BLE001
        return None


def _binding_issue(binding: Mapping[str, Any] | None, recipient: str) -> str | None:
    if not binding:
        return "channel_unavailable"
    bound_phone = binding.get("phone_number_id") or binding.get("external_id")
    if not recipient or recipient != bound_phone:
        return "channel_changed"
    return None


def _last_inbound(
    tenant_id: str, conversation: str, *, channel: str = "whatsapp"
) -> datetime | None:
    try:
        return inbox_wa.last_inbound_at(tenant_id, conversation, channel=channel)
    except Exception:  # noqa: BLE001
        return None

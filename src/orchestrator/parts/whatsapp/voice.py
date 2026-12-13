"""Voice-note stages: STT, fail-soft TTS and the reply upgrade.

Imported by ``src.orchestrator.whatsapp``; see the package docstring of
``src.orchestrator.parts.whatsapp``.
"""
from __future__ import annotations

import src.orchestrator.whatsapp as _facade  # late-bound patch seam
from src.contracts.d24 import MediaRef
from src.providers.base import AgentReply, AudioClip, ProviderNotConfigured
from src.providers.registry import ProviderRegistry
from src.providers.stt import STTRequest
from src.providers.tts import TTSRequest, VoiceSpec

from src.orchestrator.parts.whatsapp.contracts import (
    MediaFetcher,
    TenantProfile,
    as_voice_reply,
)
from src.orchestrator.parts.whatsapp.settings import MAX_REPLY_CHARS, _URL, log


async def _transcribe(
    registry: ProviderRegistry, tenant_id: str, media: MediaRef, profile: TenantProfile, fetch: MediaFetcher
) -> str | AgentReply:
    try:
        stt = registry.resolve("stt")
    except ProviderNotConfigured:
        return AgentReply(False, reason="unsupported_media", detail="STT is not configured")
    try:
        clip = await fetch(tenant_id, media)
    except Exception as exc:
        log.warning("voice note download failed (%s)", type(exc).__name__)
        return AgentReply(False, reason="media_unavailable", detail=str(getattr(exc, "code", "") or type(exc).__name__))
    try:
        transcript = await stt.transcribe(STTRequest(audio=clip, prompt=profile.name))
    except Exception as exc:
        log.warning("voice note transcription failed (%s)", type(exc).__name__)
        return AgentReply(False, reason="stt_failed", detail=type(exc).__name__)
    text = str(getattr(transcript, "text", "") or "").strip()
    return text[:MAX_REPLY_CHARS] if text else AgentReply(False, reason="stt_empty", detail="empty transcript")


async def _speak(registry: ProviderRegistry, text: str, profile: TenantProfile) -> AudioClip | None:
    """TTS is fail-soft. Replies containing a link stay text-only so the link can be tapped."""
    if _URL.search(text):
        return None
    try:
        tts = registry.resolve_or_none("tts")
        if tts is None:
            return None
        result = await tts.synthesize(
            TTSRequest(text=text, voice=VoiceSpec(id=profile.voice_id, language=profile.language), format="opus")
        )
    except Exception as exc:
        log.warning("voice reply synthesis failed (%s)", type(exc).__name__)
        return None
    audio = getattr(result, "audio", None)
    return audio if isinstance(audio, AudioClip) and audio.data else None


async def _finish(registry: ProviderRegistry, reply: AgentReply, profile: TenantProfile, voice_in: bool) -> AgentReply:
    if not reply.ok or not voice_in or not reply.text:
        return reply
    return as_voice_reply(reply, audio=await _facade._speak(registry, reply.text, profile))

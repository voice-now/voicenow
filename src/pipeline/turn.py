"""Pipeline giliran modular: teks/voice note → STT → LLM → TTS.

Satu fungsi :func:`run_turn` menyatukan potongan yang dulu tersebar:

1. **STT** — voice note WhatsApp (``MediaRef.kind == "audio"``) diunduh lewat
   :func:`src.media.fetch.fetch_meta_media` lalu ditranskripsi provider lokal.
   Tanpa ``STT_BASE_URL`` hasilnya ``stt_not_configured`` (degradasi bertipe).
2. **LLM** — system prompt netral + riwayat + pesan user; tanpa ``LLM_BASE_URL``
   hasilnya ``llm_not_configured``.
3. **TTS** — bila balasan diminta bersuara (voice note masuk dan TTS tersedia):
   sintesis Opus. **Fail-soft**: kegagalan TTS tidak membatalkan balasan teks.

Semua kegagalan wajar adalah ``TurnResult(ok=False, reason=...)``; hanya bug
pemrograman yang melempar. Tidak ada bytes audio/token yang masuk log.

Sejak Decision 3A, :func:`run_turn` juga menjadi **fallback netral** dari
orchestrator default (mode ``auto``): bila profil tenant tidak terbaca
(minimal/zero-DB install atau tenant baru), giliran tetap dijawab dengan prompt
netral alih-alih gagal tertutup.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from src.contracts.d24 import ChannelInboundEvent, MediaRef
from src.media import fetch as media_fetch
from src.media.fetch import MediaFetchError
from src.providers.base import (
    AudioClip,
    ProviderError,
    ProviderNotConfigured,
    ProviderTimeout,
    ProviderUnavailable,
    Usage,
)
from src.providers.llm import LLMMessage, LLMRequest
from src.providers.registry import ProviderRegistry, get_registry
from src.providers.stt import STTProvider, STTRequest
from src.providers.tts import TTSRequest

log = logging.getLogger(__name__)

DEFAULT_SYSTEM_PROMPT = (
    "You are the customer service assistant for this business. "
    "Answer helpfully, briefly, and in the customer's language."
)
"""System prompt netral EN dipakai bila pemanggil tidak memberi persona tenant."""

DEFAULT_AUDIO_MIME = "audio/ogg"


async def fetch_meta_media(media_id: str, access_token: str, **kwargs: Any) -> "media_fetch.FetchedMedia":
    """Seam unduhan media (satu titik untuk diuji/di-override tanpa jaringan).

    Pemanggil boleh mem-patch fungsi ini **atau** ``src.media.fetch.fetch_meta_media``;
    keduanya mengarah ke transport yang sama.
    """
    return await media_fetch.fetch_meta_media(media_id, access_token, **kwargs)


@dataclass(frozen=True, slots=True)
class TurnResult:
    """Hasil satu giliran percakapan (teks final + opsional audio balasan)."""

    ok: bool
    text: str = ""
    transcript: str | None = None
    audio: AudioClip | None = None
    reason: str = ""
    detail: str = ""
    # A slow-but-alive model (the first turn of a CPU-only Ollama) is worth
    # retrying; the caller keeps the message instead of treating the turn as
    # a dead conversation.
    retryable: bool = False
    usage: Usage | None = None

    def to_payload(self) -> dict[str, Any]:
        """Ringkasan JSON-safe (bytes audio hanya dilaporkan ukurannya)."""
        return {
            "ok": self.ok,
            "text": self.text,
            "transcript": self.transcript,
            "reason": self.reason,
            "detail": self.detail,
            "retryable": self.retryable,
            "audio": None if self.audio is None else {
                "mime": self.audio.mime,
                "bytes": len(self.audio.data),
            },
            "usage": None if self.usage is None else {
                "input_tokens": self.usage.input_tokens,
                "output_tokens": self.usage.output_tokens,
                "audio_seconds": self.usage.audio_seconds,
                "characters": self.usage.characters,
            },
        }


def audio_media_of(event: ChannelInboundEvent) -> MediaRef | None:
    """Media audio pertama pada event (voice note), atau ``None``."""
    return next((media for media in event.media if media.kind == "audio"), None)


def _binding_token(binding: Mapping[str, Any] | None) -> str:
    if not binding:
        return ""
    value = binding.get("access_token")
    return value.strip() if isinstance(value, str) else ""


def _tenant_access_token(tenant_id: str) -> str | None:
    """Token Graph terdekripsi untuk tenant (DB); gagal = ``None``, bukan raise."""
    try:
        from src import meta_channel

        _waba, _phone, token = meta_channel.channel_credentials(tenant_id)
    except Exception:  # noqa: BLE001 — kredensial tak terbaca = degradasi bertipe
        return None
    return token or None


def _merge_usage(*items: Usage | None) -> Usage | None:
    parts = [item for item in items if item is not None]
    if not parts:
        return None
    return Usage(
        input_tokens=sum(part.input_tokens for part in parts),
        output_tokens=sum(part.output_tokens for part in parts),
        audio_seconds=sum(part.audio_seconds for part in parts),
        characters=sum(part.characters for part in parts),
    )


def _provider_failure(exc: ProviderError, prefix: str) -> TurnResult:
    """Map a provider error onto a typed turn result.

    A timeout or a temporarily unreachable endpoint is retryable: the model is
    slow/starting, not broken. The caller can therefore keep the message and
    try again instead of treating the conversation as dead. Auth/format errors
    (and any other provider failure) stay non-retryable ``<prefix>_failed``.
    """
    if isinstance(exc, ProviderTimeout):
        return TurnResult(
            False, reason=f"{prefix}_timeout", detail=type(exc).__name__, retryable=True
        )
    if isinstance(exc, ProviderUnavailable):
        return TurnResult(
            False, reason=f"{prefix}_unavailable", detail=type(exc).__name__, retryable=True
        )
    return TurnResult(False, reason=f"{prefix}_failed", detail=type(exc).__name__)


async def _resolve_user_text(
    tenant_id: str,
    event: ChannelInboundEvent,
    *,
    stt: STTProvider,
    audio_ref: MediaRef,
    binding: Mapping[str, Any] | None,
    access_token: str | None,
    media_bytes: bytes | None,
) -> tuple[str, str | None, Usage | None] | TurnResult:
    """Transkrip voice note (atau gabung dengan caption).

    Mengembalikan ``(user_text, transcript, usage)`` atau ``TurnResult`` gagal
    yang siap dikembalikan pemanggil.
    """
    mime_type = audio_ref.mime_type or DEFAULT_AUDIO_MIME
    audio_data = media_bytes
    if audio_data is None:
        if not audio_ref.provider_id:
            return TurnResult(False, reason="audio_unavailable", detail="media without provider_id")
        token = (access_token or "").strip() or _binding_token(binding)
        if not token:
            token = (await asyncio.to_thread(_tenant_access_token, tenant_id)) or ""
        if not token:
            return TurnResult(
                False,
                reason="access_token_missing",
                detail="the tenant Graph token is not available",
            )
        try:
            fetched = await fetch_meta_media(audio_ref.provider_id, token)
        except MediaFetchError as exc:
            return TurnResult(
                False, reason="audio_fetch_failed", detail=f"{exc.reason}: {exc}"[:200]
            )
        audio_data = fetched.data
        mime_type = fetched.mime_type or mime_type
    try:
        transcript = await stt.transcribe(
            STTRequest(audio=AudioClip(data=audio_data, mime=mime_type))
        )
    except ProviderError as exc:
        return _provider_failure(exc, "stt")
    transcript_text = (transcript.text or "").strip()
    caption = (event.text or "").strip()
    if caption and transcript_text:
        user_text = f"{caption}\n{transcript_text}"
    else:
        user_text = caption or transcript_text
    if not user_text:
        return TurnResult(
            False, reason="empty_transcript", detail="STT produced no text"
        )
    return user_text, transcript_text or None, transcript.usage


async def run_turn(
    tenant_id: str,
    event: ChannelInboundEvent,
    *,
    registry: ProviderRegistry | None = None,
    binding: Mapping[str, Any] | None = None,
    access_token: str | None = None,
    system_prompt: str = "",
    history: list[LLMMessage] | None = None,
    reply_with_voice: bool = False,
    media_bytes: bytes | None = None,
) -> TurnResult:
    """Jalankan satu giliran: transkripsi bila perlu → LLM → TTS opsional.

    ``media_bytes`` menerima audio yang sudah diunduh pemanggil (mis. dari
    transport lain atau test) sehingga :func:`fetch_meta_media` tidak dipanggil.
    """
    reg = registry or get_registry()
    audio_ref = audio_media_of(event)
    user_text = (event.text or "").strip()
    transcript_text: str | None = None
    stt_usage: Usage | None = None

    if audio_ref is not None:
        try:
            stt = reg.resolve("stt")
        except ProviderNotConfigured as exc:
            return TurnResult(False, reason="stt_not_configured", detail=str(exc)[:200])
        resolved = await _resolve_user_text(
            tenant_id,
            event,
            stt=stt,
            audio_ref=audio_ref,
            binding=binding,
            access_token=access_token,
            media_bytes=media_bytes,
        )
        if isinstance(resolved, TurnResult):
            return resolved
        user_text, transcript_text, stt_usage = resolved
    elif not user_text:
        return TurnResult(
            False,
            reason="unsupported_media",
            detail="the message contains neither text nor processable audio",
        )

    try:
        llm = reg.resolve("llm")
    except ProviderNotConfigured as exc:
        return TurnResult(False, reason="llm_not_configured", detail=str(exc)[:200])

    messages: list[LLMMessage] = [
        LLMMessage(role="system", content=system_prompt.strip() or DEFAULT_SYSTEM_PROMPT)
    ]
    messages.extend(history or [])
    messages.append(LLMMessage(role="user", content=user_text))
    try:
        response = await llm.complete(LLMRequest(messages=messages))
    except ProviderError as exc:
        return _provider_failure(exc, "llm")

    reply_text = (response.text or "").strip()
    if not reply_text:
        return TurnResult(False, reason="empty_reply", detail="the provider produced no text")

    audio: AudioClip | None = None
    tts_usage: Usage | None = None
    tts = reg.resolve_or_none("tts")
    wants_voice = reply_with_voice or (audio_ref is not None and tts is not None)
    if wants_voice and tts is not None:
        try:
            synthesized = await tts.synthesize(TTSRequest(text=reply_text, format="opus"))
            if synthesized.audio.data:
                audio = synthesized.audio
                tts_usage = synthesized.usage
        except Exception as exc:  # noqa: BLE001 — TTS gagal tidak boleh membatalkan balasan teks
            log.warning("voice reply synthesis failed (%s)", type(exc).__name__)

    return TurnResult(
        True,
        text=reply_text,
        transcript=transcript_text,
        audio=audio,
        usage=_merge_usage(response.usage, stt_usage, tts_usage),
    )


__all__ = [
    "DEFAULT_AUDIO_MIME",
    "DEFAULT_SYSTEM_PROMPT",
    "TurnResult",
    "audio_media_of",
    "run_turn",
]

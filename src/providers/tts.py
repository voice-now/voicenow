"""Kontrak provider TTS (text-to-speech)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from src.providers.base import AudioClip, Usage

TTSFormat = Literal["opus", "mp3", "wav", "pcm"]

TTS_MIME: dict[str, str] = {
    "opus": "audio/ogg; codecs=opus",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "pcm": "audio/pcm",  # PCM16 mono little-endian; sample rate lives on AudioClip
}
"""MIME type of an :class:`AudioClip` per :data:`TTSFormat`, shared by adapters."""


class VoiceSpec(BaseModel):
    """``id`` milik provider; ``ref_text/ref_audio`` untuk cloning (opsional)."""

    id: str = ""
    language: str = "en"
    style: str = ""
    speed: float = 1.0
    ref_text: str = ""
    ref_audio: bytes | None = None


class TTSRequest(BaseModel):
    text: str
    voice: VoiceSpec = Field(default_factory=VoiceSpec)
    format: TTSFormat = "opus"
    sample_rate: int | None = None
    timeout_s: float = 30.0


class TTSResult(BaseModel):
    audio: AudioClip
    usage: Usage = Field(default_factory=Usage)
    provider: str = ""


@runtime_checkable
class TTSProvider(Protocol):
    name: str

    async def synthesize(self, req: TTSRequest) -> TTSResult: ...

    def stream(self, req: TTSRequest) -> AsyncIterator[bytes]:
        """Potongan audio untuk pipeline latensi rendah (v1.1)."""
        ...

    def voices(self) -> list[VoiceSpec]:
        """Katalog voice. Untuk adapter lokal: daftar model yang terpasang."""
        ...

    def capabilities(self) -> dict[str, bool]:
        """Kunci: streaming, cloning, styles, multilingual, ssml."""
        ...

    async def close(self) -> None: ...


__all__ = [
    "TTS_MIME",
    "TTSFormat",
    "TTSProvider",
    "TTSRequest",
    "TTSResult",
    "VoiceSpec",
]

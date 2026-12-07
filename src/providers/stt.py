"""Kontrak provider STT (speech-to-text). Jalur pemanggil baru dibuat di Fase 1."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from src.providers.base import AudioClip, Usage


class TranscriptSegment(BaseModel):
    text: str
    start_s: float | None = None
    end_s: float | None = None
    confidence: float | None = None


class Transcript(BaseModel):
    text: str
    language: str | None = None
    segments: list[TranscriptSegment] = Field(default_factory=list)
    is_partial: bool = False
    usage: Usage = Field(default_factory=Usage)
    provider: str = ""


class STTRequest(BaseModel):
    audio: AudioClip
    language: str | None = None  # None = auto-detect
    prompt: str = ""  # bias kosakata (nama bisnis)
    diarize: bool = False
    timeout_s: float = 30.0


@runtime_checkable
class STTProvider(Protocol):
    name: str

    async def transcribe(self, req: STTRequest) -> Transcript: ...

    def stream(self, req: STTRequest) -> AsyncIterator[TranscriptSegment]:
        """Partial transcript untuk mode streaming (v1.1)."""
        ...

    def capabilities(self) -> dict[str, bool]:
        """Kunci: streaming, diarization, language_detect, word_timestamps."""
        ...

    async def close(self) -> None: ...


__all__ = [
    "STTProvider",
    "STTRequest",
    "Transcript",
    "TranscriptSegment",
]

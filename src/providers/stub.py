"""Provider stub untuk CI — echo LLM, transkrip tetap STT, WAV senyap TTS.

Stub memenuhi Protocol yang sama dengan adapter nyata sehingga test kontrak
bisa memverifikasi registry, degradasi, dan alur tanpa jaringan maupun API key.
"""

from __future__ import annotations

import asyncio
import io
import struct
import wave
from collections.abc import AsyncIterator

from src.providers.base import AudioClip, Usage
from src.providers.llm import LLMDelta, LLMProvider, LLMRequest, LLMResponse
from src.providers.realtime import (
    RealtimeEvent,
    RealtimeSession,
    RealtimeSessionConfig,
    RealtimeVoiceProvider,
)
from src.providers.stt import STTProvider, STTRequest, Transcript, TranscriptSegment
from src.providers.tts import TTSProvider, TTSRequest, TTSResult, VoiceSpec


class StubLLMProvider(LLMProvider):
    """Echo balasan: teks pesan user terakhir, atau ``echo`` bila diisi."""

    name = "stub-llm"

    def __init__(self, echo: str | None = None) -> None:
        self.echo = echo

    def _reply(self, req: LLMRequest) -> str:
        if self.echo is not None:
            return self.echo
        for message in reversed(list(req.messages)):
            if message.role == "user" and message.content:
                return f"echo: {message.content}"
        return "echo: (kosong)"

    async def complete(self, req: LLMRequest) -> LLMResponse:
        text = self._reply(req)
        return LLMResponse(
            text=text,
            provider=self.name,
            model=req.model or "stub-model",
            usage=Usage(input_tokens=sum(len((m.content or "").split()) for m in req.messages),
                        output_tokens=len(text.split())),
        )

    async def stream(self, req: LLMRequest) -> AsyncIterator[LLMDelta]:
        for word in self._reply(req).split():
            yield LLMDelta(text=f"{word} ")

    def capabilities(self) -> dict[str, bool]:
        return {"streaming": True, "tools": False, "json_mode": False,
                "vision": False, "reasoning": False}

    async def close(self) -> None:
        return None


class StubSTTProvider(STTProvider):
    """Transkrip tetap; tidak membaca isi audio."""

    name = "stub-stt"

    def __init__(self, text: str = "halo dari stub", language: str = "id") -> None:
        self.text = text
        self.language = language

    async def transcribe(self, req: STTRequest) -> Transcript:
        duration = req.audio.duration_s or 1.0
        return Transcript(
            text=self.text,
            language=req.language or self.language,
            segments=[TranscriptSegment(text=self.text, start_s=0.0, end_s=duration, confidence=1.0)],
            usage=Usage(audio_seconds=duration),
            provider=self.name,
        )

    async def stream(self, req: STTRequest) -> AsyncIterator[TranscriptSegment]:
        yield TranscriptSegment(text=self.text, confidence=1.0)

    def capabilities(self) -> dict[str, bool]:
        return {"streaming": True, "diarization": False, "language_detect": False,
                "word_timestamps": False}

    async def close(self) -> None:
        return None


def _wav_silence(seconds: float, sample_rate: int = 16_000) -> bytes:
    frames = max(1, int(seconds * sample_rate))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(struct.pack("<h", 0) * frames)
    return buffer.getvalue()


class StubTTSProvider(TTSProvider):
    """WAV senyap; panjang mengikuti jumlah karakter teks (minimal 0,2 dtk)."""

    name = "stub-tts"

    def __init__(self, voice_id: str = "stub-voice") -> None:
        self.voice_id = voice_id

    def _audio(self, req: TTSRequest) -> tuple[AudioClip, float]:
        seconds = max(0.2, len(req.text) / 50.0)
        data = _wav_silence(seconds, req.sample_rate or 16_000)
        return AudioClip(data=data, mime="audio/wav", sample_rate=req.sample_rate or 16_000,
                         duration_s=seconds), seconds

    async def synthesize(self, req: TTSRequest) -> TTSResult:
        audio, seconds = self._audio(req)
        return TTSResult(
            audio=audio,
            usage=Usage(audio_seconds=seconds, characters=len(req.text)),
            provider=self.name,
        )

    async def stream(self, req: TTSRequest) -> AsyncIterator[bytes]:
        yield self._audio(req)[0].data

    def voices(self) -> list[VoiceSpec]:
        return [VoiceSpec(id=self.voice_id, language="id")]

    def capabilities(self) -> dict[str, bool]:
        return {"streaming": True, "cloning": False, "styles": False,
                "multilingual": False, "ssml": False}

    async def close(self) -> None:
        return None


class StubRealtimeSession:
    """Sesi realtime in-memory: buffer audio/teks, event lewat queue."""

    def __init__(self, cfg: RealtimeSessionConfig) -> None:
        self.session_id = f"stub-{cfg.tenant_id}"
        self.cfg = cfg
        self.sent_audio: bytearray = bytearray()
        self.sent_text: list[str] = []
        self.tool_results: dict[str, dict] = {}
        self._events: asyncio.Queue[RealtimeEvent] = asyncio.Queue()
        self._closed = False

    async def send_audio(self, chunk: bytes) -> None:
        if self._closed:
            return
        self.sent_audio.extend(chunk)
        await self._events.put(RealtimeEvent(type="audio.in"))

    async def send_text(self, text: str) -> None:
        if self._closed:
            return
        self.sent_text.append(text)
        await self._events.put(RealtimeEvent(type="transcript.out", text=text))

    async def send_tool_result(self, call_id: str, result: dict) -> None:
        if self._closed:
            return
        self.tool_results[call_id] = result
        await self._events.put(RealtimeEvent(type="tool.result", tool_call_id=call_id))

    async def events(self) -> AsyncIterator[RealtimeEvent]:
        yield RealtimeEvent(type="session.ready", detail=self.session_id)
        while True:
            event = await self._events.get()
            yield event
            if event.type == "closed":
                return

    async def close(self, reason: str = "done") -> None:
        if self._closed:
            return
        self._closed = True
        await self._events.put(RealtimeEvent(type="closed", detail=reason))


class StubRealtimeVoiceProvider(RealtimeVoiceProvider):
    """Provider realtime stub untuk test kontrak dan CI."""

    name = "stub-realtime"

    async def open_session(self, cfg: RealtimeSessionConfig) -> RealtimeSession:
        return StubRealtimeSession(cfg)

    def capabilities(self) -> dict[str, bool]:
        return {"full_duplex": False, "barge_in": False, "tool_calling": False,
                "video": False, "sip": False}

    async def close(self) -> None:
        return None


__all__ = [
    "StubLLMProvider",
    "StubRealtimeSession",
    "StubRealtimeVoiceProvider",
    "StubSTTProvider",
    "StubTTSProvider",
]

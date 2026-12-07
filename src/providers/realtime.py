"""Kontrak provider suara realtime (persiapan v1.1; menggantikan seam ElevenLabs)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from src.contracts.d24 import MediaRef

RealtimeEventType = Literal[
    "session.ready",
    "audio.in",
    "audio.out",
    "transcript.in",
    "transcript.out",
    "tool.call",
    "tool.result",
    "turn.end",
    "error",
    "closed",
]


class RealtimeSessionConfig(BaseModel):
    tenant_id: str
    channel: str  # "whatsapp_call" | "webchat" | "sip"
    language: str = "en"
    voice: str = ""
    model: str = ""
    system_prompt: str = ""
    tools: list[dict] = Field(default_factory=list)
    turn_detection: Literal["server_vad", "manual"] = "server_vad"
    sample_rate_in: int = 16_000
    sample_rate_out: int = 24_000
    max_duration_s: int = 600
    record_audio: bool = False  # privasi v1.7: default False


class RealtimeEvent(BaseModel):
    type: RealtimeEventType
    audio: bytes | None = None  # hanya untuk audio.in / audio.out
    text: str = ""
    tool_call_id: str | None = None
    tool_name: str = ""
    tool_args: dict = Field(default_factory=dict)
    media: tuple[MediaRef, ...] = ()
    detail: str = ""


@runtime_checkable
class RealtimeSession(Protocol):
    session_id: str

    async def send_audio(self, chunk: bytes) -> None: ...

    async def send_text(self, text: str) -> None: ...

    async def send_tool_result(self, call_id: str, result: dict) -> None: ...

    def events(self) -> AsyncIterator[RealtimeEvent]: ...

    async def close(self, reason: str = "done") -> None: ...


@runtime_checkable
class RealtimeVoiceProvider(Protocol):
    name: str

    async def open_session(self, cfg: RealtimeSessionConfig) -> RealtimeSession: ...

    def capabilities(self) -> dict[str, bool]:
        """Kunci: full_duplex, barge_in, tool_calling, video, sip."""
        ...

    async def close(self) -> None: ...


__all__ = [
    "RealtimeEvent",
    "RealtimeEventType",
    "RealtimeSession",
    "RealtimeSessionConfig",
    "RealtimeVoiceProvider",
]

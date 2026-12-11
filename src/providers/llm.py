"""Kontrak provider LLM (teks) — Pydantic + Protocol, tanpa implementasi vendor."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from src.providers.base import Usage

Role = Literal["system", "user", "assistant", "tool"]


class LLMToolSpec(BaseModel):
    """Subset schema fungsi OpenAI. Plugin yang mengisi, bukan kode core."""

    name: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    description: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)


class LLMToolCall(BaseModel):
    id: str = ""
    name: str = ""
    arguments: dict[str, Any] = Field(default_factory=dict)


class LLMMessage(BaseModel):
    role: Role
    content: str | None = None
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[LLMToolCall] = Field(default_factory=list)


class LLMRequest(BaseModel):
    messages: Sequence[LLMMessage]
    model: str | None = None  # None = pakai default adapter
    temperature: float = 0.3
    max_tokens: int = 256
    tools: Sequence[LLMToolSpec] = ()
    tool_choice: Literal["auto", "none", "required"] = "auto"
    response_format: Literal["text", "json"] = "text"
    # None = pakai budget adapter (`LLM_READ_TIMEOUT_S`); nilai eksplisit
    # menimpa per request. Dulu default 8.0 membuat `complete()` mengabaikan
    # env, jadi model lokal yang lambat selalu timeout walau env dinaikkan.
    timeout_s: float | None = None
    stop: Sequence[str] = ()


class LLMDelta(BaseModel):
    """Satu potongan stream. ``text`` atau ``tool_call``, tidak keduanya."""

    text: str = ""
    tool_call: LLMToolCall | None = None
    reasoning: str = ""  # isi </think> untuk filter thinking
    finish_reason: Literal["stop", "length", "tool_calls", "content_filter"] | None = None


class LLMResponse(BaseModel):
    text: str = ""
    tool_calls: list[LLMToolCall] = Field(default_factory=list)
    finish_reason: str = "stop"
    usage: Usage = Field(default_factory=Usage)
    provider: str = ""
    model: str = ""


@runtime_checkable
class LLMProvider(Protocol):
    """Adapter teks. Wajib lolos ``capabilities()`` self-check saat boot."""

    name: str

    async def complete(self, req: LLMRequest) -> LLMResponse:
        """Non-streaming. Tidak boleh mengembalikan teks parsial saat gagal."""
        ...

    def stream(self, req: LLMRequest) -> AsyncIterator[LLMDelta]:
        """Streaming token. Wajib menutup generator saat dibatalkan (barge-in)."""
        ...

    def capabilities(self) -> dict[str, bool]:
        """Kunci: streaming, tools, json_mode, vision, reasoning."""
        ...

    async def close(self) -> None: ...


__all__ = [
    "LLMDelta",
    "LLMMessage",
    "LLMProvider",
    "LLMRequest",
    "LLMResponse",
    "LLMToolCall",
    "LLMToolSpec",
    "Role",
]

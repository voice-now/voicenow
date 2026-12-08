"""Qwen realtime adapter (DashScope ``/api-ws/v1/realtime``) for ``RealtimeVoiceProvider``.

Protocol observed on the private demo probe (7 Dec 2026), kept here in the
tenant path so the demo module is not imported at runtime:

* ``qwen-audio-3.x-realtime-*`` → FLAT session fields, ``smart_turn_v2``.
* ``qwen3.x-omni-*-realtime`` (rollback) → NESTED ``audio`` structure, ``semantic_vad``.
* Handshake ``session.created`` → ``session.update`` → ``session.updated``.
* Server VAD commits turns; ``input_audio_buffer.commit`` is never sent.

The ``session.update`` builder is intentionally duplicated rather than imported
from the demo module: demo code must not run on tenant sessions.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import uuid
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, replace
from typing import Any

from src.providers.base import (
    ProviderAuthError,
    ProviderError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUnsupported,
)
from src.providers.qwen_tts import WSConnect, connect_ws, default_ws_connect
from src.providers.realtime import RealtimeEvent, RealtimeSessionConfig

DEFAULT_MODEL = "qwen-audio-3.1-realtime-flash"
DEFAULT_URL = "wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime"
DEFAULT_VOICE = "longanlingxin_v3.1"
INPUT_SAMPLE_RATE = 16_000
OUTPUT_SAMPLE_RATE = 24_000


def is_audio_realtime(model: str) -> bool:
    """True for Qwen-Audio Realtime 3.x (flat protocol); False = Omni (nested)."""
    value = str(model or "").strip().lower()
    return value.startswith("qwen-audio-") and "realtime" in value


def session_update(
    model: str,
    *,
    voice: str,
    instructions: str = "",
    tools: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]] = (),
    language: str | None = None,
) -> dict[str, Any]:
    """``session.update`` payload per model family (parity with the demo probe)."""
    if is_audio_realtime(model):
        session: dict[str, Any] = {
            "modalities": ["text", "audio"],
            "instructions": instructions,
            "voice": voice,
            "turn_detection": {"type": "smart_turn_v2"},
            "input_audio_format": "pcm",
            "output_audio_format": "pcm",
        }
        if language:
            session["input_audio_transcription"] = {"language": language}
            session["output_audio"] = {"language": language}
    else:
        session = {
            "modalities": ["text", "audio"],
            "instructions": instructions,
            "turn_detection": {"type": "semantic_vad"},
            "audio": {
                "input": {
                    "format": {
                        "type": "pcm",
                        "sample_rate": INPUT_SAMPLE_RATE,
                        "sample_format": "s16le",
                        "channels": 1,
                        "packing": "interleaved",
                        "channel_layout": "mono",
                    }
                },
                "output": {
                    "voice": voice,
                    "format": {"type": "pcm", "sample_rate": OUTPUT_SAMPLE_RATE},
                },
            },
        }
    if tools:
        session["tools"] = [dict(tool) for tool in tools]
    return {"type": "session.update", "session": session}


@dataclass(frozen=True, slots=True)
class QwenRealtimeConfig:
    api_key: str
    url: str = DEFAULT_URL
    model: str = DEFAULT_MODEL
    voice: str = DEFAULT_VOICE
    ready_timeout_s: float = 12.0

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> QwenRealtimeConfig:
        source = os.environ if environ is None else environ
        key = (source.get("OMNI_API_KEY") or source.get("DASHSCOPE_API_KEY") or "").strip()
        if not key:
            raise ProviderNotConfigured("OMNI_API_KEY/DASHSCOPE_API_KEY required for Qwen realtime")
        return cls(
            api_key=key,
            url=(source.get("QWEN_REALTIME_URL") or DEFAULT_URL).strip().rstrip("/"),
            model=(source.get("QWEN_REALTIME_MODEL") or DEFAULT_MODEL).strip(),
        )


def _parse(raw: Any) -> dict[str, Any]:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _error_of(event: Mapping[str, Any]) -> ProviderError:
    err = event.get("error") or {}
    code = str(err.get("code") or "qwen_error")
    lowered = code.lower()
    if "apikey" in lowered or "accessdenied" in lowered or "unauthorized" in lowered:
        return ProviderAuthError(f"Qwen realtime rejected: {code}")
    if "throttl" in lowered or "ratelimit" in lowered:
        return ProviderRateLimited(f"Qwen realtime rate limited: {code}")
    return ProviderError(f"Qwen realtime rejected the session: {code}")


def _function_call(event: Mapping[str, Any]) -> tuple[str, str, Any] | None:
    """``(call_id, name, arguments)`` from either function-call event shape."""
    kind = event.get("type")
    if kind == "response.function_call_arguments.done":
        item: Mapping[str, Any] = event
    elif kind == "response.output_item.done":
        item = event.get("item") or {}
        if item.get("type") != "function_call":
            return None
    else:
        return None
    call_id, name = str(item.get("call_id") or ""), str(item.get("name") or "")
    if not call_id or not name:
        return None
    return call_id, name, item.get("arguments")


class QwenRealtimeSession:
    """One WS connection that has completed the handshake."""

    def __init__(self, ws: Any, *, session_id: str, model: str) -> None:
        self.session_id = session_id
        self.model = model
        self._ws = ws
        self._closed = False
        self._close_reason = "closed"
        self._seen_calls: set[str] = set()

    async def _send(self, payload: Mapping[str, Any]) -> None:
        if not self._closed:
            await self._ws.send(json.dumps(payload, ensure_ascii=False))

    async def send_audio(self, chunk: bytes) -> None:
        """PCM16 mono 16 kHz; server VAD decides the end of the turn."""
        if chunk:
            await self._send({
                "type": "input_audio_buffer.append",
                "audio": base64.b64encode(chunk).decode("ascii"),
            })

    async def send_text(self, text: str) -> None:
        """Send a user text turn and request a response (also seeds a 3.1 greeting)."""
        await self._send({
            "type": "conversation.item.create",
            "item": {"type": "message", "role": "user",
                     "content": [{"type": "input_text", "text": text}]},
        })
        await self._send({"type": "response.create"})

    async def send_tool_result(self, call_id: str, result: dict) -> None:
        await self._send({
            "type": "conversation.item.create",
            "item": {"type": "function_call_output", "call_id": call_id,
                     "output": json.dumps(result, ensure_ascii=False)},
        })
        await self._send({"type": "response.create"})

    def _map(self, event: Mapping[str, Any]) -> RealtimeEvent | None:
        kind = event.get("type")
        if kind == "response.audio.delta":
            try:
                audio = base64.b64decode(str(event.get("delta") or ""))
            except ValueError:
                return RealtimeEvent(type="error", detail="bad_audio_delta")
            return RealtimeEvent(type="audio.out", audio=audio) if audio else None
        if kind == "response.audio_transcript.done":
            return RealtimeEvent(type="transcript.out", text=str(event.get("transcript") or ""))
        if kind == "conversation.item.input_audio_transcription.completed":
            return RealtimeEvent(type="transcript.in", text=str(event.get("transcript") or ""))
        if kind == "input_audio_buffer.speech_started":
            # Barge-in signal: the 3.1 model cancels its own response; the consumer stops playback.
            return RealtimeEvent(type="audio.in", detail="speech_started")
        if kind == "response.done":
            status = str((event.get("response") or {}).get("status") or "completed")
            return RealtimeEvent(type="turn.end", detail=status)
        if kind == "error":
            err = event.get("error") or {}
            detail = f"{err.get('code') or 'error'}: {err.get('message') or ''}".strip(": ")
            return RealtimeEvent(type="error", detail=detail[:200])
        call = _function_call(event)
        if call is not None and call[0] not in self._seen_calls:
            # Two events (arguments.done + output_item.done) describe one call → dedupe.
            call_id, name, raw = call
            self._seen_calls.add(call_id)
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except ValueError:
                args = {}
            return RealtimeEvent(type="tool.call", tool_call_id=call_id, tool_name=name,
                                 tool_args=args if isinstance(args, dict) else {})
        return None  # transcript deltas and other events: not mapped

    async def events(self) -> AsyncIterator[RealtimeEvent]:
        yield RealtimeEvent(type="session.ready", detail=self.session_id)
        while not self._closed:
            try:
                raw = await self._ws.recv()
            except Exception as exc:
                if not self._closed:
                    yield RealtimeEvent(type="error", detail=f"stream_closed: {type(exc).__name__}")
                break
            mapped = self._map(_parse(raw))
            if mapped is not None:
                yield mapped
        yield RealtimeEvent(type="closed", detail=self._close_reason)

    async def close(self, reason: str = "done") -> None:
        if self._closed:
            return
        self._closed = True
        self._close_reason = reason
        try:
            await self._ws.close()
        except Exception:
            pass


class QwenRealtimeProvider:
    """``RealtimeVoiceProvider`` implementation for Qwen."""

    name = "qwen_realtime"

    def __init__(
        self, config: QwenRealtimeConfig | None = None, *, ws_connect: WSConnect | None = None
    ) -> None:
        self.config = config or QwenRealtimeConfig.from_env()
        self._ws_connect = ws_connect or default_ws_connect

    def with_model(self, model: str) -> QwenRealtimeProvider:
        return QwenRealtimeProvider(replace(self.config, model=model), ws_connect=self._ws_connect)

    async def open_session(self, cfg: RealtimeSessionConfig) -> QwenRealtimeSession:
        if cfg.turn_detection == "manual":
            # TODO(verify): null turn_detection has not been probed; server VAD is the only proven path.
            raise ProviderUnsupported("Qwen realtime only supports server VAD")
        model = cfg.model or self.config.model
        ws = await connect_ws(
            self._ws_connect,
            f"{self.config.url}?model={model}",
            {"Authorization": f"Bearer {self.config.api_key}"},
            "Qwen realtime",
        )
        try:
            created = await self._recv_until(ws, "session.created")
            await ws.send(json.dumps(session_update(
                model,
                voice=cfg.voice or self.config.voice,
                instructions=cfg.system_prompt,
                tools=cfg.tools,
                language=cfg.language or None,
            ), ensure_ascii=False))
            await self._recv_until(ws, "session.updated")
        except BaseException:
            try:
                await ws.close()
            except Exception:
                pass
            raise
        session_id = str((created.get("session") or {}).get("id") or uuid.uuid4().hex)
        return QwenRealtimeSession(ws, session_id=session_id, model=model)

    async def _recv_until(self, ws: Any, wanted: str) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.config.ready_timeout_s
        while True:
            remaining = deadline - loop.time()
            try:
                if remaining <= 0:
                    raise TimeoutError
                raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
            except TimeoutError as exc:
                raise ProviderTimeout("Qwen realtime handshake did not complete") from exc
            except Exception as exc:
                raise ProviderUnavailable(
                    f"Qwen realtime disconnected during handshake: {type(exc).__name__}"
                ) from exc
            event = _parse(raw)
            if event.get("type") == "error":
                raise _error_of(event)
            if event.get("type") == wanted:
                return event

    def capabilities(self) -> dict[str, bool]:
        return {"full_duplex": True, "barge_in": True, "tool_calling": True,
                "video": False, "sip": False}

    async def close(self) -> None:
        return None


__all__ = [
    "DEFAULT_MODEL",
    "QwenRealtimeConfig",
    "QwenRealtimeProvider",
    "QwenRealtimeSession",
    "is_audio_realtime",
    "session_update",
]

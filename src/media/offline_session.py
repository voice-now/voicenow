"""Private offline media-session harness.

This module is intentionally not imported by any HTTP route, adapter factory or
runtime registry. It exists so tests can exercise the existing provider
contracts with synthetic, in-process input and output:

* ``realtime`` opens an existing :class:`RealtimeVoiceProvider` session, writes
  bounded input frames, and returns the emitted PCM bytes.
* ``cascade`` feeds a synthetic completed utterance through the existing
  ``run_turn`` seam, which resolves the normal STT, LLM and TTS providers.
  It fails when no outbound audio is produced; it never switches to realtime.

There is no listener, socket, Meta call, provider download, SDP/WebRTC
transport, database write or audio persistence here. A successful test run is
a fixture contract, not a shipped live-call capability.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from src.contracts.d24 import ChannelInboundEvent, MediaRef
from src.pipeline.turn import run_turn
from src.providers.base import AudioClip
from src.providers.realtime import (
    RealtimeEvent,
    RealtimeSession,
    RealtimeSessionConfig,
    RealtimeVoiceProvider,
)
from src.providers.registry import ProviderRegistry
from src.providers.tts import TTS_MIME

MODES = frozenset({"realtime", "cascade"})

MAX_TIMEOUT_S = 30.0
MAX_FRAME_BYTES = 16_384
MAX_BUFFER_BYTES = 4_000_000


class OfflineMediaError(RuntimeError):
    """A bounded, non-secret offline-session failure."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True, slots=True)
class OfflineMediaRequest:
    """Explicit one-shot mode selection and bounded synthetic input."""

    mode: str
    tenant_id: str
    session_id: str
    input_audio: AudioClip
    system_prompt: str = ""
    language: str = "en"
    voice: str = ""
    model: str = ""
    timeout_s: float = 5.0
    max_frame_bytes: int = 4_096
    max_buffer_bytes: int = 1_000_000


@dataclass(frozen=True, slots=True)
class OfflineMediaResult:
    """In-memory result; audio bytes are never persisted by this module."""

    mode: str
    tenant_id: str
    session_id: str
    audio: AudioClip
    text: str = ""
    transcript: str | None = None


def _validate(request: OfflineMediaRequest) -> tuple[str, bytes]:
    mode = request.mode if isinstance(request.mode, str) else ""
    if not mode.strip():
        raise OfflineMediaError("mode_required")
    if mode not in MODES:
        raise OfflineMediaError("mode_unknown")
    if not isinstance(request.tenant_id, str) or not request.tenant_id.strip():
        raise OfflineMediaError("invalid_request")
    if not isinstance(request.session_id, str) or not request.session_id.strip():
        raise OfflineMediaError("invalid_request")
    audio = request.input_audio
    if not isinstance(audio, AudioClip) or not isinstance(audio.data, (bytes, bytearray)):
        raise OfflineMediaError("invalid_request")
    data = bytes(audio.data)
    if not data:
        raise OfflineMediaError("invalid_request")
    if not isinstance(request.timeout_s, (int, float)) or not (
        0 < request.timeout_s <= MAX_TIMEOUT_S
    ):
        raise OfflineMediaError("invalid_request")
    if not isinstance(request.max_frame_bytes, int) or isinstance(
        request.max_frame_bytes, bool
    ):
        raise OfflineMediaError("invalid_request")
    if not isinstance(request.max_buffer_bytes, int) or isinstance(
        request.max_buffer_bytes, bool
    ):
        raise OfflineMediaError("invalid_request")
    if (
        request.max_frame_bytes <= 0
        or request.max_frame_bytes > MAX_FRAME_BYTES
        or request.max_buffer_bytes <= 0
        or request.max_buffer_bytes > MAX_BUFFER_BYTES
        or request.max_frame_bytes > request.max_buffer_bytes
    ):
        raise OfflineMediaError("invalid_request")
    if len(data) > request.max_buffer_bytes:
        raise OfflineMediaError("input_too_large")
    return mode, data


def _frames(data: bytes, size: int) -> Iterator[bytes]:
    for offset in range(0, len(data), size):
        yield data[offset : offset + size]


async def _close_session(session: RealtimeSession, reason: str) -> None:
    """Bound cleanup and never let a close failure hide the original result."""
    try:
        async with asyncio.timeout(1.0):
            await session.close(reason)
    except BaseException:
        # Cancellation/close failure is cleanup only; the primary outcome stays.
        pass


async def _run_realtime(
    request: OfflineMediaRequest,
    data: bytes,
    provider: RealtimeVoiceProvider | None,
) -> OfflineMediaResult:
    if provider is None or not callable(getattr(provider, "open_session", None)):
        raise OfflineMediaError("realtime_provider_missing")
    cfg = RealtimeSessionConfig(
        tenant_id=request.tenant_id,
        channel="webchat",
        language=request.language,
        voice=request.voice,
        model=request.model,
        system_prompt=request.system_prompt,
        turn_detection="manual",
        sample_rate_in=16_000,
        sample_rate_out=24_000,
        max_duration_s=max(1, min(600, int(request.timeout_s))),
        record_audio=False,
    )
    session: RealtimeSession | None = None
    close_reason = "done"
    output = bytearray()
    text = ""
    try:
        async with asyncio.timeout(request.timeout_s):
            try:
                session = await provider.open_session(cfg)
            except Exception:
                close_reason = "error"
                raise OfflineMediaError("realtime_provider_failed") from None
            if not all(
                callable(getattr(session, name, None))
                for name in ("send_audio", "events", "close")
            ):
                close_reason = "error"
                raise OfflineMediaError("realtime_session_invalid")
            events = session.events()
            if not hasattr(events, "__aiter__"):
                close_reason = "error"
                raise OfflineMediaError("realtime_session_invalid")
            for frame in _frames(data, request.max_frame_bytes):
                await session.send_audio(frame)
            async for event in events:
                if not isinstance(event, RealtimeEvent):
                    continue
                if event.type == "audio.out" and event.audio:
                    if len(output) + len(event.audio) > request.max_buffer_bytes:
                        close_reason = "error"
                        raise OfflineMediaError("output_too_large")
                    output.extend(event.audio)
                elif event.type == "transcript.out" and event.text:
                    text = event.text
                elif event.type == "error":
                    close_reason = "error"
                    raise OfflineMediaError("realtime_failed")
                elif event.type in ("turn.end", "closed"):
                    break
            if not output:
                close_reason = "error"
                raise OfflineMediaError("realtime_no_audio")
    except TimeoutError:
        close_reason = "timeout"
        raise OfflineMediaError("timeout") from None
    except asyncio.CancelledError:
        close_reason = "cancelled"
        raise
    except OfflineMediaError:
        if close_reason == "done":
            close_reason = "error"
        raise
    except Exception:
        close_reason = "error"
        raise OfflineMediaError("realtime_failed") from None
    finally:
        if session is not None:
            await _close_session(session, close_reason)
    return OfflineMediaResult(
        mode="realtime",
        tenant_id=request.tenant_id,
        session_id=request.session_id,
        audio=AudioClip(
            data=bytes(output),
            mime=TTS_MIME["pcm"],
            sample_rate=cfg.sample_rate_out,
            duration_s=len(output) / (2 * cfg.sample_rate_out),
        ),
        text=text,
    )


async def _run_cascade(
    request: OfflineMediaRequest,
    data: bytes,
    registry: ProviderRegistry | None,
) -> OfflineMediaResult:
    if registry is None:
        raise OfflineMediaError("cascade_registry_missing")
    event = ChannelInboundEvent(
        channel="webchat",
        tenant_id=request.tenant_id,
        event_id=f"offline:{request.session_id}",
        kind="message",
        sender="offline",
        recipient="offline",
        occurred_at=datetime.now(UTC),
        text=None,
        media=(MediaRef(kind="audio", mime_type=request.input_audio.mime),),
    )
    try:
        async with asyncio.timeout(request.timeout_s):
            result = await run_turn(
                request.tenant_id,
                event,
                registry=registry,
                system_prompt=request.system_prompt,
                reply_with_voice=True,
                media_bytes=data,
            )
    except TimeoutError:
        raise OfflineMediaError("timeout") from None
    except asyncio.CancelledError:
        raise
    except Exception:
        raise OfflineMediaError("cascade_failed") from None
    if not result.ok:
        raise OfflineMediaError("cascade_failed", result.reason)
    if result.audio is None or not result.audio.data:
        # run_turn intentionally fail-softs TTS; the call wrapper must not.
        raise OfflineMediaError("cascade_no_audio")
    if len(result.audio.data) > request.max_buffer_bytes:
        raise OfflineMediaError("output_too_large")
    return OfflineMediaResult(
        mode="cascade",
        tenant_id=request.tenant_id,
        session_id=request.session_id,
        audio=result.audio,
        text=result.text,
        transcript=result.transcript,
    )


async def run_offline_media_session(
    request: OfflineMediaRequest,
    *,
    registry: ProviderRegistry | None = None,
    realtime_provider: RealtimeVoiceProvider | None = None,
) -> OfflineMediaResult:
    """Run exactly the selected mode once; never cross-route on failure."""
    mode, data = _validate(request)
    if mode == "realtime":
        return await _run_realtime(request, data, realtime_provider)
    return await _run_cascade(request, data, registry)


__all__ = [
    "MODES",
    "OfflineMediaError",
    "OfflineMediaRequest",
    "OfflineMediaResult",
    "run_offline_media_session",
]

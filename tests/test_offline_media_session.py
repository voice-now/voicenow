"""Offline media-session harness fixtures.

No sockets, HTTP, Meta, provider adapters or database. Realtime uses an
in-memory fake session that receives input bytes and emits PCM output; cascade
uses the real run_turn seam with the existing stub STT/LLM/TTS providers.
"""

from __future__ import annotations

import asyncio
import socket
from pathlib import Path

import pytest

from src.media.offline_session import (
    OfflineMediaError,
    OfflineMediaRequest,
    run_offline_media_session,
)
from src.providers.base import AudioClip, ProviderUnavailable
from src.providers.registry import ProviderRegistry
from src.providers.realtime import (
    RealtimeEvent,
    RealtimeSessionConfig,
    RealtimeVoiceProvider,
)
from src.providers.stub import StubLLMProvider, StubSTTProvider, StubTTSProvider

TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "22222222-2222-2222-2222-222222222222"
SESSION = "offline-session-1"


def _request(**overrides) -> OfflineMediaRequest:
    values = {
        "mode": "realtime",
        "tenant_id": TENANT,
        "session_id": SESSION,
        "input_audio": AudioClip(data=b"abcdefgh", mime="audio/pcm", sample_rate=16_000),
        "timeout_s": 1.0,
        "max_frame_bytes": 4,
        "max_buffer_bytes": 1024,
    }
    values.update(overrides)
    return OfflineMediaRequest(**values)


class RecordingSession:
    def __init__(
        self,
        cfg: RealtimeSessionConfig,
        *,
        output: bytes = b"PCMOUT",
        emit_audio: bool = True,
        hang: bool = False,
        fail_send: bool = False,
    ) -> None:
        self.cfg = cfg
        self.session_id = f"{cfg.tenant_id}:session"
        self.output = output
        self.emit_audio = emit_audio
        self.hang = hang
        self.fail_send = fail_send
        self.received = bytearray()
        self.frames: list[bytes] = []
        self.closed: str | None = None
        self._sent = False

    async def send_audio(self, chunk: bytes) -> None:
        if self.fail_send:
            raise RuntimeError("designated realtime failure")
        self.frames.append(chunk)
        self.received.extend(chunk)
        self._sent = True

    async def send_text(self, text: str) -> None:
        return None

    async def send_tool_result(self, call_id: str, result: dict) -> None:
        return None

    async def events(self):
        yield RealtimeEvent(type="session.ready")
        while not self._sent:
            await asyncio.sleep(0)
        if self.emit_audio:
            yield RealtimeEvent(type="audio.out", audio=self.output)
        if self.hang:
            await asyncio.Event().wait()
        yield RealtimeEvent(type="turn.end")

    async def close(self, reason: str = "done") -> None:
        self.closed = reason


class RecordingRealtimeProvider(RealtimeVoiceProvider):
    name = "recording-realtime"

    def __init__(
        self,
        *,
        output: bytes = b"PCMOUT",
        emit_audio: bool = True,
        hang: bool = False,
        fail_send: bool = False,
        open_error: bool = False,
    ) -> None:
        self.output = output
        self.emit_audio = emit_audio
        self.hang = hang
        self.fail_send = fail_send
        self.open_error = open_error
        self.sessions: list[RecordingSession] = []

    async def open_session(self, cfg: RealtimeSessionConfig) -> RecordingSession:
        if self.open_error:
            raise RuntimeError("designated provider open failure")
        session = RecordingSession(
            cfg,
            output=self.output,
            emit_audio=self.emit_audio,
            hang=self.hang,
            fail_send=self.fail_send,
        )
        self.sessions.append(session)
        return session

    def capabilities(self) -> dict[str, bool]:
        return {"full_duplex": True, "barge_in": True, "tool_calling": False, "video": False, "sip": False}

    async def close(self) -> None:
        return None


class CountingSTT(StubSTTProvider):
    def __init__(self, calls: list[str]) -> None:
        super().__init__(text="synthetic utterance")
        self.calls = calls

    async def transcribe(self, req):
        self.calls.append("stt")
        return await super().transcribe(req)


class CountingLLM(StubLLMProvider):
    def __init__(self, calls: list[str]) -> None:
        super().__init__(echo="synthetic reply")
        self.calls = calls

    async def complete(self, req):
        self.calls.append("llm")
        return await super().complete(req)


class CountingTTS(StubTTSProvider):
    def __init__(self, calls: list[str]) -> None:
        super().__init__()
        self.calls = calls

    async def synthesize(self, req):
        self.calls.append("tts")
        return await super().synthesize(req)


class FailingSTT(CountingSTT):
    async def transcribe(self, req):
        self.calls.append("stt")
        raise ProviderUnavailable("synthetic stt failure")


class FailingTTS(CountingTTS):
    async def synthesize(self, req):
        self.calls.append("tts")
        raise ProviderUnavailable("synthetic tts failure")


class HangingSTT(CountingSTT):
    async def transcribe(self, req):
        self.calls.append("stt")
        await asyncio.Event().wait()


def _cascade_registry(calls: list[str], *, fail_stt: bool = False, fail_tts: bool = False):
    registry = ProviderRegistry(environ={})
    registry.bind("stt", FailingSTT(calls) if fail_stt else CountingSTT(calls))
    registry.bind("llm", CountingLLM(calls))
    registry.bind("tts", FailingTTS(calls) if fail_tts else CountingTTS(calls))
    return registry


def test_realtime_receives_input_bytes_and_returns_output_audio():
    provider = RecordingRealtimeProvider(output=b"PCM-OUT")
    result = asyncio.run(
        run_offline_media_session(
            _request(mode="realtime"),
            realtime_provider=provider,
        )
    )
    assert result.mode == "realtime"
    assert result.tenant_id == TENANT
    assert result.session_id == SESSION
    assert result.audio.data == b"PCM-OUT"
    assert result.audio.mime == "audio/pcm"
    assert provider.sessions[0].received == b"abcdefgh"
    assert provider.sessions[0].frames == [b"abcd", b"efgh"]
    assert provider.sessions[0].cfg.tenant_id == TENANT
    assert provider.sessions[0].closed == "done"


def test_cascade_uses_run_turn_and_returns_outbound_audio():
    calls: list[str] = []
    result = asyncio.run(
        run_offline_media_session(
            _request(mode="cascade", max_frame_bytes=8, max_buffer_bytes=100_000),
            registry=_cascade_registry(calls),
        )
    )
    assert calls == ["stt", "llm", "tts"]
    assert result.mode == "cascade"
    assert result.tenant_id == TENANT
    assert result.session_id == SESSION
    assert result.text == "synthetic reply"
    assert result.transcript == "synthetic utterance"
    assert result.audio is not None
    assert result.audio.data.startswith(b"RIFF")
    assert result.audio.mime == "audio/wav"
    assert len(result.audio.data) > 0


def test_missing_and_unknown_modes_fail_before_routing():
    provider = RecordingRealtimeProvider()
    for mode, code in (("", "mode_required"), ("hybrid", "mode_unknown")):
        with pytest.raises(OfflineMediaError) as excinfo:
            asyncio.run(
                run_offline_media_session(
                    _request(mode=mode),
                    registry=_cascade_registry([]),
                    realtime_provider=provider,
                )
            )
        assert excinfo.value.code == code
    assert provider.sessions == []


def test_mode_dependency_is_explicit_and_never_cross_routes():
    calls: list[str] = []
    with pytest.raises(OfflineMediaError) as realtime_missing:
        asyncio.run(
            run_offline_media_session(
                _request(mode="realtime"),
                registry=_cascade_registry(calls),
            )
        )
    assert realtime_missing.value.code == "realtime_provider_missing"
    assert calls == []

    provider = RecordingRealtimeProvider()
    with pytest.raises(OfflineMediaError) as cascade_missing:
        asyncio.run(
            run_offline_media_session(
                _request(mode="cascade"),
                realtime_provider=provider,
            )
        )
    assert cascade_missing.value.code == "cascade_registry_missing"
    assert provider.sessions == []


def test_designated_realtime_failure_does_not_fall_back_to_cascade():
    calls: list[str] = []
    provider = RecordingRealtimeProvider(open_error=True)
    with pytest.raises(OfflineMediaError) as excinfo:
        asyncio.run(
            run_offline_media_session(
                _request(mode="realtime"),
                registry=_cascade_registry(calls),
                realtime_provider=provider,
            )
        )
    assert excinfo.value.code == "realtime_provider_failed"
    assert calls == []


def test_realtime_send_failure_closes_session_without_fallback():
    provider = RecordingRealtimeProvider(fail_send=True)
    with pytest.raises(OfflineMediaError) as excinfo:
        asyncio.run(
            run_offline_media_session(
                _request(mode="realtime"),
                realtime_provider=provider,
            )
        )
    assert excinfo.value.code == "realtime_failed"
    assert provider.sessions[0].closed == "error"


def test_realtime_no_audio_fails_closed_and_closes():
    provider = RecordingRealtimeProvider(emit_audio=False)
    with pytest.raises(OfflineMediaError) as excinfo:
        asyncio.run(
            run_offline_media_session(
                _request(mode="realtime"),
                realtime_provider=provider,
            )
        )
    assert excinfo.value.code == "realtime_no_audio"
    assert provider.sessions[0].closed == "error"


def test_cascade_tts_failure_fails_closed_without_cross_mode_routing():
    calls: list[str] = []
    provider = RecordingRealtimeProvider()
    with pytest.raises(OfflineMediaError) as excinfo:
        asyncio.run(
            run_offline_media_session(
                _request(mode="cascade"),
                registry=_cascade_registry(calls, fail_tts=True),
                realtime_provider=provider,
            )
        )
    assert excinfo.value.code == "cascade_no_audio"
    assert calls == ["stt", "llm", "tts"]
    assert provider.sessions == []


def test_cascade_designated_stt_failure_is_typed():
    calls: list[str] = []
    with pytest.raises(OfflineMediaError) as excinfo:
        asyncio.run(
            run_offline_media_session(
                _request(mode="cascade"),
                registry=_cascade_registry(calls, fail_stt=True),
            )
        )
    assert excinfo.value.code == "cascade_failed"
    assert calls == ["stt"]


def test_cascade_timeout_is_bounded_and_no_network(monkeypatch):
    calls: list[str] = []
    registry = ProviderRegistry(environ={})
    registry.bind("stt", HangingSTT(calls))
    registry.bind("llm", CountingLLM(calls))
    registry.bind("tts", CountingTTS(calls))

    def _no_network(*args, **kwargs):
        raise AssertionError("offline cascade must not use the network")

    monkeypatch.setattr(socket, "create_connection", _no_network)
    monkeypatch.setattr(socket.socket, "connect", _no_network)
    with pytest.raises(OfflineMediaError) as excinfo:
        asyncio.run(
            run_offline_media_session(
                _request(mode="cascade", timeout_s=0.01, max_buffer_bytes=100_000),
                registry=registry,
            )
        )
    assert excinfo.value.code == "timeout"
    assert calls == ["stt"]


def test_cascade_output_buffer_is_bounded():
    calls: list[str] = []
    with pytest.raises(OfflineMediaError) as excinfo:
        asyncio.run(
            run_offline_media_session(
                _request(mode="cascade", max_buffer_bytes=128),
                registry=_cascade_registry(calls),
            )
        )
    assert excinfo.value.code == "output_too_large"


def test_cascade_does_not_write_audio_to_disk(monkeypatch):
    def _no_write(*args, **kwargs):
        raise AssertionError("offline audio must stay in memory")

    monkeypatch.setattr(Path, "write_bytes", _no_write)
    monkeypatch.setattr(Path, "write_text", _no_write)
    result = asyncio.run(
        run_offline_media_session(
            _request(mode="cascade", max_buffer_bytes=100_000),
            registry=_cascade_registry([]),
        )
    )
    assert result.audio.data.startswith(b"RIFF")


def test_frame_and_buffer_bounds_are_enforced():
    provider = RecordingRealtimeProvider(output=b"x" * 8)
    with pytest.raises(OfflineMediaError) as too_large:
        asyncio.run(
                run_offline_media_session(
                    _request(
                        mode="realtime",
                        input_audio=AudioClip(data=b"x" * 32, mime="audio/pcm"),
                        max_buffer_bytes=16,
                    ),
                realtime_provider=provider,
            )
        )
    assert too_large.value.code == "input_too_large"
    assert provider.sessions == []

    output_provider = RecordingRealtimeProvider(output=b"x" * 8)
    with pytest.raises(OfflineMediaError) as output_too_large:
        asyncio.run(
            run_offline_media_session(
                _request(
                    mode="realtime",
                    input_audio=AudioClip(data=b"xx", mime="audio/pcm"),
                    max_buffer_bytes=4,
                ),
                realtime_provider=output_provider,
            )
        )
    assert output_too_large.value.code == "output_too_large"
    assert output_provider.sessions[0].closed == "error"


def test_timeout_closes_session_and_uses_no_network_or_writes(monkeypatch):
    provider = RecordingRealtimeProvider(hang=True)

    def _no_network(*args, **kwargs):
        raise AssertionError("offline harness must not use the network")

    monkeypatch.setattr(socket, "create_connection", _no_network)
    monkeypatch.setattr(socket.socket, "connect", _no_network)
    monkeypatch.setattr(Path, "write_bytes", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("no audio writes")))

    with pytest.raises(OfflineMediaError) as excinfo:
        asyncio.run(
            run_offline_media_session(
                _request(mode="realtime", timeout_s=0.01),
                realtime_provider=provider,
            )
        )
    assert excinfo.value.code == "timeout"
    assert provider.sessions[0].closed == "timeout"


def test_cancellation_closes_session():
    provider = RecordingRealtimeProvider(hang=True)

    async def run() -> RecordingSession:
        task = asyncio.create_task(
            run_offline_media_session(
                _request(mode="realtime", timeout_s=5.0),
                realtime_provider=provider,
            )
        )
        while not provider.sessions:
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return provider.sessions[0]

    session = asyncio.run(run())
    assert session.closed == "cancelled"


def test_tenant_and_session_results_are_isolated():
    provider = RecordingRealtimeProvider(output=b"tenant-a")
    first = asyncio.run(
        run_offline_media_session(
            _request(mode="realtime", tenant_id=TENANT, session_id="session-a"),
            realtime_provider=provider,
        )
    )
    other_provider = RecordingRealtimeProvider(output=b"tenant-b")
    second = asyncio.run(
        run_offline_media_session(
            _request(mode="realtime", tenant_id=OTHER_TENANT, session_id="session-b"),
            realtime_provider=other_provider,
        )
    )
    assert (first.tenant_id, first.session_id, first.audio.data) == (
        TENANT,
        "session-a",
        b"tenant-a",
    )
    assert (second.tenant_id, second.session_id, second.audio.data) == (
        OTHER_TENANT,
        "session-b",
        b"tenant-b",
    )
    assert provider.sessions[0].cfg.tenant_id == TENANT
    assert other_provider.sessions[0].cfg.tenant_id == OTHER_TENANT


def test_harness_does_not_touch_http_or_provider_transports():
    """The module is private and has no route/registration side effects."""
    import src.media.offline_session as module

    source = Path(module.__file__).read_text()
    assert "httpx" not in source
    assert "urllib" not in source
    assert "unified_server" not in source
    assert "fetch_meta_media" not in source
    assert not hasattr(module, "router")

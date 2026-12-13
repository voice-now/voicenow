"""Private loopback transport fixtures: explicit mode, no cross-mode fallback."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from src.contracts.d24 import ChannelInboundEvent
from src.media.local_loopback import LoopbackCallTransport
from src.providers.base import AudioClip
from src.providers.registry import ProviderRegistry
from src.providers.realtime import RealtimeEvent, RealtimeSessionConfig, RealtimeVoiceProvider
from src.providers.stub import StubLLMProvider, StubSTTProvider, StubTTSProvider

TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "22222222-2222-2222-2222-222222222222"


def _event(tenant: str = TENANT) -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="webchat",
        tenant_id=tenant,
        event_id="local-call-1",
        kind="call_started",
        sender="fixture",
        recipient="fixture",
        occurred_at=datetime.now(UTC),
    )


def _input() -> AudioClip:
    return AudioClip(data=b"abcdefgh", mime="audio/pcm", sample_rate=16_000)


class _Session:
    def __init__(self, cfg: RealtimeSessionConfig) -> None:
        self.cfg = cfg
        self.received = bytearray()
        self.closed: str | None = None
        self._sent = False

    async def send_audio(self, chunk: bytes) -> None:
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
        yield RealtimeEvent(type="audio.out", audio=b"PCM-LOOP")
        yield RealtimeEvent(type="turn.end")

    async def close(self, reason: str = "done") -> None:
        self.closed = reason


class _Provider(RealtimeVoiceProvider):
    name = "loopback-realtime"

    def __init__(self) -> None:
        self.sessions: list[_Session] = []

    async def open_session(self, cfg: RealtimeSessionConfig) -> _Session:
        session = _Session(cfg)
        self.sessions.append(session)
        return session

    def capabilities(self) -> dict[str, bool]:
        return {"full_duplex": True, "barge_in": True, "tool_calling": False, "video": False, "sip": False}

    async def close(self) -> None:
        return None


def _cascade_registry() -> ProviderRegistry:
    registry = ProviderRegistry(environ={})
    registry.bind("stt", StubSTTProvider(text="fixture words"))
    registry.bind("llm", StubLLMProvider(echo="fixture reply"))
    registry.bind("tts", StubTTSProvider())
    return registry


def test_realtime_loopback_is_explicit_and_returns_audio():
    provider = _Provider()
    transport = LoopbackCallTransport(
        mode="realtime",
        input_audio=_input(),
        realtime_provider=provider,
    )
    assert transport.ready is True
    result = asyncio.run(transport.run(TENANT, _event()))
    assert result.ok is True
    assert result.mode == "realtime"
    assert result.audio is not None and result.audio.data == b"PCM-LOOP"
    assert provider.sessions[0].received == b"abcdefgh"
    assert provider.sessions[0].closed == "done"


def test_cascade_loopback_returns_outbound_audio():
    transport = LoopbackCallTransport(
        mode="cascade",
        input_audio=_input(),
        registry=_cascade_registry(),
        max_buffer_bytes=100_000,
    )
    assert transport.ready is True
    result = asyncio.run(transport.run(TENANT, _event()))
    assert result.ok is True
    assert result.mode == "cascade"
    assert result.audio is not None and result.audio.data.startswith(b"RIFF")
    assert result.text == "fixture reply"
    assert result.transcript == "fixture words"


def test_missing_or_unknown_mode_never_cross_routes():
    for mode in ("realtime", "cascade", "hybrid"):
        transport = LoopbackCallTransport(mode=mode, input_audio=_input())
        assert transport.ready is False
        result = asyncio.run(transport.run(TENANT, _event()))
        assert result.ok is False
        assert result.reason == ("mode_unknown" if mode == "hybrid" else "local_loopback_unavailable")
        assert result.audio is None


def test_tenant_mismatch_fails_before_running():
    provider = _Provider()
    transport = LoopbackCallTransport(
        mode="realtime",
        input_audio=_input(),
        realtime_provider=provider,
    )
    result = asyncio.run(transport.run(OTHER_TENANT, _event(TENANT)))
    assert result.ok is False
    assert result.reason == "tenant_mismatch"
    assert provider.sessions == []


def test_no_fallback_when_designated_realtime_provider_is_missing():
    transport = LoopbackCallTransport(mode="realtime", input_audio=_input())
    result = asyncio.run(transport.run(TENANT, _event()))
    assert result.ok is False
    assert result.reason == "local_loopback_unavailable"
    assert result.audio is None

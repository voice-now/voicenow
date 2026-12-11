"""Unit tests for the Qwen Realtime adapter — no network (fake ``ws_connect`` factory).

The protocol shape (flat Qwen-Audio 3.x vs nested Omni) is asserted directly;
the demo-module parity check from the private tree does not apply here because
this repository has no demo module.
"""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any

import pytest

from src.providers.base import (
    ProviderAuthError,
    ProviderError,
    ProviderNotConfigured,
    ProviderTimeout,
    ProviderUnsupported,
)
from src.providers.qwen_realtime import (
    DEFAULT_MODEL,
    QwenRealtimeConfig,
    QwenRealtimeProvider,
    session_update,
)
from src.providers.realtime import RealtimeSession, RealtimeSessionConfig, RealtimeVoiceProvider

OMNI = "qwen3.8-omni-flash-realtime"
TOOLS = ({"type": "function", "function": {"name": "preview_ticket", "parameters": {"type": "object"}}},)
CFG = QwenRealtimeConfig(api_key="sk-rt", url="wss://rt.test/api-ws/v1/realtime", ready_timeout_s=0.5)
_CLOSED = object()


class FakeRealtimeWS:
    """Server palsu: ``session.created`` di awal, ``session.updated`` setelah update."""

    def __init__(self, *, created: bool = True, on_update: dict[str, Any] | None = None) -> None:
        self.queue: asyncio.Queue[Any] = asyncio.Queue()
        self.sent: list[dict[str, Any]] = []
        self.closed = False
        self.on_update = on_update or {"type": "session.updated"}
        if created:
            self.push({"type": "session.created", "session": {"id": "sess_1"}})

    def push(self, event: dict[str, Any]) -> None:
        self.queue.put_nowait(json.dumps(event))

    async def send(self, data: str) -> None:
        msg = json.loads(data)
        self.sent.append(msg)
        if msg["type"] == "session.update":
            self.push(self.on_update)

    async def recv(self) -> Any:
        item = await self.queue.get()
        if item is _CLOSED:
            raise ConnectionError("closed")
        return item

    async def close(self) -> None:
        self.closed = True
        self.queue.put_nowait(_CLOSED)


def _provider(fake: FakeRealtimeWS, captured: dict[str, Any] | None = None, **kwargs: Any) -> QwenRealtimeProvider:
    store = captured if captured is not None else {}

    async def connect(url: str, headers: Any) -> FakeRealtimeWS:
        store["url"] = url
        store["headers"] = dict(headers)
        return fake

    return QwenRealtimeProvider(CFG, ws_connect=connect, **kwargs)


def _cfg(**overrides: Any) -> RealtimeSessionConfig:
    base: dict[str, Any] = {"tenant_id": "t1", "channel": "webchat", "voice": "v-1",
                            "system_prompt": "Kamu resepsionis.", "language": "id"}
    base.update(overrides)
    return RealtimeSessionConfig(**base)


# -- protocol shape -----------------------------------------------------------


def test_omni_payload_is_nested_and_flat_payload_is_flat():
    flat = session_update(DEFAULT_MODEL, voice="v")["session"]
    nested = session_update(OMNI, voice="v")["session"]
    assert flat["voice"] == "v" and flat["turn_detection"] == {"type": "smart_turn_v2"}
    assert "audio" not in flat
    assert nested["audio"]["output"]["voice"] == "v"
    assert nested["turn_detection"] == {"type": "semantic_vad"}


# -- config -------------------------------------------------------------------


def test_config_from_env():
    cfg = QwenRealtimeConfig.from_env({"OMNI_API_KEY": "a", "DASHSCOPE_API_KEY": "b"})
    assert (cfg.api_key, cfg.model) == ("a", DEFAULT_MODEL)
    assert cfg.url == "wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime"
    cfg = QwenRealtimeConfig.from_env({"DASHSCOPE_API_KEY": "b", "QWEN_REALTIME_MODEL": OMNI,
                                       "QWEN_REALTIME_URL": "wss://x/rt/"})
    assert (cfg.api_key, cfg.model, cfg.url) == ("b", OMNI, "wss://x/rt")
    with pytest.raises(ProviderNotConfigured):
        QwenRealtimeConfig.from_env({"QWEN_REALTIME_MODEL": OMNI})


def test_provider_protocol_capabilities_and_with_model():
    provider = QwenRealtimeProvider(CFG)
    assert isinstance(provider, RealtimeVoiceProvider)
    assert provider.capabilities()["tool_calling"] is True
    assert provider.with_model(OMNI).config.model == OMNI
    assert provider.config.model == DEFAULT_MODEL


# -- sesi ---------------------------------------------------------------------


def test_open_session_handshake_and_outbound_messages():
    fake = FakeRealtimeWS()
    captured: dict[str, Any] = {}
    provider = _provider(fake, captured)

    async def run():
        session = await provider.open_session(_cfg(tools=list(TOOLS)))
        await session.send_audio(b"\x01\x02")
        await session.send_audio(b"")
        await session.send_text("Halo")
        await session.send_tool_result("call-1", {"ok": True})
        await session.close("bye")
        await session.send_audio(b"\x03")  # setelah close: diabaikan
        return session

    session = asyncio.run(run())
    assert isinstance(session, RealtimeSession)
    assert session.session_id == "sess_1"
    assert captured["url"] == f"wss://rt.test/api-ws/v1/realtime?model={DEFAULT_MODEL}"
    assert captured["headers"] == {"Authorization": "Bearer sk-rt"}
    update, append, item, create, output, create2 = fake.sent
    assert update == session_update(DEFAULT_MODEL, voice="v-1", instructions="Kamu resepsionis.",
                                    tools=TOOLS, language="id")
    assert append == {"type": "input_audio_buffer.append", "audio": base64.b64encode(b"\x01\x02").decode()}
    assert item["item"]["content"] == [{"type": "input_text", "text": "Halo"}]
    assert create == create2 == {"type": "response.create"}
    assert output["item"] == {"type": "function_call_output", "call_id": "call-1", "output": '{"ok": true}'}
    assert all(m["type"] != "input_audio_buffer.commit" for m in fake.sent)
    assert fake.closed is True


def test_open_session_uses_cfg_model_and_default_voice():
    fake = FakeRealtimeWS()
    captured: dict[str, Any] = {}
    provider = _provider(fake, captured)
    asyncio.run(provider.open_session(_cfg(model=OMNI, voice="", language="")))
    assert captured["url"].endswith(f"?model={OMNI}")
    assert fake.sent[0]["session"]["audio"]["output"]["voice"] == CFG.voice


def test_events_mapping_dedupes_tool_calls_and_ends_with_closed():
    fake = FakeRealtimeWS()
    provider = _provider(fake)
    upstream = [
        {"type": "response.created"},
        {"type": "response.audio.delta", "delta": base64.b64encode(b"pcm24").decode()},
        {"type": "response.audio.delta", "delta": ""},
        {"type": "response.audio_transcript.delta", "delta": "Ha"},
        {"type": "response.audio_transcript.done", "transcript": "Halo!"},
        {"type": "conversation.item.input_audio_transcription.completed", "transcript": "mau booking"},
        {"type": "input_audio_buffer.speech_started"},
        {"type": "response.function_call_arguments.done", "call_id": "c1", "name": "preview_ticket",
         "arguments": '{"slot": "10:00"}'},
        {"type": "response.output_item.done",
         "item": {"type": "function_call", "call_id": "c1", "name": "preview_ticket", "arguments": "{}"}},
        {"type": "response.output_item.done",
         "item": {"type": "function_call", "call_id": "c2", "name": "escalate", "arguments": "rusak"}},
        {"type": "response.done", "response": {"status": "cancelled"}},
        {"type": "error", "error": {"code": "invalid_value", "message": "nope"}},
    ]

    async def run():
        session = await provider.open_session(_cfg())
        for event in upstream:
            fake.push(event)
        fake.queue.put_nowait(b"not json")
        events = []
        async for event in session.events():
            events.append(event)
            if event.type == "error":
                await session.close("hangup")
        return events

    events = asyncio.run(run())
    assert [e.type for e in events] == [
        "session.ready", "audio.out", "transcript.out", "transcript.in", "audio.in",
        "tool.call", "tool.call", "turn.end", "error", "closed",
    ]
    assert events[0].detail == "sess_1"
    assert events[1].audio == b"pcm24"
    assert events[2].text == "Halo!"
    assert events[3].text == "mau booking"
    assert events[4].detail == "speech_started"
    assert (events[5].tool_call_id, events[5].tool_name, events[5].tool_args) == ("c1", "preview_ticket", {"slot": "10:00"})
    assert (events[6].tool_call_id, events[6].tool_args) == ("c2", {})
    assert events[7].detail == "cancelled"
    assert events[8].detail == "invalid_value: nope"
    assert events[9].detail == "hangup"


def test_events_report_unexpected_disconnect():
    fake = FakeRealtimeWS()
    provider = _provider(fake)

    async def run():
        session = await provider.open_session(_cfg())
        fake.queue.put_nowait(_CLOSED)  # vendor memutus tanpa close() dari kita
        return [event async for event in session.events()]

    events = asyncio.run(run())
    assert [e.type for e in events] == ["session.ready", "error", "closed"]
    assert events[1].detail.startswith("stream_closed")


@pytest.mark.parametrize(
    ("on_update", "exc"),
    [
        ({"type": "error", "error": {"code": "InvalidApiKey"}}, ProviderAuthError),
        ({"type": "error", "error": {"code": "invalid_value"}}, ProviderError),
    ],
)
def test_handshake_error_maps_and_closes(on_update, exc):
    fake = FakeRealtimeWS(on_update=on_update)
    with pytest.raises(exc):
        asyncio.run(_provider(fake).open_session(_cfg()))
    assert fake.closed is True


def test_handshake_timeout():
    fake = FakeRealtimeWS(created=False)
    provider = QwenRealtimeProvider(
        QwenRealtimeConfig(api_key="k", ready_timeout_s=0.05),
        ws_connect=lambda url, headers: _ready(fake),
    )
    with pytest.raises(ProviderTimeout):
        asyncio.run(provider.open_session(_cfg()))
    assert fake.closed is True


async def _ready(fake: FakeRealtimeWS) -> FakeRealtimeWS:
    return fake


def test_manual_turn_detection_unsupported():
    fake = FakeRealtimeWS()
    with pytest.raises(ProviderUnsupported):
        asyncio.run(_provider(fake).open_session(_cfg(turn_detection="manual")))
    assert fake.sent == []


def test_bad_audio_delta_becomes_error_event():
    fake = FakeRealtimeWS()
    provider = _provider(fake)

    async def run():
        session = await provider.open_session(_cfg())
        fake.push({"type": "response.audio.delta", "delta": "abc"})  # padding salah
        events = []
        async for event in session.events():
            events.append(event)
            if event.type == "error":
                await session.close()
        return events

    events = asyncio.run(run())
    assert [(e.type, e.detail) for e in events][1] == ("error", "bad_audio_delta")


def test_handshake_disconnect_is_unavailable():
    from src.providers.base import ProviderUnavailable

    fake = FakeRealtimeWS(created=False)
    fake.queue.put_nowait(_CLOSED)
    with pytest.raises(ProviderUnavailable):
        asyncio.run(_provider(fake).open_session(_cfg()))
    assert fake.closed is True

"""Unit tests for the Qwen Audio TTS adapter — no network.

HTTP goes through ``httpx.MockTransport``; WS through a fake ``ws_connect``
factory that plays the ``run-task``/``continue-task``/``finish-task`` protocol.
"""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any

import httpx
import pytest
from websockets.datastructures import Headers
from websockets.exceptions import InvalidStatus
from websockets.http11 import Response

from src.providers.base import (
    ProviderAuthError,
    ProviderError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)
from src.providers.qwen_tts import DEFAULT_MODEL, QwenTTSConfig, QwenTTSProvider
from src.providers.tts import TTSProvider, TTSRequest, VoiceSpec

CFG = QwenTTSConfig(api_key="sk-test", base_url="https://tts.test")


def _provider(handler, **kwargs: Any) -> QwenTTSProvider:
    return QwenTTSProvider(CFG, transport=httpx.MockTransport(handler), **kwargs)


def _run(provider: QwenTTSProvider, coro):
    async def go():
        try:
            return await coro
        finally:
            await provider.close()

    return asyncio.run(go())


# -- config -------------------------------------------------------------------


def test_config_key_precedence_and_default_base_url():
    env = {"TTS_API_KEY": "a", "DASHSCOPE_API_KEY": "b", "OMNI_API_KEY": "c"}
    cfg = QwenTTSConfig.from_env(env)
    assert cfg.api_key == "a"
    assert cfg.base_url == "https://dashscope-intl.aliyuncs.com"
    assert cfg.model == DEFAULT_MODEL == "qwen-audio-3.1-tts-plus"
    assert QwenTTSConfig.from_env({"DASHSCOPE_API_KEY": "b", "OMNI_API_KEY": "c"}).api_key == "b"
    assert QwenTTSConfig.from_env({"OMNI_API_KEY": "c"}).api_key == "c"


def test_config_workspace_region_and_explicit_url():
    cfg = QwenTTSConfig.from_env({"OMNI_API_KEY": "k", "DASHSCOPE_WORKSPACE_ID": "ws-1"})
    assert cfg.base_url == "https://ws-1.ap-southeast-1.maas.aliyuncs.com"
    assert cfg.http_url == "https://ws-1.ap-southeast-1.maas.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer"
    assert cfg.ws_url == "wss://ws-1.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/inference"
    cfg = QwenTTSConfig.from_env({"OMNI_API_KEY": "k", "DASHSCOPE_WORKSPACE_ID": "ws-1",
                                  "DASHSCOPE_REGION": "cn-beijing"})
    assert cfg.base_url == "https://ws-1.cn-beijing.maas.aliyuncs.com"
    cfg = QwenTTSConfig.from_env({"OMNI_API_KEY": "k", "DASHSCOPE_WORKSPACE_ID": "ws-1",
                                  "QWEN_TTS_URL": "http://127.0.0.1:9000/", "QWEN_TTS_MODEL": "qwen3-tts-flash"})
    assert cfg.base_url == "http://127.0.0.1:9000"
    assert cfg.ws_url == "ws://127.0.0.1:9000/api-ws/v1/inference"
    assert cfg.model == "qwen3-tts-flash"


def test_config_without_key_not_configured():
    with pytest.raises(ProviderNotConfigured):
        QwenTTSConfig.from_env({"QWEN_TTS_URL": "https://x"})
    with pytest.raises(ProviderNotConfigured):
        QwenTTSProvider(QwenTTSConfig.from_env({}))


def test_provider_satisfies_protocol_and_with_model():
    provider = QwenTTSProvider(CFG)
    assert isinstance(provider, TTSProvider)
    flash = provider.with_model("qwen-audio-3.1-tts-flash")
    assert flash.config.model == "qwen-audio-3.1-tts-flash"
    assert provider.config.model == DEFAULT_MODEL
    assert provider.capabilities()["streaming"] is True
    assert provider.voices()[0].id == CFG.voice


# -- synthesize (HTTP) --------------------------------------------------------


def test_synthesize_base64_payload_and_headers():
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "output": {"audio": {"data": base64.b64encode(b"OggS-audio").decode()}},
            "usage": {"characters": 9},
        })

    provider = _provider(handler)
    req = TTSRequest(text="halo dunia", voice=VoiceSpec(id="v1", speed=1.2), format="opus")
    result = _run(provider, provider.synthesize(req))
    assert seen["url"] == "https://tts.test/api/v1/services/audio/tts/SpeechSynthesizer"
    assert seen["auth"] == "Bearer sk-test"
    assert seen["body"] == {
        "model": DEFAULT_MODEL,
        "input": {"text": "halo dunia", "voice": "v1", "format": "opus",
                  "sample_rate": 24000, "rate": 1.2},
    }
    assert result.audio.data == b"OggS-audio"
    assert result.audio.mime == "audio/ogg; codecs=opus"
    assert result.audio.sample_rate == 24000
    assert result.usage.characters == 9
    assert result.provider == "qwen_tts"


def test_synthesize_fetches_audio_url_without_auth():
    seen: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers.get("authorization")))
        if request.url.host == "oss.test":
            return httpx.Response(200, content=b"ID3-mp3")
        return httpx.Response(200, json={"output": {"audio": {"url": "https://oss.test/a.mp3?sig=1"}}})

    provider = _provider(handler)
    result = _run(provider, provider.synthesize(TTSRequest(text="hai", format="mp3")))
    assert result.audio.data == b"ID3-mp3"
    assert result.audio.mime == "audio/mpeg"
    assert result.usage.characters == 3  # fallback panjang teks
    assert seen[1] == ("https://oss.test/a.mp3?sig=1", None)


@pytest.mark.parametrize(
    ("style", "model"),
    [
        ("qwen-audio-3.1-tts-flash", "qwen-audio-3.1-tts-flash"),
        ("qwen3-tts-flash", "qwen3-tts-flash"),
        ("cheerful", DEFAULT_MODEL),
        ("", DEFAULT_MODEL),
    ],
)
def test_style_overrides_model_only_for_known_ids(style, model):
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"output": {"audio": {"data": base64.b64encode(b"x").decode()}}})

    provider = _provider(handler)
    _run(provider, provider.synthesize(TTSRequest(text="a", voice=VoiceSpec(style=style))))
    assert seen["body"]["model"] == model
    assert "rate" not in seen["body"]["input"]


@pytest.mark.parametrize(
    ("status", "exc"),
    [
        (401, ProviderAuthError),
        (403, ProviderAuthError),
        (429, ProviderRateLimited),
        (504, ProviderTimeout),
        (503, ProviderUnavailable),
    ],
)
def test_synthesize_maps_http_status(status, exc):
    provider = _provider(lambda request: httpx.Response(status, json={"code": "X"},
                                                        headers={"retry-after": "2"}))
    with pytest.raises(exc) as info:
        _run(provider, provider.synthesize(TTSRequest(text="a")))
    if exc is ProviderRateLimited:
        assert info.value.retry_after_s == 2.0


def test_synthesize_400_is_plain_provider_error():
    provider = _provider(lambda request: httpx.Response(400, json={"code": "InvalidParameter"}))
    with pytest.raises(ProviderError) as info:
        _run(provider, provider.synthesize(TTSRequest(text="a")))
    assert type(info.value) is ProviderError


@pytest.mark.parametrize(
    ("raised", "exc"),
    [(httpx.ReadTimeout("slow"), ProviderTimeout), (httpx.ConnectError("down"), ProviderUnavailable)],
)
def test_synthesize_maps_transport_errors(raised, exc):
    def handler(request: httpx.Request) -> httpx.Response:
        raise raised

    provider = _provider(handler)
    with pytest.raises(exc):
        _run(provider, provider.synthesize(TTSRequest(text="a")))


def test_synthesize_without_audio_or_bad_json():
    provider = _provider(lambda request: httpx.Response(200, json={"output": {}}))
    with pytest.raises(ProviderError, match="returned no audio"):
        _run(provider, provider.synthesize(TTSRequest(text="a")))
    provider = _provider(lambda request: httpx.Response(200, content=b"<html>"))
    with pytest.raises(ProviderError, match="is not valid"):
        _run(provider, provider.synthesize(TTSRequest(text="a")))


# -- stream (WebSocket) -------------------------------------------------------


class FakeInferenceWS:
    """Server palsu ``/api-ws/v1/inference`` yang membalas sesuai action."""

    def __init__(self, frames: list[bytes], fail: str | None = None) -> None:
        self.frames = frames
        self.fail = fail
        self.sent: list[dict[str, Any]] = []
        self.queue: asyncio.Queue[Any] = asyncio.Queue()
        self.closed = False

    def _event(self, task_id: str, event: str, **header: Any) -> str:
        return json.dumps({"header": {"task_id": task_id, "event": event, **header}, "payload": {}})

    async def send(self, data: str) -> None:
        msg = json.loads(data)
        self.sent.append(msg)
        action, task_id = msg["header"]["action"], msg["header"]["task_id"]
        if action == "run-task":
            if self.fail:
                self.queue.put_nowait(self._event(task_id, "task-failed", error_code=self.fail))
            else:
                self.queue.put_nowait(self._event(task_id, "task-started"))
        elif action == "finish-task":
            for frame in self.frames:
                self.queue.put_nowait(frame)
                self.queue.put_nowait(self._event(task_id, "result-generated"))
            self.queue.put_nowait("not-json")
            self.queue.put_nowait(self._event(task_id, "task-finished"))

    async def recv(self) -> Any:
        return await self.queue.get()

    async def close(self) -> None:
        self.closed = True


def _ws_factory(fake: Any, captured: dict[str, Any]):
    async def connect(url: str, headers: Any) -> Any:
        captured["url"] = url
        captured["headers"] = dict(headers)
        return fake

    return connect


def _collect(provider: QwenTTSProvider, req: TTSRequest) -> list[bytes]:
    async def go():
        return [chunk async for chunk in provider.stream(req)]

    return asyncio.run(go())


def test_stream_runs_duplex_protocol_and_yields_binary_frames():
    fake = FakeInferenceWS([b"chunk-1", b"chunk-2"])
    captured: dict[str, Any] = {}
    provider = QwenTTSProvider(CFG, ws_connect=_ws_factory(fake, captured))
    req = TTSRequest(text="halo", voice=VoiceSpec(id="v2", style="qwen-audio-3.0-tts-flash"), format="pcm")
    chunks = _collect(provider, req)

    assert chunks == [b"chunk-1", b"chunk-2"]
    assert captured["url"] == "wss://tts.test/api-ws/v1/inference"
    assert captured["headers"] == {"Authorization": "Bearer sk-test"}
    assert [m["header"]["action"] for m in fake.sent] == ["run-task", "continue-task", "finish-task"]
    assert len({m["header"]["task_id"] for m in fake.sent}) == 1
    run = fake.sent[0]["payload"]
    assert run["model"] == "qwen-audio-3.0-tts-flash"
    assert run["function"] == "SpeechSynthesizer"
    assert run["parameters"] == {"text_type": "PlainText", "voice": "v2", "format": "pcm", "sample_rate": 24000}
    assert fake.sent[1]["payload"] == {"input": {"text": "halo"}}
    assert fake.closed is True


@pytest.mark.parametrize(
    ("code", "exc"),
    [("InvalidApiKey", ProviderAuthError), ("Throttling.RateQuota", ProviderRateLimited),
     ("InternalError", ProviderError)],
)
def test_stream_task_failed_maps_error(code, exc):
    fake = FakeInferenceWS([], fail=code)
    provider = QwenTTSProvider(CFG, ws_connect=_ws_factory(fake, {}))
    with pytest.raises(exc):
        _collect(provider, TTSRequest(text="a"))
    assert fake.closed is True
    assert [m["header"]["action"] for m in fake.sent] == ["run-task"]


@pytest.mark.parametrize(("status", "exc"), [(401, ProviderAuthError), (500, ProviderUnavailable)])
def test_stream_handshake_rejection_maps_error(status, exc):
    async def connect(url: str, headers: Any) -> Any:
        raise InvalidStatus(Response(status, "x", Headers(), b""))

    provider = QwenTTSProvider(CFG, ws_connect=connect)
    with pytest.raises(exc):
        _collect(provider, TTSRequest(text="a"))


def test_stream_timeout_when_server_silent():
    class SilentWS(FakeInferenceWS):
        async def send(self, data: str) -> None:
            self.sent.append(json.loads(data))

    fake = SilentWS([])
    provider = QwenTTSProvider(CFG, ws_connect=_ws_factory(fake, {}))
    with pytest.raises(ProviderTimeout):
        _collect(provider, TTSRequest(text="a", timeout_s=0.05))
    assert fake.closed is True

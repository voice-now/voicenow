"""Test kontrak provider Fase 0 Step 2 (Task 0.2.1–0.2.4, 0.2.6).

Membuktikan:
* stub memenuhi semua Protocol (``isinstance`` + ``runtime_checkable``);
* adapter OpenAI-compatible benar-benar memakai payload yang diharapkan
  (``httpx.MockTransport``, tanpa jaringan);
* registry terikat runtime dan terdegradasi bertipe tanpa env AI;
* tipe netral ``AgentReply`` satu sumber dan konstanta vendor sudah dipisah.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, UTC
from pathlib import Path

import httpx
import pytest

from src.contracts.d24 import ChannelInboundEvent
from src.providers.base import (
    AgentReply,
    AudioClip,
    ProviderError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderUnsupported,
)
from src.providers.llm import LLMMessage, LLMProvider, LLMRequest, LLMToolSpec
from src.providers.openai_compat import OpenAICompatConfig, OpenAICompatProvider
from src.providers.realtime import (
    RealtimeSession,
    RealtimeSessionConfig,
    RealtimeVoiceProvider,
)
from src.providers.registry import ProviderRegistry, register, reset_registry
from src.providers.stt import STTProvider, STTRequest
from src.providers.stub import (
    StubLLMProvider,
    StubRealtimeVoiceProvider,
    StubSTTProvider,
    StubTTSProvider,
)
from src.providers.tts import TTSProvider, TTSRequest


def _event(text: str = "halo") -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id="t1",
        event_id="evt-1",
        kind="message",
        sender="628000000001",
        recipient="621000000001",
        occurred_at=datetime.now(UTC),
        text=text,
    )


@pytest.fixture
def no_llm_env(monkeypatch):
    for key in (
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "QWEN_BASE_URL",
        "QWEN_API_KEY",
        "QWEN_MODEL",
    ):
        monkeypatch.delenv(key, raising=False)


# ---------------------------------------------------------------------------
# Protocol stubs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stub", "protocol"),
    [
        (StubLLMProvider(), LLMProvider),
        (StubSTTProvider(), STTProvider),
        (StubTTSProvider(), TTSProvider),
        (StubRealtimeVoiceProvider(), RealtimeVoiceProvider),
    ],
)
def test_stub_satisfies_runtime_checkable_protocol(stub, protocol):
    assert isinstance(stub, protocol)


def test_realtime_stub_session_satisfies_protocol_and_events():
    async def run():
        provider = StubRealtimeVoiceProvider()
        session = await provider.open_session(
            RealtimeSessionConfig(tenant_id="t1", channel="webchat")
        )
        await session.send_text("halo")
        await session.send_audio(b"\x00\x01")
        await session.close("done")
        events = [event async for event in session.events()]
        capabilities = provider.capabilities()
        await provider.close()
        return session, events, capabilities

    session, events, capabilities = asyncio.run(run())
    assert isinstance(session, RealtimeSession)
    assert [event.type for event in events] == [
        "session.ready",
        "transcript.out",
        "audio.in",
        "closed",
    ]
    assert capabilities["sip"] is False


def test_stub_llm_echo_and_stt_tts_roundtrip():
    async def run():
        llm = StubLLMProvider()
        response = await llm.complete(
            LLMRequest(messages=[LLMMessage(role="user", content="halo")])
        )
        stt = StubSTTProvider(text="halo dunia")
        transcript = await stt.transcribe(
            STTRequest(audio=AudioClip(data=b"RIFF", mime="audio/wav", duration_s=2.0))
        )
        tts = StubTTSProvider()
        result = await tts.synthesize(TTSRequest(text="halo"))
        return response, transcript, result

    response, transcript, result = asyncio.run(run())
    assert response.text == "echo: halo"
    assert transcript.text == "halo dunia"
    assert transcript.usage.audio_seconds == 2.0
    assert result.audio.data.startswith(b"RIFF")
    assert result.usage.characters == 4


# ---------------------------------------------------------------------------
# OpenAICompatProvider (MockTransport, tanpa jaringan)
# ---------------------------------------------------------------------------


def _config() -> OpenAICompatConfig:
    return OpenAICompatConfig(base_url="https://llm.test/v1", api_key="k", model="test-model")


def test_openai_compat_complete_parses_text_usage_and_tools():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "test-model",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {
                                        "name": "escalate",
                                        "arguments": '{"reason": "manusia"}',
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 7, "completion_tokens": 3},
            },
        )

    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatProvider(_config(), async_client=async_client)

    async def run():
        try:
            return await provider.complete(
                LLMRequest(
                    messages=[LLMMessage(role="user", content="saya mau bicara manusia")],
                    tools=[LLMToolSpec(name="escalate", description="pindah ke manusia")],
                    max_tokens=16,
                )
            )
        finally:
            await async_client.aclose()

    response = asyncio.run(run())
    assert response.text == ""
    assert response.tool_calls[0].name == "escalate"
    assert response.tool_calls[0].arguments == {"reason": "manusia"}
    assert response.finish_reason == "tool_calls"
    assert response.usage.input_tokens == 7
    assert response.usage.output_tokens == 3
    assert response.provider == "openai_compat"
    assert seen["url"] == "https://llm.test/v1/chat/completions"
    payload = seen["payload"]
    assert payload["stream"] is False
    assert payload["max_tokens"] == 16
    assert payload["tools"][0]["function"]["name"] == "escalate"
    assert payload["messages"] == [{"role": "user", "content": "saya mau bicara manusia"}]


def test_openai_compat_stream_yields_llm_deltas():
    sse = (
        'data: {"choices":[{"delta":{"content":"Ha"}}]}\n'
        "\n"
        'data: {"choices":[{"delta":{"content":"lo"}}]}\n'
        "\n"
        "data: [DONE]\n"
        "\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=sse.encode(), headers={"content-type": "text/event-stream"}
        )

    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatProvider(_config(), async_client=async_client)

    async def run():
        try:
            return [
                delta
                async for delta in provider.stream(
                    LLMRequest(messages=[LLMMessage(role="user", content="halo")])
                )
            ]
        finally:
            await async_client.aclose()

    deltas = asyncio.run(run())
    assert "".join(delta.text for delta in deltas) == "Halo"
    assert provider.capabilities()["streaming"] is True


def test_openai_compat_not_configured(monkeypatch, no_llm_env):
    with pytest.raises(ProviderNotConfigured) as excinfo:
        OpenAICompatConfig.from_env()
    assert "LLM_BASE_URL" in str(excinfo.value)

    with pytest.raises(ProviderNotConfigured):
        asyncio.run(
            OpenAICompatProvider().complete(
                LLMRequest(messages=[LLMMessage(role="user", content="halo")])
            )
        )


def test_openai_compat_keeps_qwen_alias_defaults(monkeypatch, no_llm_env):
    monkeypatch.setenv("QWEN_BASE_URL", "https://qwen.test/v1/")
    monkeypatch.setenv("QWEN_API_KEY", "k")
    config = OpenAICompatConfig.from_env()
    assert config.base_url == "https://qwen.test/v1"
    assert config.model == "qwen3.8-flash"
    assert config.chat_url() == "https://qwen.test/v1/chat/completions"


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def test_registry_bind_resolve_and_status():
    registry = ProviderRegistry(environ={})
    stub = StubLLMProvider(echo="hai")
    registry.bind("llm", stub)
    assert registry.resolve("llm") is stub
    assert registry.bound("llm") is True
    status = registry.status()
    assert status["llm"]["configured"] is True
    assert status["llm"]["provider"] == "stub-llm"
    assert status["stt"]["configured"] is False


def test_registry_degrades_without_env_ai():
    registry = ProviderRegistry(environ={})
    with pytest.raises(ProviderNotConfigured):
        registry.resolve("llm")
    assert registry.resolve_or_none("llm") is None
    assert registry.available("llm") is False
    assert registry.status()["llm"]["configured"] is False


def test_registry_default_llm_uses_injected_env():
    registry = ProviderRegistry(
        environ={"LLM_BASE_URL": "https://llm.test/v1", "LLM_API_KEY": "k", "LLM_MODEL": "m"}
    )
    provider = registry.resolve("llm")
    assert isinstance(provider, OpenAICompatProvider)
    assert isinstance(provider, LLMProvider)
    assert provider.config().model == "m"


def test_registry_rejects_incompatible_binding_and_unknown_kind():
    registry = ProviderRegistry(environ={})
    with pytest.raises(ProviderUnsupported):
        registry.bind("llm", object())
    with pytest.raises(ProviderUnsupported):
        registry.resolve("image")  # type: ignore[arg-type]


def test_rate_limited_keeps_retry_after():
    exc = ProviderRateLimited("429", retry_after_s=1.5)
    assert isinstance(exc, ProviderError)
    assert exc.retry_after_s == 1.5


# ---------------------------------------------------------------------------
# Seam netral + pemisahan konstanta vendor
# ---------------------------------------------------------------------------


def test_agent_reply_single_neutral_source():
    from src import booking_inbox
    from src import meta_voice

    assert meta_voice.AgentReply is AgentReply
    assert booking_inbox.AgentReply is AgentReply
    reply = AgentReply(True, text="halo", booking_offer="VN-000001")
    assert reply.to_payload()["text"] == "halo"


def test_registry_replier_uses_bound_provider():
    from src.meta_voice import registry_replier

    reset_registry()
    try:
        register("llm", StubLLMProvider(echo="Halo dari stub"))
        reply = asyncio.run(registry_replier()("t1", _event()))
    finally:
        reset_registry()
    assert reply.ok is True
    assert reply.text == "Halo dari stub"


def test_registry_replier_degrades_without_provider(no_llm_env):
    from src.meta_voice import registry_replier

    reset_registry()
    try:
        reply = asyncio.run(registry_replier()("t1", _event()))
    finally:
        reset_registry()
    assert reply.ok is False
    assert reply.reason == "provider_not_configured"


def test_neutral_provider_modules_have_no_vendor_defaults():
    root = Path(__file__).resolve().parent.parent / "src" / "providers"
    neutral = [
        "__init__.py",
        "base.py",
        "llm.py",
        "stt.py",
        "tts.py",
        "realtime.py",
        "openai_compat.py",
        "stub.py",
        "registry.py",
    ]
    forbidden = (
        "ELEVENLABS_REALTIME_MODEL",
        "ELEVENLABS_TTS_MODEL",
        "DEFAULT_DEMO_VOICE_ID",
        "21m00Tcm4TlvDq8ikWAM",
        "eleven_v4_turbo",
        "eleven_realtime_v1_mini",
    )
    for name in neutral:
        text = (root / name).read_text(encoding="utf-8")
        for needle in forbidden:
            assert needle not in text, f"{name} memuat konstanta vendor {needle}"


def test_contracts_d24_exposes_neutral_agent_defaults():
    """The shared contract must not depend on a vendor-defaults module."""
    from src.contracts import d24

    assert d24.DEFAULT_REALTIME_MODEL
    assert d24.DEFAULT_TTS_MODEL
    assert d24.DEFAULT_DEMO_VOICE_ID
    for name in (
        "DEFAULT_REALTIME_MODEL",
        "DEFAULT_TTS_MODEL",
        "DEFAULT_DEMO_VOICE_ID",
        "LLM_MODEL_FAST",
        "LLM_MODEL_DEEP_DEFAULT",
        "LLM_DEEP_CANDIDATES",
    ):
        assert name in d24.__all__


# ---------------------------------------------------------------------------
# New typed errors + AgentReply.audio (ported from the post-ElevenLabs branch)
# ---------------------------------------------------------------------------


def test_new_error_types_are_provider_errors():
    from src.providers import ProviderAuthError, ProviderUnavailable

    assert issubclass(ProviderAuthError, ProviderError)
    assert issubclass(ProviderUnavailable, ProviderError)
    assert not issubclass(ProviderAuthError, ProviderNotConfigured)


def test_agent_reply_audio_optional_and_not_in_payload():
    assert AgentReply(True, text="halo").audio is None
    clip = AudioClip(data=b"OggS", mime="audio/ogg; codecs=opus")
    reply = AgentReply(True, text="halo", audio=clip)
    assert reply.audio is clip
    assert "audio" not in reply.to_payload()
    assert set(reply.to_payload()) == {"ok", "text", "conversation_id", "reason", "detail"}


# ---------------------------------------------------------------------------
# Flexible registry: env selection / configure / with_model
# ---------------------------------------------------------------------------

_QWEN_ENV = {
    "DASHSCOPE_API_KEY": "k",
    "OMNI_API_KEY": "k",
    "QWEN_REALTIME_MODEL": "qwen3.8-omni-flash-realtime",
}


def test_registry_keys_alone_do_not_activate_realtime():
    # `voicenow` keeps endpoint-based defaults for STT/TTS (a configured local
    # server is already an explicit opt-in), but realtime must be selected or
    # bound: a shared vendor key cannot silently turn it on.
    registry = ProviderRegistry(
        environ=dict(_QWEN_ENV, STT_BASE_URL="http://stt", TTS_BASE_URL="http://tts")
    )
    with pytest.raises(ProviderNotConfigured):
        registry.resolve("realtime")
    assert registry.available("realtime") is False
    assert registry.selected("realtime") == ""


def test_registry_selects_adapters_from_env():
    from src.providers.local_kokoro import LocalKokoroTTS
    from src.providers.local_whisper import LocalWhisperSTT
    from src.providers.qwen_realtime import QwenRealtimeProvider
    from src.providers.qwen_tts import QwenTTSProvider

    registry = ProviderRegistry(environ=dict(
        _QWEN_ENV,
        STT_PROVIDER="local_whisper", STT_BASE_URL="http://stt.local/v1",
        TTS_PROVIDER="QWEN_TTS", QWEN_TTS_MODEL="qwen-audio-3.0-tts-flash",
        REALTIME_PROVIDER="qwen_realtime",
    ))
    stt, tts, realtime = (registry.resolve(kind) for kind in ("stt", "tts", "realtime"))
    assert isinstance(stt, LocalWhisperSTT) and isinstance(stt, STTProvider)
    assert isinstance(tts, QwenTTSProvider) and isinstance(tts, TTSProvider)
    assert isinstance(realtime, QwenRealtimeProvider) and isinstance(realtime, RealtimeVoiceProvider)
    assert tts.config.model == "qwen-audio-3.0-tts-flash"
    assert realtime.config.model == "qwen3.8-omni-flash-realtime"
    status = registry.status()
    assert status["tts"]["provider"] == "qwen_tts"
    assert status["stt"]["provider"] == "local_whisper"
    assert status["realtime"]["capabilities"]["full_duplex"] is True

    local = ProviderRegistry(environ={"TTS_PROVIDER": "local_kokoro", "TTS_BASE_URL": "http://tts.local/v1"})
    assert isinstance(local.resolve("tts"), LocalKokoroTTS)


def test_registry_selected_adapter_without_credentials_degrades():
    registry = ProviderRegistry(environ={
        "TTS_PROVIDER": "qwen_tts",
        "STT_PROVIDER": "local_whisper",
        "REALTIME_PROVIDER": "qwen_realtime",
    })
    for kind in ("stt", "tts", "realtime"):
        with pytest.raises(ProviderNotConfigured):
            registry.resolve(kind)
        assert registry.resolve_or_none(kind) is None


def test_registry_unknown_env_adapter_degrades_typed():
    registry = ProviderRegistry(environ={
        "TTS_PROVIDER": "cartesia",
        "LLM_PROVIDER": "nope",
        "LLM_BASE_URL": "https://llm.test/v1",
        "LLM_API_KEY": "k",
    })
    with pytest.raises(ProviderNotConfigured, match="not known"):
        registry.resolve("tts")
    assert registry.resolve_or_none("llm") is None
    assert registry.status()["tts"]["configured"] is False


def test_registry_llm_provider_env_explicit_keeps_default():
    env = {"LLM_BASE_URL": "https://llm.test/v1", "LLM_API_KEY": "k", "LLM_MODEL": "m"}
    assert ProviderRegistry(environ=env).selected("llm") == "openai_compat"
    provider = ProviderRegistry(environ=dict(env, LLM_PROVIDER="openai_compat")).resolve("llm")
    assert isinstance(provider, OpenAICompatProvider)
    assert provider.config().model == "m"


def test_registry_configure_overrides_env_and_unbinds():
    from src.providers.local_kokoro import LocalKokoroTTS
    from src.providers.qwen_tts import QwenTTSProvider

    registry = ProviderRegistry(
        environ=dict(_QWEN_ENV, TTS_PROVIDER="qwen_tts", TTS_BASE_URL="http://tts.local/v1")
    )
    registry.bind("tts", StubTTSProvider())
    registry.configure("tts", "local_kokoro", model="kokoro-v2")
    assert registry.bound("tts") is False
    provider = registry.resolve("tts")
    assert isinstance(provider, LocalKokoroTTS)
    assert provider.config().model == "kokoro-v2"

    registry.configure("tts", model="qwen-audio-3.1-tts-flash")  # env adapter, model override
    provider = registry.resolve("tts")
    assert isinstance(provider, QwenTTSProvider)
    assert provider.config.model == "qwen-audio-3.1-tts-flash"

    registry.configure("tts")  # full reset back to env
    assert registry.resolve("tts").config.model == "qwen-audio-3.1-tts-plus"

    registry.configure("realtime", "qwen_realtime")
    assert registry.resolve("realtime").name == "qwen_realtime"

    with pytest.raises(ProviderUnsupported):
        registry.configure("tts", "cartesia")
    with pytest.raises(ProviderUnsupported):
        registry.configure("image", "x")  # type: ignore[arg-type]


def test_registry_with_model_is_one_shot():
    registry = ProviderRegistry(environ={
        "LLM_BASE_URL": "https://llm.test/v1",
        "LLM_API_KEY": "k",
        "REALTIME_PROVIDER": "qwen_realtime",
        "OMNI_API_KEY": "k",
    })
    assert registry.with_model("llm", "qwen3.8-plus").config().model == "qwen3.8-plus"
    assert registry.resolve("llm").config().model == "qwen3.8-flash"
    assert (
        registry.with_model("realtime", "qwen-audio-3.1-realtime-plus").config.model
        == "qwen-audio-3.1-realtime-plus"
    )

    registry.bind("tts", StubTTSProvider())
    with pytest.raises(ProviderUnsupported):
        registry.with_model("tts", "x")
    with pytest.raises(ProviderNotConfigured):
        registry.with_model("stt", "x")


# ---------------------------------------------------------------------------
# Local OpenAI-compatible adapters (MockTransport)
# ---------------------------------------------------------------------------


def test_local_whisper_transcribe_multipart():
    from src.providers.local_whisper import LocalWhisperConfig, LocalWhisperSTT

    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = request.read()
        return httpx.Response(200, json={"text": " halo dunia ", "language": "id"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = LocalWhisperSTT(
        LocalWhisperConfig(base_url="http://stt.local/v1", api_key="local", model="small"),
        client=client,
    )
    assert isinstance(provider, STTProvider)

    async def run():
        try:
            req = STTRequest(
                audio=AudioClip(data=b"OggS-voice", mime="audio/ogg; codecs=opus", duration_s=3.0),
                language="id",
                prompt="Voice Now",
            )
            return await provider.transcribe(req), [seg async for seg in provider.stream(req)]
        finally:
            await client.aclose()

    transcript, segments = asyncio.run(run())
    assert seen["url"] == "http://stt.local/v1/audio/transcriptions"
    assert seen["auth"] == "Bearer local"
    body = seen["body"]
    for needle in (b'name="model"', b"small", b'name="language"', b'name="prompt"', b"Voice Now",
                   b"OggS-voice", b"audio/ogg"):
        assert needle in body
    assert transcript.text == "halo dunia"
    assert transcript.language == "id"
    assert transcript.usage.audio_seconds == 3.0
    assert transcript.provider == "local_whisper"
    assert [seg.text for seg in segments] == ["halo dunia"]


def test_local_whisper_errors_and_not_configured():
    from src.providers import ProviderUnavailable
    from src.providers.local_whisper import LocalWhisperConfig, LocalWhisperSTT

    with pytest.raises(ProviderNotConfigured):
        LocalWhisperConfig.from_env({})
    assert LocalWhisperConfig.from_env({"STT_BASE_URL": "http://x/v1/"}).base_url == "http://x/v1"

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = LocalWhisperSTT(LocalWhisperConfig(base_url="http://stt.local/v1"), client=client)
    try:
        with pytest.raises(ProviderUnavailable):
            asyncio.run(provider.transcribe(STTRequest(audio=AudioClip(data=b"x", mime="audio/wav"))))
    finally:
        asyncio.run(client.aclose())


def test_local_kokoro_synthesize_and_stream():
    from src.providers.local_kokoro import LocalKokoroConfig, LocalKokoroTTS

    payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://tts.local/v1/audio/speech"
        assert "authorization" not in request.headers
        payloads.append(json.loads(request.content))
        return httpx.Response(200, content=b"RIFF-wav")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = LocalKokoroTTS(LocalKokoroConfig(base_url="http://tts.local/v1"), client=client)
    assert isinstance(provider, TTSProvider)

    async def run():
        try:
            req = TTSRequest(text="halo", format="wav", sample_rate=24_000)
            return await provider.synthesize(req), [c async for c in provider.stream(req)]
        finally:
            await client.aclose()

    result, chunks = asyncio.run(run())
    assert result.audio.data == b"RIFF-wav"
    assert result.audio.mime == "audio/wav"
    assert result.audio.sample_rate == 24_000
    assert result.usage.characters == 4
    assert b"".join(chunks) == b"RIFF-wav"
    assert payloads[0] == {
        "model": "kokoro",
        "input": "halo",
        "voice": "af_heart",
        "response_format": "wav",
        "speed": 1.0,
    }


def test_local_kokoro_maps_http_errors():
    from src.providers import ProviderAuthError, ProviderUnavailable
    from src.providers.local_kokoro import LocalKokoroConfig, LocalKokoroTTS

    for status, exc in ((401, ProviderAuthError), (502, ProviderUnavailable), (429, ProviderRateLimited)):
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r, s=status: httpx.Response(s))
        )
        provider = LocalKokoroTTS(LocalKokoroConfig(base_url="http://tts.local/v1"), client=client)
        try:
            with pytest.raises(exc):
                asyncio.run(provider.synthesize(TTSRequest(text="a")))

            async def drain(p=provider):
                return [c async for c in p.stream(TTSRequest(text="a"))]

            with pytest.raises(exc):
                asyncio.run(drain())
        finally:
            asyncio.run(client.aclose())


def test_openai_compat_maps_auth_and_unavailable():
    from src.providers import ProviderAuthError, ProviderUnavailable

    for status, exc in ((401, ProviderAuthError), (503, ProviderUnavailable)):
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r, s=status: httpx.Response(s)))
        provider = OpenAICompatProvider(_config(), async_client=client)
        try:
            with pytest.raises(exc):
                asyncio.run(
                    provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="a")]))
                )
        finally:
            asyncio.run(client.aclose())


def test_request_timeout_falls_back_to_the_configured_read_budget():
    """`LLM_READ_TIMEOUT_S` must reach `complete()`, not only the stream shim.

    The turn pipeline builds an ``LLMRequest`` without a per-request timeout;
    when that field defaulted to 8.0, raising the env value for a local model
    had no effect and the first turn failed as ``llm_timeout``.
    """
    from src.providers.llm import LLMMessage, LLMRequest
    from src.providers.openai_compat import OpenAICompatConfig, request_timeout

    config = OpenAICompatConfig(base_url="http://ollama:11434/v1", api_key="ollama", read_timeout_s=120)
    request = LLMRequest(messages=[LLMMessage(role="user", content="hi")])
    assert request.timeout_s is None
    timeout, total = request_timeout(request, config)
    assert total == 120
    assert timeout.read == 120

    explicit = LLMRequest(messages=[LLMMessage(role="user", content="hi")], timeout_s=5)
    timeout, total = request_timeout(explicit, config)
    assert total == 5
    assert timeout.read == 5

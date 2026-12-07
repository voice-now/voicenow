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

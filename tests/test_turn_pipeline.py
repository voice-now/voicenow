"""Test Step 1B: voice note engine lokal (STT/TTS, media fetch, turn pipeline).

Semua uji tanpa jaringan dan tanpa DB:

* adapter STT/TTS lokal diuji lewat ``httpx.MockTransport``;
* registry diuji dengan env yang diinjek;
* unduhan media diuji untuk SSRF, redirect, dan batas ukuran;
* ``run_turn`` diuji end-to-end dengan provider stub (teks dan voice note);
* ``WhatsAppMetaAdapter.send_audio`` dan ``meta_runtime.process_event`` diuji
  dengan transport Graph + Human Inbox palsu.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from src.channels import whatsapp_meta as wa
from src.channels.base import ChannelSendResult
from src.channels.gate import GateDecision
from src.contracts.d24 import ChannelInboundEvent, MediaRef
from src.media.fetch import FetchedMedia, MediaFetchError, fetch_meta_media, validate_download_url
from src.providers.base import (
    AudioClip,
    ProviderAuthError,
    ProviderError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)
from src.providers.llm import LLMMessage
from src.providers.local_kokoro import LocalKokoroConfig, LocalKokoroTTS
from src.providers.local_whisper import LocalWhisperConfig, LocalWhisperSTT
from src.providers.registry import ProviderRegistry, register, reset_registry
from src.providers.stt import STTProvider, STTRequest, Transcript
from src.providers.stub import StubLLMProvider, StubSTTProvider, StubTTSProvider
from src.providers.tts import TTSProvider, TTSRequest, VoiceSpec

TENANT = "11111111-1111-1111-1111-111111111111"
PHONE = "1234567890"
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Fixtures & helpers
# ---------------------------------------------------------------------------


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def _clean_provider_env(monkeypatch):
    """Tanpa env AI/STT/TTS dan tanpa binding global: default harus degradasi."""
    for name in (
        "STT_BASE_URL",
        "STT_API_KEY",
        "STT_MODEL",
        "STT_TIMEOUT_S",
        "TTS_BASE_URL",
        "TTS_API_KEY",
        "TTS_MODEL",
        "TTS_VOICE",
        "TTS_FORMAT",
        "TTS_TIMEOUT_S",
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "QWEN_BASE_URL",
        "QWEN_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    from src import meta_voice

    reset_registry()
    meta_voice.reset_seams()
    yield
    reset_registry()
    meta_voice.reset_seams()


def _event(
    *,
    text: str | None = None,
    media: tuple[MediaRef, ...] = (),
    event_id: str = "wamid.A",
    kind: str = "message",
) -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id=event_id,
        kind=kind,  # type: ignore[arg-type]
        sender="628111222333",
        recipient=PHONE,
        occurred_at=NOW,
        text=text,
        media=media,
    )


def _audio_ref(provider_id: str = "media-1", mime: str = "audio/ogg; codecs=opus") -> MediaRef:
    return MediaRef(kind="audio", mime_type=mime, provider_id=provider_id)


def _registry(*, llm: bool = True, stt: bool = True, tts: bool = True) -> ProviderRegistry:
    registry = ProviderRegistry(
        environ={
            "LLM_BASE_URL": "https://llm.test/v1" if llm else "",
        }
    )
    if llm:
        registry.bind("llm", StubLLMProvider(echo="Halo, ada yang bisa dibantu?"))
    if stt:
        registry.bind("stt", StubSTTProvider(text="saya mau pesan kamar"))
    if tts:
        registry.bind("tts", StubTTSProvider())
    return registry


def _mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


# ---------------------------------------------------------------------------
# 1. Local STT adapter
# ---------------------------------------------------------------------------


def test_local_stt_and_tts_satisfy_provider_protocols():
    stt = LocalWhisperSTT(LocalWhisperConfig(base_url="https://stt.test"))
    tts = LocalKokoroTTS(LocalKokoroConfig(base_url="https://tts.test/v1"))
    assert isinstance(stt, STTProvider)
    assert isinstance(tts, TTSProvider)
    assert stt.name == "local_whisper"
    assert tts.name == "local_kokoro"
    assert stt.capabilities() == {
        "streaming": False,
        "diarization": False,
        "language_detect": True,
        "word_timestamps": True,
    }
    assert tts.capabilities()["streaming"] is False
    _run(stt.close())
    _run(tts.close())


def test_local_whisper_posts_multipart_and_parses_verbose_json():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("authorization")
        seen["content_type"] = request.headers.get("content-type", "")
        seen["body"] = request.content
        return httpx.Response(
            200,
            json={
                "text": "halo dunia",
                "language": "id",
                "duration": 2.5,
                "segments": [
                    {"text": "halo", "start": 0.0, "end": 1.0},
                    {"text": "dunia", "start": 1.0, "end": 2.5},
                ],
            },
        )

    client = _mock_client(handler)
    stt = LocalWhisperSTT(
        LocalWhisperConfig(base_url="https://stt.test/v1", api_key="stt-key", model="small"),
        client=client,
    )

    async def run() -> Transcript:
        try:
            return await stt.transcribe(
                STTRequest(
                    audio=AudioClip(data=b"OggS-data", mime="audio/ogg; codecs=opus"),
                    language="id",
                    prompt="nama bisnis",
                )
            )
        finally:
            await client.aclose()

    transcript = _run(run())
    assert seen["url"] == "https://stt.test/v1/audio/transcriptions"
    assert seen["authorization"] == "Bearer stt-key"
    assert str(seen["content_type"]).startswith("multipart/form-data; boundary=")
    body = seen["body"]
    assert isinstance(body, bytes)
    for needle in (b'name="model"', b"small", b'name="response_format"', b"verbose_json",
                   b'name="language"', b"id", b'name="prompt"', b"nama bisnis",
                   b'filename="audio.ogg"', b"audio/ogg; codecs=opus"):
        assert needle in body, needle
    assert transcript.text == "halo dunia"
    assert transcript.language == "id"
    assert [segment.text for segment in transcript.segments] == ["halo", "dunia"]
    assert transcript.usage.audio_seconds == 2.5
    assert transcript.provider == "local_whisper"


def test_local_whisper_falls_back_to_json_response_format():
    formats: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content
        if b"verbose_json" in body:
            formats.append("verbose_json")
            return httpx.Response(400, json={"error": {"message": "response_format tidak didukung"}})
        formats.append("json")
        return httpx.Response(200, json={"text": "halo tanpa segmen"})

    client = _mock_client(handler)
    stt = LocalWhisperSTT(LocalWhisperConfig(base_url="https://stt.test"), client=client)
    transcript = _run(
        asyncio.wait_for(
            stt.transcribe(STTRequest(audio=AudioClip(data=b"abc", mime="audio/ogg"))),
            timeout=5,
        )
    )
    _run(client.aclose())
    assert formats == ["verbose_json", "json"]
    assert transcript.text == "halo tanpa segmen"
    assert transcript.segments == []


@pytest.mark.parametrize(
    ("status", "headers", "error"),
    [
        (401, {}, ProviderAuthError),
        (403, {}, ProviderAuthError),
        (429, {"retry-after": "7"}, ProviderRateLimited),
        (500, {}, ProviderUnavailable),
        (503, {}, ProviderUnavailable),
    ],
)
def test_local_whisper_maps_http_errors(status, headers, error):
    client = _mock_client(lambda request: httpx.Response(status, headers=headers, json={}))
    stt = LocalWhisperSTT(LocalWhisperConfig(base_url="https://stt.test"), client=client)
    with pytest.raises(error) as excinfo:
        _run(stt.transcribe(STTRequest(audio=AudioClip(data=b"abc", mime="audio/ogg"))))
    _run(client.aclose())
    if error is ProviderRateLimited:
        assert excinfo.value.retry_after_s == 7.0


def test_local_whisper_maps_timeout_and_transport_errors():
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    client = _mock_client(timeout_handler)
    stt = LocalWhisperSTT(LocalWhisperConfig(base_url="https://stt.test"), client=client)
    with pytest.raises(ProviderTimeout):
        _run(stt.transcribe(STTRequest(audio=AudioClip(data=b"abc", mime="audio/ogg"))))
    _run(client.aclose())

    def broken_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    client = _mock_client(broken_handler)
    stt = LocalWhisperSTT(LocalWhisperConfig(base_url="https://stt.test"), client=client)
    with pytest.raises(ProviderUnavailable):
        _run(stt.transcribe(STTRequest(audio=AudioClip(data=b"abc", mime="audio/ogg"))))
    _run(client.aclose())


def test_local_whisper_stream_yields_single_full_segment():
    client = _mock_client(lambda request: httpx.Response(200, json={"text": "halo dunia"}))
    stt = LocalWhisperSTT(LocalWhisperConfig(base_url="https://stt.test"), client=client)

    async def run():
        try:
            return [
                segment
                async for segment in stt.stream(
                    STTRequest(audio=AudioClip(data=b"abc", mime="audio/ogg"))
                )
            ]
        finally:
            await client.aclose()

    segments = _run(run())
    assert len(segments) == 1 and segments[0].text == "halo dunia"


def test_local_whisper_requires_base_url():
    with pytest.raises(ProviderNotConfigured):
        LocalWhisperConfig.from_env({})
    with pytest.raises(ProviderNotConfigured):
        LocalWhisperConfig.from_env({"STT_BASE_URL": "  "})


@pytest.mark.parametrize(
    ("base", "expected"),
    [
        ("https://stt.test", "https://stt.test/v1/audio/transcriptions"),
        ("https://stt.test/", "https://stt.test/v1/audio/transcriptions"),
        ("https://stt.test/v1", "https://stt.test/v1/audio/transcriptions"),
        ("https://stt.test/v1/", "https://stt.test/v1/audio/transcriptions"),
        ("https://stt.test/api", "https://stt.test/api/v1/audio/transcriptions"),
    ],
)
def test_local_endpoint_never_duplicates_v1(base, expected):
    assert LocalWhisperConfig(base_url=base).transcription_url() == expected
    assert LocalKokoroConfig(base_url=base).speech_url() == expected.replace(
        "/audio/transcriptions", "/audio/speech"
    )


# ---------------------------------------------------------------------------
# TTS adapter
# ---------------------------------------------------------------------------


def test_local_kokoro_synthesizes_opus_payload_and_clip():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("authorization")
        seen["payload"] = json.loads(request.content)
        return httpx.Response(200, content=b"OggS-voice", headers={"content-type": "audio/ogg"})

    client = _mock_client(handler)
    tts = LocalKokoroTTS(
        LocalKokoroConfig(base_url="https://tts.test/v1", api_key="tts-key", voice="af_heart"),
        client=client,
    )
    result = _run(tts.synthesize(TTSRequest(text="Halo, ada yang bisa dibantu?")))
    _run(client.aclose())

    assert seen["url"] == "https://tts.test/v1/audio/speech"
    assert seen["authorization"] == "Bearer tts-key"
    assert seen["payload"] == {
        "model": "kokoro",
        "input": "Halo, ada yang bisa dibantu?",
        "voice": "af_heart",
        "response_format": "opus",
        "speed": 1.0,
    }
    assert result.audio.data == b"OggS-voice"
    assert result.audio.mime == "audio/ogg"
    assert result.usage.characters == len("Halo, ada yang bisa dibantu?")
    assert result.provider == "local_kokoro"


def test_local_kokoro_honours_request_voice_format_and_speed():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["payload"] = json.loads(request.content)
        return httpx.Response(200, content=b"ID3")

    client = _mock_client(handler)
    tts = LocalKokoroTTS(LocalKokoroConfig(base_url="https://tts.test/v1"), client=client)
    result = _run(
        tts.synthesize(
            TTSRequest(
                text="Halo",
                voice=VoiceSpec(id="bf_emma", speed=1.2),
                format="mp3",
            )
        )
    )
    _run(client.aclose())
    assert seen["payload"]["voice"] == "bf_emma"
    assert seen["payload"]["response_format"] == "mp3"
    assert seen["payload"]["speed"] == 1.2
    assert result.audio.mime == "audio/mpeg"


@pytest.mark.parametrize(
    ("status", "error"),
    [(401, ProviderAuthError), (403, ProviderAuthError), (429, ProviderRateLimited), (502, ProviderUnavailable)],
)
def test_local_kokoro_maps_http_errors(status, error):
    client = _mock_client(lambda request: httpx.Response(status, json={}))
    tts = LocalKokoroTTS(LocalKokoroConfig(base_url="https://tts.test/v1"), client=client)
    with pytest.raises(error):
        _run(tts.synthesize(TTSRequest(text="halo")))
    _run(client.aclose())


def test_local_kokoro_rejects_empty_text_and_empty_audio():
    client = _mock_client(lambda request: httpx.Response(200, content=b""))
    tts = LocalKokoroTTS(LocalKokoroConfig(base_url="https://tts.test/v1"), client=client)
    with pytest.raises(ProviderError):
        _run(tts.synthesize(TTSRequest(text="   ")))
    with pytest.raises(ProviderError):
        _run(tts.synthesize(TTSRequest(text="halo")))
    _run(client.aclose())


def test_local_kokoro_voices_and_stream_fallback():
    client = _mock_client(lambda request: httpx.Response(200, content=b"OggS"))
    tts = LocalKokoroTTS(
        LocalKokoroConfig(base_url="https://tts.test/v1", voice="jf_alpha"), client=client
    )
    voices = tts.voices()
    assert [voice.id for voice in voices] == ["jf_alpha"]
    assert voices[0].language == "ja"

    async def run():
        try:
            return [chunk async for chunk in tts.stream(TTSRequest(text="halo"))]
        finally:
            await client.aclose()

    assert _run(run()) == [b"OggS"]


def test_local_kokoro_requires_base_url():
    with pytest.raises(ProviderNotConfigured):
        LocalKokoroConfig.from_env({})


# ---------------------------------------------------------------------------
# 2. Registry resolution
# ---------------------------------------------------------------------------


def test_registry_resolves_local_stt_and_tts_from_env():
    registry = ProviderRegistry(
        environ={
            "STT_BASE_URL": "https://stt.test/v1",
            "STT_MODEL": "small",
            "TTS_BASE_URL": "https://tts.test",
            "TTS_VOICE": "bf_emma",
            "TTS_FORMAT": "mp3",
        }
    )
    stt = registry.resolve("stt")
    tts = registry.resolve("tts")
    assert isinstance(stt, LocalWhisperSTT) and isinstance(tts, LocalKokoroTTS)
    assert stt.config().model == "small"
    assert tts.config().voice == "bf_emma"
    assert tts.config().format == "mp3"
    assert registry.available("stt") is True
    assert registry.available("tts") is True
    status = registry.status()
    assert status["stt"]["configured"] is True
    assert status["stt"]["provider"] == "local_whisper"
    assert status["stt"]["capabilities"]["language_detect"] is True
    assert status["tts"]["provider"] == "local_kokoro"
    assert status["tts"]["capabilities"]["multilingual"] is True


def test_registry_degrades_when_local_env_is_empty():
    registry = ProviderRegistry(environ={})
    for kind in ("stt", "tts"):
        with pytest.raises(ProviderNotConfigured):
            registry.resolve(kind)
        assert registry.resolve_or_none(kind) is None
        assert registry.available(kind) is False
    status = registry.status()
    assert status["stt"]["configured"] is False
    assert "STT_BASE_URL" in status["stt"]["reason"]
    assert status["tts"]["configured"] is False
    assert "TTS_BASE_URL" in status["tts"]["reason"]


# ---------------------------------------------------------------------------
# 3. Inbound media fetch
# ---------------------------------------------------------------------------


def _graph_handler(metadata: dict, *, media: bytes = b"OggS-media", calls: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        if request.url.host == "graph.test":
            return httpx.Response(200, json=metadata)
        return httpx.Response(200, content=media, headers={"content-type": "audio/ogg"})

    return handler


def test_fetch_meta_media_downloads_without_leaking_token_to_cdn():
    calls: list[httpx.Request] = []
    client = _mock_client(
        _graph_handler(
            {
                "url": "https://cdn.test/audio.ogg?sig=secret",
                "mime_type": "audio/ogg; codecs=opus",
                "file_size": 10,
            },
            calls=calls,
        )
    )
    media = _run(
        fetch_meta_media("media-1", "graph-token", graph_base="https://graph.test", client=client)
    )
    _run(client.aclose())

    assert media.media_id == "media-1"
    assert media.data == b"OggS-media"
    assert media.mime_type == "audio/ogg; codecs=opus"
    assert media.size == len(b"OggS-media")
    assert calls[0].url.path.endswith("/v27.0/media-1")
    assert calls[0].headers["authorization"] == "Bearer graph-token"
    assert calls[1].url.host == "cdn.test"
    assert "authorization" not in calls[1].headers


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("http://cdn.test/audio.ogg", "insecure_url"),
        ("https://127.0.0.1/audio.ogg", "ssrf_blocked"),
        ("https://169.254.169.254/latest/meta-data", "ssrf_blocked"),
        ("https://localhost/audio.ogg", "ssrf_blocked"),
        ("https://[::1]/audio.ogg", "ssrf_blocked"),
    ],
)
def test_fetch_meta_media_rejects_unsafe_download_urls(url, reason):
    calls: list[httpx.Request] = []
    client = _mock_client(_graph_handler({"url": url, "mime_type": "audio/ogg"}, calls=calls))
    with pytest.raises(MediaFetchError) as excinfo:
        _run(fetch_meta_media("media-1", "tok", graph_base="https://graph.test", client=client))
    _run(client.aclose())
    assert excinfo.value.reason == reason
    assert len(calls) == 1  # unduhan tidak pernah dicoba


def test_fetch_meta_media_rejects_redirect_to_other_host():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.host == "graph.test":
            return httpx.Response(200, json={"url": "https://cdn.test/a.ogg"})
        return httpx.Response(302, headers={"location": "https://evil.test/a.ogg"})

    client = _mock_client(handler)
    with pytest.raises(MediaFetchError) as excinfo:
        _run(fetch_meta_media("media-1", "tok", graph_base="https://graph.test", client=client))
    _run(client.aclose())
    assert excinfo.value.reason == "redirect_blocked"
    assert [call.url.host for call in calls] == ["graph.test", "cdn.test"]


def test_fetch_meta_media_enforces_declared_file_size_before_download():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "graph.test"  # unduhan tidak boleh terjadi
        return httpx.Response(
            200, json={"url": "https://cdn.test/a.ogg", "file_size": 5_000_000}
        )

    client = _mock_client(handler)
    with pytest.raises(MediaFetchError) as excinfo:
        _run(
            fetch_meta_media(
                "media-1",
                "tok",
                graph_base="https://graph.test",
                max_bytes=1024,
                client=client,
            )
        )
    _run(client.aclose())
    assert excinfo.value.reason == "media_too_large"


def test_fetch_meta_media_enforces_content_length_cap():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "graph.test":
            return httpx.Response(200, json={"url": "https://cdn.test/a.ogg"})
        return httpx.Response(200, content=b"123456789")

    client = _mock_client(handler)
    with pytest.raises(MediaFetchError) as excinfo:
        _run(
            fetch_meta_media(
                "media-1", "tok", graph_base="https://graph.test", max_bytes=4, client=client
            )
        )
    _run(client.aclose())
    assert excinfo.value.reason == "media_too_large"


class _ChunkedAudio(httpx.AsyncByteStream):
    """Stream tanpa Content-Length: membuktikan batas dihitung dari byte nyata."""

    async def __aiter__(self):
        yield b"12"
        yield b"3456"


def test_fetch_meta_media_enforces_streamed_bytes_without_content_length():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "graph.test":
            return httpx.Response(200, json={"url": "https://cdn.test/a.ogg"})
        return httpx.Response(
            200, stream=_ChunkedAudio(), headers={"content-type": "audio/ogg"}
        )

    client = _mock_client(handler)
    with pytest.raises(MediaFetchError) as excinfo:
        _run(
            fetch_meta_media(
                "media-1", "tok", graph_base="https://graph.test", max_bytes=4, client=client
            )
        )
    _run(client.aclose())
    assert excinfo.value.reason == "media_too_large"


@pytest.mark.parametrize(
    ("media_id", "token", "reason"),
    [
        ("", "tok", "invalid_media_id"),
        ("bad id!", "tok", "invalid_media_id"),
        ("media-1", "", "missing_token"),
    ],
)
def test_fetch_meta_media_validates_inputs_before_network(media_id, token, reason):
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        pytest.fail("tidak boleh ada permintaan jaringan untuk input tidak valid")

    client = _mock_client(handler)
    with pytest.raises(MediaFetchError) as excinfo:
        _run(fetch_meta_media(media_id, token, graph_base="https://graph.test", client=client))
    _run(client.aclose())
    assert excinfo.value.reason == reason


@pytest.mark.parametrize(
    ("status", "reason"),
    [(404, "media_not_found"), (401, "graph_auth"), (429, "graph_rate_limited"), (500, "graph_unavailable")],
)
def test_fetch_meta_media_maps_graph_errors(status, reason):
    client = _mock_client(
        lambda request: httpx.Response(status, json={"error": {"code": status}})
    )
    with pytest.raises(MediaFetchError) as excinfo:
        _run(fetch_meta_media("media-1", "tok", graph_base="https://graph.test", client=client))
    _run(client.aclose())
    assert excinfo.value.reason == reason


def test_fetch_meta_media_rejects_missing_url_and_empty_body():
    client = _mock_client(lambda request: httpx.Response(200, json={"mime_type": "audio/ogg"}))
    with pytest.raises(MediaFetchError) as excinfo:
        _run(fetch_meta_media("media-1", "tok", graph_base="https://graph.test", client=client))
    _run(client.aclose())
    assert excinfo.value.reason == "invalid_url"

    def empty_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "graph.test":
            return httpx.Response(200, json={"url": "https://cdn.test/a.ogg"})
        return httpx.Response(200, content=b"")

    client = _mock_client(empty_handler)
    with pytest.raises(MediaFetchError) as excinfo:
        _run(fetch_meta_media("media-1", "tok", graph_base="https://graph.test", client=client))
    _run(client.aclose())
    assert excinfo.value.reason == "media_empty"


def test_validate_download_url_http_override_still_blocks_private_hosts():
    assert validate_download_url("http://cdn.test/a.ogg", allow_http=True) == "http://cdn.test/a.ogg"
    with pytest.raises(MediaFetchError) as excinfo:
        validate_download_url("http://127.0.0.1/a.ogg", allow_http=True)
    assert excinfo.value.reason == "ssrf_blocked"
    with pytest.raises(MediaFetchError) as excinfo:
        validate_download_url("https://user:pass@cdn.test/a.ogg")
    assert excinfo.value.reason == "url_not_allowed"


# ---------------------------------------------------------------------------
# 4. Turn pipeline end-to-end
# ---------------------------------------------------------------------------


def test_run_turn_text_reply_without_voice():
    result = _run(run_turn_text("halo", registry=_registry(tts=False)))
    assert result.ok is True
    assert result.text == "Halo, ada yang bisa dibantu?"
    assert result.transcript is None
    assert result.audio is None
    assert result.usage is not None and result.usage.input_tokens > 0
    json.dumps(result.to_payload())


def run_turn_text(text: str, *, registry: ProviderRegistry, system_prompt: str = ""):
    from src.pipeline.turn import run_turn

    return run_turn(
        TENANT,
        _event(text=text),
        registry=registry,
        system_prompt=system_prompt,
    )


def test_run_turn_builds_system_prompt_and_history():
    captured: dict[str, list] = {}

    class RecordingLLM(StubLLMProvider):
        async def complete(self, req):
            captured["messages"] = [(message.role, message.content) for message in req.messages]
            return await super().complete(req)

    registry = ProviderRegistry(environ={})
    registry.bind("llm", RecordingLLM(echo="ok"))
    reply = _run(
        run_turn_text(
            "halo", registry=registry, system_prompt="Persona toko bunga"
        )
    )
    assert reply.ok is True
    assert captured["messages"] == [
        ("system", "Persona toko bunga"),
        ("user", "halo"),
    ]

    registry = ProviderRegistry(environ={})
    registry.bind("llm", RecordingLLM(echo="ok"))
    from src.pipeline.turn import DEFAULT_SYSTEM_PROMPT, run_turn

    _run(
        run_turn(
            TENANT,
            _event(text="halo"),
            registry=registry,
            history=[LLMMessage(role="assistant", content="Hai!")],
        )
    )
    assert captured["messages"] == [
        ("system", DEFAULT_SYSTEM_PROMPT),
        ("assistant", "Hai!"),
        ("user", "halo"),
    ]


def test_run_turn_voice_note_fetches_transcribes_and_replies_with_audio(monkeypatch):
    calls: dict[str, str] = {}
    fetched = FetchedMedia(
        data=b"OggS-real", mime_type="audio/ogg; codecs=opus", media_id="media-1"
    )

    async def fake_fetch(media_id: str, token: str, **kwargs):
        calls["media_id"] = media_id
        calls["token"] = token
        return fetched

    monkeypatch.setattr("src.pipeline.turn.fetch_meta_media", fake_fetch)
    from src.pipeline.turn import run_turn

    result = _run(
        run_turn(
            TENANT,
            _event(media=(_audio_ref(),)),
            registry=_registry(),
            access_token="graph-token",
        )
    )
    assert calls == {"media_id": "media-1", "token": "graph-token"}
    assert result.ok is True
    assert result.transcript == "saya mau pesan kamar"
    assert result.text == "Halo, ada yang bisa dibantu?"
    assert isinstance(result.audio, AudioClip)
    assert result.audio.mime == "audio/wav"  # StubTTS menghasilkan WAV
    assert result.usage is not None and result.usage.audio_seconds > 0
    payload = result.to_payload()
    assert payload["transcript"] == "saya mau pesan kamar"
    assert payload["audio"]["bytes"] > 0
    json.dumps(payload)


def test_run_turn_media_fetch_seam_is_patchable_at_source_module(monkeypatch):
    """Patch di ``src.media.fetch`` juga harus berlaku untuk pipeline."""
    from src.media import fetch as media_fetch

    async def fake_fetch(media_id: str, token: str, **kwargs):
        return FetchedMedia(data=b"OggS", mime_type="audio/ogg", media_id=media_id)

    monkeypatch.setattr(media_fetch, "fetch_meta_media", fake_fetch)
    from src.pipeline.turn import run_turn

    result = _run(
        run_turn(
            TENANT,
            _event(media=(_audio_ref(),)),
            registry=_registry(),
            access_token="graph-token",
        )
    )
    assert result.ok is True and result.transcript == "saya mau pesan kamar"


def test_run_turn_uses_tenant_channel_credentials_when_token_missing(monkeypatch):
    from src import meta_channel

    tokens: list[str] = []

    async def fake_fetch(media_id: str, token: str, **kwargs):
        tokens.append(token)
        return FetchedMedia(data=b"OggS", mime_type="audio/ogg", media_id=media_id)

    monkeypatch.setattr(meta_channel, "channel_credentials", lambda tenant: ("111", PHONE, "vault-token"))
    monkeypatch.setattr("src.pipeline.turn.fetch_meta_media", fake_fetch)
    from src.pipeline.turn import run_turn

    result = _run(run_turn(TENANT, _event(media=(_audio_ref(),)), registry=_registry()))
    assert result.ok is True
    assert tokens == ["vault-token"]


def test_run_turn_bypasses_fetch_when_media_bytes_are_supplied(monkeypatch):
    async def exploding_fetch(*args, **kwargs):  # pragma: no cover
        pytest.fail("media_bytes harus dipakai langsung")

    monkeypatch.setattr("src.pipeline.turn.fetch_meta_media", exploding_fetch)
    from src.pipeline.turn import run_turn

    result = _run(
        run_turn(
            TENANT,
            _event(media=(_audio_ref(),)),
            registry=_registry(),
            media_bytes=b"OggS-langsung",
        )
    )
    assert result.ok is True and result.transcript == "saya mau pesan kamar"
    assert result.audio is not None


def test_run_turn_combines_caption_with_transcript():
    captured: dict[str, str] = {}

    class RecordingLLM(StubLLMProvider):
        async def complete(self, req):
            captured["user"] = next(
                message.content or "" for message in reversed(list(req.messages))
                if message.role == "user"
            )
            return await super().complete(req)

    registry = _registry()
    registry.bind("llm", RecordingLLM(echo="ok"))
    from src.pipeline.turn import run_turn

    result = _run(
        run_turn(
            TENANT,
            _event(text="tolong lihat ini", media=(_audio_ref(),)),
            registry=registry,
            media_bytes=b"OggS",
        )
    )
    assert result.transcript == "saya mau pesan kamar"
    assert captured["user"] == "tolong lihat ini\nsaya mau pesan kamar"


def test_run_turn_returns_typed_failures_for_missing_providers():
    from src.pipeline.turn import run_turn

    missing_stt = _run(
        run_turn(TENANT, _event(media=(_audio_ref(),)), registry=_registry(stt=False))
    )
    assert missing_stt.ok is False and missing_stt.reason == "stt_not_configured"

    missing_llm = _run(run_turn(TENANT, _event(text="halo"), registry=_registry(llm=False)))
    assert missing_llm.ok is False and missing_llm.reason == "llm_not_configured"

    no_content = _run(run_turn(TENANT, _event(), registry=_registry()))
    assert no_content.ok is False and no_content.reason == "unsupported_media"


def test_run_turn_missing_provider_id_and_fetch_failure_are_typed(monkeypatch):
    from src.pipeline.turn import run_turn

    no_provider = _run(
        run_turn(
            TENANT,
            _event(media=(MediaRef(kind="audio", mime_type="audio/ogg"),)),
            registry=_registry(),
            access_token="tok",
        )
    )
    assert no_provider.ok is False and no_provider.reason == "audio_unavailable"

    missing_token = _run(
        run_turn(TENANT, _event(media=(_audio_ref(),)), registry=_registry())
    )
    assert missing_token.ok is False and missing_token.reason == "access_token_missing"

    async def blocked_fetch(*args, **kwargs):
        raise MediaFetchError("url privat", reason="ssrf_blocked")

    monkeypatch.setattr("src.pipeline.turn.fetch_meta_media", blocked_fetch)
    blocked = _run(
        run_turn(
            TENANT,
            _event(media=(_audio_ref(),)),
            registry=_registry(),
            access_token="graph-token",
        )
    )
    assert blocked.ok is False and blocked.reason == "audio_fetch_failed"
    assert "ssrf_blocked" in blocked.detail
    assert blocked.transcript is None


def test_run_turn_degrades_to_text_when_tts_fails():
    class FailingTTS(StubTTSProvider):
        async def synthesize(self, req):  # noqa: D102
            raise ProviderUnavailable("tts down")

    registry = _registry(tts=False)
    registry.bind("tts", FailingTTS())
    from src.pipeline.turn import run_turn

    result = _run(
        run_turn(
            TENANT,
            _event(media=(_audio_ref(),)),
            registry=registry,
            media_bytes=b"OggS",
        )
    )
    assert result.ok is True
    assert result.text == "Halo, ada yang bisa dibantu?"
    assert result.transcript == "saya mau pesan kamar"
    assert result.audio is None


def test_run_turn_replies_with_voice_for_text_when_requested():
    from src.pipeline.turn import run_turn

    result = _run(
        run_turn(
            TENANT,
            _event(text="halo"),
            registry=_registry(),
            reply_with_voice=True,
        )
    )
    assert result.ok is True and result.audio is not None
    assert result.transcript is None


# ---------------------------------------------------------------------------
# 5a. WhatsApp adapter: send_audio
# ---------------------------------------------------------------------------


def _binding(token: str | None = "token-abc") -> dict:
    binding = {"tenant_id": TENANT, "phone_number_id": PHONE}
    if token is not None:
        binding["access_token"] = token
    return binding


def _recent(hours: float = 1.0) -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=hours)


def test_send_audio_uploads_media_then_sends_voice_note(monkeypatch):
    uploads: list[dict] = []
    messages: list[dict] = []

    def fake_multipart(url, token, *, files, data, timeout=7.0):
        uploads.append({"url": url, "token": token, "files": files, "data": data})
        return 200, {"id": "MEDIA-1"}

    def fake_json(url, token, payload, timeout=7.0):
        messages.append({"url": url, "payload": dict(payload)})
        return 200, {"messages": [{"id": "wamid.VOICE"}]}

    monkeypatch.setattr(wa, "_post_multipart", fake_multipart)
    monkeypatch.setattr(wa, "_post_json", fake_json)
    monkeypatch.setenv("META_GRAPH_VERSION", "v27.0")
    result = _run(
        wa.adapter().send_audio(
            _binding(),
            "+62 811-222-333",
            b"OggS-voice",
            mime_type="audio/ogg; codecs=opus",
            last_inbound_at=_recent(),
            idempotency_key="wamid.A",
        )
    )

    assert result.ok is True and result.provider_message_id == "wamid.VOICE"
    assert len(uploads) == 1 and len(messages) == 1
    upload = uploads[0]
    assert upload["url"] == f"{wa.GRAPH_BASE}/v27.0/{PHONE}/media"
    assert upload["data"] == {"messaging_product": "whatsapp", "type": "audio/ogg"}
    filename, content, mime = upload["files"]["file"]
    assert (filename, content, mime) == ("voice.ogg", b"OggS-voice", "audio/ogg")

    payload = messages[0]["payload"]
    assert messages[0]["url"] == f"{wa.GRAPH_BASE}/v27.0/{PHONE}/messages"
    assert payload["to"] == "62811222333"
    assert payload["type"] == "audio"
    assert payload["audio"] == {"id": "MEDIA-1", "voice": True}
    assert payload["biz_opaque_callback_data"]


def test_send_audio_respects_template_window_and_credentials(monkeypatch):
    def explode(*args, **kwargs):  # pragma: no cover - tidak boleh dipanggil
        pytest.fail("Graph tidak boleh dipanggil")

    monkeypatch.setattr(wa, "_post_multipart", explode)
    monkeypatch.setattr(wa, "_post_json", explode)

    outside = _run(
        wa.send_audio(_binding(), "62811222333", b"OggS", last_inbound_at=_recent(25))
    )
    assert (outside.ok, outside.status) == (False, "template_required")

    no_window = _run(wa.send_audio(_binding(), "62811222333", b"OggS"))
    assert no_window.status == "template_required"

    invalid = _run(
        wa.send_audio(_binding(), "abc", b"OggS", last_inbound_at=_recent())
    )
    assert invalid.error_code == "invalid_recipient"

    empty = _run(wa.send_audio(_binding(), "62811222333", b"", last_inbound_at=_recent()))
    assert empty.error_code == "empty_audio"

    no_credentials = _run(
        wa.send_audio({"tenant_id": TENANT}, "62811222333", b"OggS", last_inbound_at=_recent())
    )
    assert no_credentials.status == "not_enabled"


def test_send_audio_maps_upload_failure_and_missing_media_id(monkeypatch):
    monkeypatch.setattr(wa, "_post_multipart", lambda *a, **k: (503, {}))
    failed = _run(
        wa.send_audio(_binding(), "62811222333", b"OggS", last_inbound_at=_recent())
    )
    assert failed.status == "failed" and failed.retryable is True

    monkeypatch.setattr(wa, "_post_multipart", lambda *a, **k: (400, {"error": {"code": 131053}}))
    rejected = _run(
        wa.send_audio(_binding(), "62811222333", b"OggS", last_inbound_at=_recent())
    )
    assert rejected.ok is False and rejected.error_code == "131053"

    monkeypatch.setattr(wa, "_post_multipart", lambda *a, **k: (200, {}))
    no_id = _run(wa.send_audio(_binding(), "62811222333", b"OggS", last_inbound_at=_recent()))
    assert no_id.error_code == "no_media_id"


# ---------------------------------------------------------------------------
# 5b. meta_voice seam: pipeline replier + audio propagation
# ---------------------------------------------------------------------------


def test_meta_voice_default_replier_runs_turn_pipeline():
    from src import meta_voice

    register("llm", StubLLMProvider(echo="Halo dari pipeline"))
    reply = _run(meta_voice.reply_to_message(TENANT, _event(text="halo")))
    assert reply.ok is True
    assert reply.text == "Halo dari pipeline"
    assert reply.audio is None


def test_meta_voice_preserves_audio_from_replier():
    from src import meta_voice

    clip = AudioClip(data=b"OggS", mime="audio/ogg")
    meta_voice.register_replier(lambda tenant, event: {"text": "Halo suara", "audio": clip})
    reply = _run(meta_voice.reply_to_message(TENANT, _event(text="halo")))
    assert reply.ok is True and reply.audio is clip
    assert "audio" not in reply.to_payload()  # bytes tidak masuk payload JSON
    assert meta_voice.has_registered_replier() is True


def test_registry_turn_replier_degrades_without_llm():
    from src import meta_voice

    replier = meta_voice.registry_turn_replier(ProviderRegistry(environ={}))
    reply = _run(replier(TENANT, _event(text="halo")))
    assert reply.ok is False and reply.reason == "llm_not_configured"


# ---------------------------------------------------------------------------
# 5c. meta_runtime: voice note inbound → voice reply outbound
# ---------------------------------------------------------------------------


@pytest.fixture()
def runtime(monkeypatch):
    """Runtime dengan Graph/inbox/ledger palsu; AI pipeline asli tetap dipakai."""
    from src.channels import gate
    from src.control_plane import usage_limits as ledger
    from src import inbox_wa, meta_runtime

    state = {
        "stored": [],
        "records": [],
        "charges": [],
        "handoffs": [],
        "replied": set(),
    }

    class _FakeAdapter:
        def __init__(self) -> None:
            self.texts: list[dict] = []
            self.audios: list[dict] = []
            self.result = ChannelSendResult.sent("wamid.TEXT")
            self.audio_result: ChannelSendResult | None = None

        async def send_text(self, binding, to, text, *, last_inbound_at=None, idempotency_key=None):
            self.texts.append({"to": to, "text": text, "key": idempotency_key})
            return self.result

        async def send_audio(
            self,
            binding,
            to,
            audio,
            *,
            mime_type="audio/ogg",
            voice_note=True,
            last_inbound_at=None,
            idempotency_key=None,
        ):
            self.audios.append(
                {
                    "to": to,
                    "audio": audio,
                    "mime_type": mime_type,
                    "voice_note": voice_note,
                    "key": idempotency_key,
                }
            )
            return self.audio_result or ChannelSendResult.sent("wamid.VOICE")

    adapter = _FakeAdapter()

    def record_inbound(tenant, *, event_id, sender, text, occurred_at=None, media=(), channel="whatsapp"):
        state["stored"].append({"event_id": event_id, "text": text, "media": list(media)})
        return inbox_wa.InboundRecord(
            stored=True, duplicate=False, motif="stored", mode="ai", generation=0, opted_out=False
        )

    def record_ai_reply(
        tenant,
        *,
        conversation,
        text,
        inbound_event_id,
        provider_message_id,
        status="sent",
        provider_error=None,
        channel="whatsapp",
        booking_offer=None,
    ):
        state["records"].append(
            {"conversation": conversation, "text": text, "event": inbound_event_id, "status": status}
        )
        state["replied"].add(inbound_event_id)
        return {"id": "m1"}

    monkeypatch.setattr(inbox_wa, "record_inbound", record_inbound)
    monkeypatch.setattr(inbox_wa, "record_ai_reply", record_ai_reply)
    monkeypatch.setattr(
        inbox_wa, "has_ai_reply", lambda tenant, event_id, **kwargs: event_id in state["replied"]
    )
    monkeypatch.setattr(
        inbox_wa,
        "ai_allowed",
        lambda tenant, conversation, **kwargs: {
            "allowed": True,
            "reason": "ok",
            "window_open": True,
        },
    )
    monkeypatch.setattr(
        inbox_wa, "last_inbound_at", lambda tenant, conversation, **kwargs: datetime.now(timezone.utc)
    )
    monkeypatch.setattr(
        inbox_wa, "handoff", lambda tenant, conversation, reason, **kwargs: state["handoffs"].append(reason)
    )
    monkeypatch.setattr(
        gate,
        "preflight",
        lambda *args, **kwargs: GateDecision(True, "ok", None, channel="whatsapp"),
    )
    monkeypatch.setattr(
        ledger,
        "record_chat_reply",
        lambda tenant, ref, **kwargs: state["charges"].append(ref) or {"units": 1},
    )
    monkeypatch.setattr(
        meta_runtime,
        "_binding",
        lambda tenant, *args: {"tenant_id": TENANT, "phone_number_id": PHONE},
    )
    monkeypatch.setattr(meta_runtime, "get_adapter", lambda kind: adapter)
    monkeypatch.setattr(meta_runtime, "_chat_access_denial", lambda tenant, channel="whatsapp": None)
    return state, adapter


def _wire_voice_pipeline(monkeypatch, *, fetched: bytes = b"OggS-note") -> None:
    """Bind STT/LLM/TTS stub global + fetch & kredensial palsu untuk voice note."""
    from src import meta_channel

    register("stt", StubSTTProvider(text="saya mau pesan kamar"))
    register("llm", StubLLMProvider(echo="Halo, ada yang bisa dibantu?"))
    register("tts", StubTTSProvider())

    async def fake_fetch(media_id: str, token: str, **kwargs):
        assert media_id == "media-1"
        assert token == "vault-token"
        return FetchedMedia(data=fetched, mime_type="audio/ogg; codecs=opus", media_id=media_id)

    monkeypatch.setattr("src.pipeline.turn.fetch_meta_media", fake_fetch)
    monkeypatch.setattr(meta_channel, "channel_credentials", lambda tenant: ("waba", PHONE, "vault-token"))


def test_meta_runtime_voice_note_gets_voice_reply(monkeypatch, runtime):
    from src import meta_runtime

    state, adapter = runtime
    _wire_voice_pipeline(monkeypatch)

    outcome = _run(meta_runtime.process_event(TENANT, _event(media=(_audio_ref(),))))

    assert outcome.action == "ai_replied"
    assert outcome.units_charged == 1
    assert outcome.provider_message_id == "wamid.VOICE"
    assert adapter.texts == []
    assert len(adapter.audios) == 1
    sent = adapter.audios[0]
    assert sent["to"] == "628111222333"
    assert sent["mime_type"] == "audio/wav"  # MIME ikut AudioClip dari TTS
    assert sent["voice_note"] is True
    assert sent["key"] == "wamid.A"
    assert sent["audio"].startswith(b"RIFF")
    assert state["records"][0]["text"] == "Halo, ada yang bisa dibantu?"
    assert state["stored"][0]["media"][0]["kind"] == "audio"


def test_meta_runtime_falls_back_to_text_when_voice_send_fails(monkeypatch, runtime):
    from src import meta_runtime

    state, adapter = runtime
    _wire_voice_pipeline(monkeypatch)
    adapter.audio_result = ChannelSendResult.failed(
        "media upload rejected", error_code="media_upload_failed"
    )

    outcome = _run(meta_runtime.process_event(TENANT, _event(media=(_audio_ref(),))))

    assert outcome.action == "ai_replied"
    assert adapter.texts == [
        {"to": "628111222333", "text": "Halo, ada yang bisa dibantu?", "key": "wamid.A"}
    ]
    assert state["handoffs"] == []
    assert state["records"][0]["status"] == "sent"


def test_meta_runtime_voice_note_without_tts_replies_with_text(monkeypatch, runtime):
    from src import meta_runtime

    state, adapter = runtime
    register("stt", StubSTTProvider(text="saya mau pesan kamar"))
    register("llm", StubLLMProvider(echo="Halo, ada yang bisa dibantu?"))
    from src import meta_channel

    async def fake_fetch(media_id: str, token: str, **kwargs):
        return FetchedMedia(data=b"OggS", mime_type="audio/ogg", media_id=media_id)

    monkeypatch.setattr("src.pipeline.turn.fetch_meta_media", fake_fetch)
    monkeypatch.setattr(meta_channel, "channel_credentials", lambda tenant: ("waba", PHONE, "vault-token"))

    outcome = _run(meta_runtime.process_event(TENANT, _event(media=(_audio_ref(),))))

    assert outcome.action == "ai_replied"
    assert adapter.audios == []
    assert len(adapter.texts) == 1 and adapter.texts[0]["text"] == "Halo, ada yang bisa dibantu?"


def test_meta_runtime_voice_note_without_stt_goes_to_human_inbox(runtime):
    from src import meta_runtime

    state, adapter = runtime
    outcome = _run(meta_runtime.process_event(TENANT, _event(media=(_audio_ref(),))))

    assert (outcome.action, outcome.reason) == ("human_inbox", "unsupported_media")
    assert state["handoffs"] == ["unsupported_media"]
    assert adapter.texts == [] and adapter.audios == []
    assert state["charges"] == []


def test_meta_runtime_image_only_message_still_goes_to_staff(runtime):
    from src import meta_runtime

    state, adapter = runtime
    event = _event(media=(MediaRef(kind="image", mime_type="image/jpeg", provider_id="img-1"),))
    outcome = _run(meta_runtime.process_event(TENANT, event))

    assert (outcome.action, outcome.reason) == ("human_inbox", "unsupported_media")
    assert state["handoffs"] == ["unsupported_media"]
    assert adapter.texts == [] and adapter.audios == []


# ---------------------------------------------------------------------------
# A slow/unreachable model is a typed, retryable turn — not a dead conversation
# ---------------------------------------------------------------------------
class _FailingLLM(StubLLMProvider):
    def __init__(self, error: ProviderError) -> None:
        super().__init__()
        self.error = error

    async def complete(self, req):  # noqa: ANN001 - mirrors the provider seam
        raise self.error


def test_slow_llm_timeout_is_typed_and_retryable():
    registry = ProviderRegistry(environ={"LLM_BASE_URL": "http://ollama:11434/v1"})
    registry.bind("llm", _FailingLLM(ProviderTimeout("model is still loading")))
    result = _run(run_turn_text("halo", registry=registry))

    assert result.ok is False
    assert result.reason == "llm_timeout"
    assert result.retryable is True
    # The console reads this off the turn payload, so it must survive JSON.
    assert result.to_payload()["retryable"] is True


def test_unreachable_llm_is_typed_and_retryable():
    registry = ProviderRegistry(environ={"LLM_BASE_URL": "http://ollama:11434/v1"})
    registry.bind("llm", _FailingLLM(ProviderUnavailable("connection refused")))
    result = _run(run_turn_text("halo", registry=registry))

    assert (result.ok, result.reason, result.retryable) == (False, "llm_unavailable", True)


def test_rejected_llm_is_not_retryable():
    registry = ProviderRegistry(environ={"LLM_BASE_URL": "https://llm.test/v1"})
    registry.bind("llm", _FailingLLM(ProviderAuthError("bad key")))
    result = _run(run_turn_text("halo", registry=registry))

    assert (result.ok, result.reason, result.retryable) == (False, "llm_failed", False)


def test_meta_runtime_surfaces_a_retryable_llm_failure(monkeypatch, runtime):
    """The handoff stays typed and retryable; nothing is sent to the customer."""
    from src import meta_runtime

    state, adapter = runtime
    register("llm", _FailingLLM(ProviderTimeout("local model is still loading")))

    outcome = _run(meta_runtime.process_event(TENANT, _event(text="halo")))

    assert (outcome.action, outcome.reason) == ("human_inbox", "llm_timeout")
    assert outcome.retryable is True
    assert state["handoffs"] == ["ai_llm_timeout"]
    assert adapter.texts == [] and adapter.audios == []

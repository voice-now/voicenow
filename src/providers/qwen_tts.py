"""Qwen Audio TTS adapter (DashScope ``SpeechSynthesizer``) — HTTP + WebSocket.

* :meth:`QwenTTSProvider.synthesize` — ``POST {base}/api/v1/services/audio/tts/SpeechSynthesizer``;
  audio comes from ``output.audio.data`` (base64) or is downloaded from
  ``output.audio.url``.
* :meth:`QwenTTSProvider.stream` — WS ``{base}/api-ws/v1/inference``:
  ``run-task`` → ``task-started`` → ``continue-task`` → ``finish-task`` →
  binary audio frames → ``task-finished``.

Base URL: ``QWEN_TTS_URL``; or ``https://{DASHSCOPE_WORKSPACE_ID}.{DASHSCOPE_REGION}.maas.aliyuncs.com``
(region defaults to ``ap-southeast-1``); or ``dashscope-intl``. Key precedence:
``TTS_API_KEY`` → ``DASHSCOPE_API_KEY`` → ``OMNI_API_KEY``.

TODO(verify): this endpoint has not been probed live yet. The path, payload
shape (parameters under ``input`` for HTTP / ``parameters`` for WS), output
format, 24 kHz sample rate, default voice, and the WS endpoint on a ``maas``
workspace domain are unverified. ``qwen3-tts-flash`` may use
``/api/v1/services/aigc/multimodal-generation/generation`` instead — probe first.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

import httpx
import websockets

from src.providers.base import (
    AudioClip,
    ProviderAuthError,
    ProviderError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    Usage,
)
from src.providers.openai_compat import as_provider_error, raise_for_status
from src.providers.tts import TTS_MIME, TTSRequest, TTSResult, VoiceSpec

DEFAULT_MODEL = "qwen-audio-3.1-tts-plus"
MODELS: tuple[str, ...] = (
    "qwen-audio-3.1-tts-plus",
    "qwen-audio-3.1-tts-flash",
    "qwen-audio-3.0-tts-plus",
    "qwen-audio-3.0-tts-flash",
    "qwen3-tts-flash",
)
"""Model ids that may be selected per call through ``VoiceSpec.style``."""

DEFAULT_BASE_URL = "https://dashscope-intl.aliyuncs.com"
DEFAULT_REGION = "ap-southeast-1"
DEFAULT_VOICE = "longanlingxin_v3.1"  # TODO(verify): proven for realtime 3.1, not yet for TTS
DEFAULT_SAMPLE_RATE = 24_000
HTTP_PATH = "/api/v1/services/audio/tts/SpeechSynthesizer"
WS_PATH = "/api-ws/v1/inference"

WSConnect = Callable[[str, Mapping[str, str]], Awaitable[Any]]
"""WS factory ``(url, headers) -> ws`` with ``send``/``recv``/``close``; injected in tests."""


async def default_ws_connect(url: str, headers: Mapping[str, str]) -> Any:
    return await websockets.connect(
        url,
        additional_headers=dict(headers),
        max_size=16 * 1024 * 1024,
        open_timeout=10,
        close_timeout=3,
    )


async def connect_ws(connect: WSConnect, url: str, headers: Mapping[str, str], what: str) -> Any:
    """Open a WS and map handshake failures onto the typed provider errors."""
    try:
        return await connect(url, headers)
    except websockets.InvalidStatus as exc:
        code = exc.response.status_code
        if code in (401, 403):
            raise ProviderAuthError(f"{what} rejected (HTTP {code})") from exc
        if code == 429:
            raise ProviderRateLimited(f"{what} rate limited (HTTP 429)") from exc
        raise ProviderUnavailable(f"{what} handshake HTTP {code}") from exc
    except TimeoutError as exc:
        raise ProviderTimeout(f"{what} timed out while connecting") from exc
    except (OSError, websockets.WebSocketException) as exc:
        raise ProviderUnavailable(f"{what} unreachable: {type(exc).__name__}") from exc


def _resolve_base_url(source: Mapping[str, str]) -> str:
    explicit = (source.get("QWEN_TTS_URL") or "").strip().rstrip("/")
    if explicit:
        return explicit
    workspace = (source.get("DASHSCOPE_WORKSPACE_ID") or "").strip()
    if workspace:
        region = (source.get("DASHSCOPE_REGION") or DEFAULT_REGION).strip()
        return f"https://{workspace}.{region}.maas.aliyuncs.com"
    return DEFAULT_BASE_URL


@dataclass(frozen=True, slots=True)
class QwenTTSConfig:
    api_key: str
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    voice: str = DEFAULT_VOICE
    sample_rate: int = DEFAULT_SAMPLE_RATE
    connect_timeout_s: float = 5.0

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> QwenTTSConfig:
        source = os.environ if environ is None else environ
        key = (
            source.get("TTS_API_KEY")
            or source.get("DASHSCOPE_API_KEY")
            or source.get("OMNI_API_KEY")
            or ""
        ).strip()
        if not key:
            raise ProviderNotConfigured("TTS_API_KEY/DASHSCOPE_API_KEY/OMNI_API_KEY required for Qwen TTS")
        return cls(
            api_key=key,
            base_url=_resolve_base_url(source),
            model=(source.get("QWEN_TTS_MODEL") or DEFAULT_MODEL).strip(),
        )

    @property
    def http_url(self) -> str:
        return f"{self.base_url}{HTTP_PATH}"

    @property
    def ws_url(self) -> str:
        scheme, _, rest = self.base_url.partition("://")
        return f"{'ws' if scheme == 'http' else 'wss'}://{rest}{WS_PATH}"


def _task_error(header: Mapping[str, Any]) -> ProviderError:
    code = str(header.get("error_code") or "task-failed")
    lowered = code.lower()
    if "apikey" in lowered or "accessdenied" in lowered or "unauthorized" in lowered:
        return ProviderAuthError(f"Qwen TTS rejected: {code}")
    if "throttl" in lowered or "ratelimit" in lowered:
        return ProviderRateLimited(f"Qwen TTS rate limited: {code}")
    return ProviderError(f"Qwen TTS task-failed: {code}")


class QwenTTSProvider:
    """``TTSProvider`` implementation for Qwen Audio TTS."""

    name = "qwen_tts"

    def __init__(
        self,
        config: QwenTTSConfig | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        ws_connect: WSConnect | None = None,
    ) -> None:
        self.config = config or QwenTTSConfig.from_env()
        self._client = http_client
        self._owns_client = http_client is None
        self._transport = transport
        self._ws_connect = ws_connect or default_ws_connect

    def with_model(self, model: str) -> QwenTTSProvider:
        return QwenTTSProvider(
            replace(self.config, model=model),
            http_client=None if self._owns_client else self._client,
            transport=self._transport,
            ws_connect=self._ws_connect,
        )

    # -- internal ---------------------------------------------------------

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(transport=self._transport)
        return self._client

    def _model_for(self, req: TTSRequest) -> str:
        style = req.voice.style.strip()
        # Only known model ids: ordinary styles ("cheerful") must not become a model.
        return style if style in MODELS else self.config.model

    def _params(self, req: TTSRequest) -> dict[str, Any]:
        params: dict[str, Any] = {
            "voice": req.voice.id or self.config.voice,
            "format": req.format,
            "sample_rate": req.sample_rate or self.config.sample_rate,
        }
        if req.voice.speed != 1.0:
            params["rate"] = req.voice.speed
        return params

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.config.api_key}"}

    # -- TTSProvider contract ---------------------------------------------

    async def synthesize(self, req: TTSRequest) -> TTSResult:
        params = self._params(req)
        body = {"model": self._model_for(req), "input": {"text": req.text, **params}}
        timeout = httpx.Timeout(max(req.timeout_s, 0.1), connect=self.config.connect_timeout_s)
        try:
            resp = await self._http().post(
                self.config.http_url, headers=self._headers(), json=body, timeout=timeout
            )
            raise_for_status(resp, "Qwen TTS")
            data = resp.json()
            audio = (data.get("output") or {}).get("audio") or {}
            if audio.get("data"):
                raw = base64.b64decode(audio["data"])
            elif audio.get("url"):
                # Signed object-storage URL: no Authorization header.
                fetched = await self._http().get(str(audio["url"]), timeout=timeout)
                raise_for_status(fetched, "Qwen TTS audio")
                raw = fetched.content
            else:
                raise ProviderError("Qwen TTS returned no audio")
        except httpx.HTTPError as exc:
            raise as_provider_error(exc, "Qwen TTS") from exc
        except ValueError as exc:  # broken JSON/base64
            raise ProviderError("Qwen TTS response is not valid") from exc
        characters = int((data.get("usage") or {}).get("characters") or len(req.text))
        return TTSResult(
            audio=AudioClip(data=raw, mime=TTS_MIME[req.format], sample_rate=params["sample_rate"]),
            usage=Usage(characters=characters),
            provider=self.name,
        )

    async def stream(self, req: TTSRequest) -> AsyncIterator[bytes]:
        task_id = uuid.uuid4().hex
        header = {"task_id": task_id, "streaming": "duplex"}
        ws = await connect_ws(self._ws_connect, self.config.ws_url, self._headers(), "Qwen TTS")
        try:
            await ws.send(json.dumps({
                "header": {"action": "run-task", **header},
                "payload": {
                    "task_group": "audio",
                    "task": "tts",
                    "function": "SpeechSynthesizer",
                    "model": self._model_for(req),
                    "parameters": {"text_type": "PlainText", **self._params(req)},
                    "input": {},
                },
            }))
            started = False
            while True:
                try:
                    message = await asyncio.wait_for(ws.recv(), timeout=max(req.timeout_s, 0.1))
                except TimeoutError as exc:
                    raise ProviderTimeout(f"Qwen TTS stream timed out after {req.timeout_s}s") from exc
                except websockets.ConnectionClosed as exc:
                    raise ProviderUnavailable("Qwen TTS WS connection closed") from exc
                if isinstance(message, bytes):
                    yield message
                    continue
                try:
                    event = json.loads(message).get("header") or {}
                except (ValueError, AttributeError):
                    continue  # malformed text frame: skip it, it is not audio
                kind = event.get("event")
                if kind == "task-failed":
                    raise _task_error(event)
                if kind == "task-finished":
                    return
                if kind == "task-started" and not started:
                    started = True
                    await ws.send(json.dumps({
                        "header": {"action": "continue-task", **header},
                        "payload": {"input": {"text": req.text}},
                    }))
                    await ws.send(json.dumps({
                        "header": {"action": "finish-task", **header},
                        "payload": {"input": {}},
                    }))
                # result-generated etc.: metadata, ignored.
        finally:
            try:
                await ws.close()
            except Exception:
                pass

    def voices(self) -> list[VoiceSpec]:
        return [VoiceSpec(id=self.config.voice, style=self.config.model)]

    def capabilities(self) -> dict[str, bool]:
        return {"streaming": True, "cloning": False, "styles": False,
                "multilingual": True, "ssml": False}

    async def close(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
            self._client = None


__all__ = [
    "DEFAULT_MODEL",
    "MODELS",
    "QwenTTSConfig",
    "QwenTTSProvider",
    "connect_ws",
    "default_ws_connect",
]

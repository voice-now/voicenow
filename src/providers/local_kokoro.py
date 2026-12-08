"""Adapter TTS lokal lewat endpoint OpenAI-compatible (Kokoro-FastAPI / Piper-HTTP).

Sama seperti STT lokal, adapter ini netral vendor dan tanpa wheel ML berat:
model suara berjalan di proses terpisah dan core hanya mengirim
``POST {base}/v1/audio/speech`` (JSON ``model``/``input``/``voice``/
``response_format``/``speed``) lalu menerima bytes audio.

Konfigurasi dari env lewat :meth:`LocalKokoroConfig.from_env`:

* ``TTS_BASE_URL`` (wajib) — kosong berarti :class:`ProviderNotConfigured`.
* ``TTS_API_KEY`` (opsional) — Bearer hanya bila diisi.
* ``TTS_MODEL`` — default ``kokoro``.
* ``TTS_VOICE`` — default ``af_heart`` (voice Kokoro v1.0).
* ``TTS_FORMAT`` — default ``opus`` (voice note WhatsApp paling ringkas).
* ``TTS_TIMEOUT_S`` — default 30 detik; permintaan hanya mempersempit.

Bytes audio tidak pernah masuk log; body error hanya dilaporkan kode HTTP-nya.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, replace
from typing import Any

import httpx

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
from src.providers.local_whisper import api_endpoint
from src.providers.tts import TTSRequest, TTSResult, VoiceSpec

DEFAULT_MODEL = "kokoro"
DEFAULT_VOICE = "af_heart"
DEFAULT_FORMAT = "opus"
DEFAULT_TIMEOUT_S = 30.0

MIME_OF_FORMAT: Mapping[str, str] = {
    "opus": "audio/ogg",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "pcm": "audio/pcm",
}
"""MIME audio yang dipakai Meta untuk voice note (Opus dalam kontainer Ogg)."""

_LANGUAGE_BY_PREFIX: Mapping[str, str] = {
    "a": "en-US",
    "b": "en-GB",
    "e": "es",
    "f": "fr",
    "h": "hi",
    "i": "it",
    "j": "ja",
    "p": "pt-BR",
    "z": "zh",
}
"""Prefiks voice Kokoro → bahasa (``af_heart`` = en-US, ``jf_alpha`` = ja)."""


def _env_float(source: Mapping[str, str], name: str, default: float) -> float:
    try:
        value = float(source.get(name, default))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def _normalize_format(value: str) -> str:
    """Format tak dikenal jatuh ke ``opus`` alih-alih mengirim nilai asing."""
    candidate = str(value or "").strip().lower()
    return candidate if candidate in MIME_OF_FORMAT else DEFAULT_FORMAT


@dataclass(frozen=True, slots=True)
class LocalKokoroConfig:
    """Konfigurasi adapter TTS lokal. ``base_url`` wajib terisi."""

    base_url: str
    api_key: str = ""
    model: str = DEFAULT_MODEL
    voice: str = DEFAULT_VOICE
    format: str = DEFAULT_FORMAT
    timeout_s: float = DEFAULT_TIMEOUT_S

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> LocalKokoroConfig:
        """Bangun konfigurasi dari env; ``TTS_BASE_URL`` kosong = belum siap."""
        source = os.environ if environ is None else environ
        base_url = str(source.get("TTS_BASE_URL") or "").strip().rstrip("/")
        if not base_url:
            raise ProviderNotConfigured("TTS_BASE_URL required for local text-to-speech")
        return cls(
            base_url=base_url,
            api_key=str(source.get("TTS_API_KEY") or "").strip(),
            model=str(source.get("TTS_MODEL") or "").strip() or DEFAULT_MODEL,
            voice=str(source.get("TTS_VOICE") or "").strip() or DEFAULT_VOICE,
            format=_normalize_format(str(source.get("TTS_FORMAT") or DEFAULT_FORMAT)),
            timeout_s=_env_float(source, "TTS_TIMEOUT_S", DEFAULT_TIMEOUT_S),
        )

    def speech_url(self) -> str:
        return api_endpoint(self.base_url, "/audio/speech")

    def headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers


class LocalKokoroTTS:
    """``TTSProvider`` untuk Kokoro-FastAPI/Piper-HTTP (nama: ``local_kokoro``)."""

    name = "local_kokoro"

    def __init__(
        self,
        config: LocalKokoroConfig | None = None,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config
        self._client = client
        self._owns_client = client is None

    # -- konfigurasi & klien ----------------------------------------------

    def config(self) -> LocalKokoroConfig:
        """Konfigurasi efektif; tanpa override dibaca dari env setiap panggilan."""
        return self._config or LocalKokoroConfig.from_env()

    def with_model(self, model: str) -> LocalKokoroTTS:
        """Copy of this adapter with another model (shared injected client)."""
        return LocalKokoroTTS(
            replace(self.config(), model=model),
            client=None if self._owns_client else self._client,
        )

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(follow_redirects=False)
        return self._client

    # -- kontrak TTSProvider ----------------------------------------------

    async def synthesize(self, req: TTSRequest) -> TTSResult:
        """Sintesis satu balasan. Hasil selalu ``AudioClip`` dengan MIME eksplisit."""
        config = self.config()
        text = str(req.text or "").strip()
        if not text:
            raise ProviderError("TTS teks kosong")
        audio_format = _normalize_format(req.format or config.format)
        voice = str(req.voice.id or "").strip() or config.voice
        payload: dict[str, Any] = {
            "model": config.model,
            "input": text,
            "voice": voice,
            "response_format": audio_format,
            "speed": float(req.voice.speed or 1.0),
        }
        timeout_s = min(float(req.timeout_s or config.timeout_s), config.timeout_s)
        timeout = httpx.Timeout(max(timeout_s, 0.1), connect=5.0)
        try:
            response = await self._http().post(
                config.speech_url(),
                headers=config.headers(),
                json=payload,
                timeout=timeout,
                follow_redirects=False,
            )
        except httpx.TimeoutException as exc:
            raise ProviderTimeout(f"TTS timeout setelah {timeout_s:g} dtk") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"TTS transport error: {type(exc).__name__}") from exc

        self._raise_for_status(response)
        if not response.content:
            raise ProviderError("TTS mengembalikan audio kosong")
        return TTSResult(
            audio=AudioClip(
                data=response.content,
                mime=MIME_OF_FORMAT[audio_format],
                sample_rate=req.sample_rate,
            ),
            usage=Usage(characters=len(text)),
            provider=self.name,
        )

    async def stream(self, req: TTSRequest) -> AsyncIterator[bytes]:
        """Fallback streaming: satu potongan berisi audio utuh (bukan potongan)."""
        result = await self.synthesize(req)
        yield result.audio.data

    def voices(self) -> list[VoiceSpec]:
        """Katalog lokal: voice yang dikonfigurasi (Kokoro tidak bisa dienumerasi)."""
        config = self.config()
        return [VoiceSpec(id=config.voice, language=_language_of_voice(config.voice))]

    def capabilities(self) -> dict[str, bool]:
        return {
            "streaming": False,
            "cloning": False,
            "styles": False,
            "multilingual": True,
            "ssml": False,
        }

    async def close(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
            self._client = None

    # -- pemetaan error ----------------------------------------------------

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        status = response.status_code
        if 200 <= status < 300:
            return
        if status in (401, 403):
            raise ProviderAuthError(f"TTS upstream menolak kredensial (HTTP {status})")
        if status == 429:
            raise ProviderRateLimited(
                "TTS rate limited (HTTP 429)", retry_after_s=_retry_after_s(response)
            )
        if status >= 500:
            raise ProviderUnavailable(f"TTS upstream tidak tersedia (HTTP {status})")
        raise ProviderError(f"TTS upstream HTTP {status}")


def _retry_after_s(response: httpx.Response) -> float | None:
    try:
        return float(response.headers.get("retry-after", ""))
    except (TypeError, ValueError):
        return None


def _language_of_voice(voice: str) -> str:
    return _LANGUAGE_BY_PREFIX.get(str(voice or "")[:1].lower(), "en")


__all__ = [
    "DEFAULT_FORMAT",
    "DEFAULT_MODEL",
    "DEFAULT_TIMEOUT_S",
    "DEFAULT_VOICE",
    "MIME_OF_FORMAT",
    "LocalKokoroConfig",
    "LocalKokoroTTS",
]

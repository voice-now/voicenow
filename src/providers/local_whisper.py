"""Adapter STT lokal lewat endpoint OpenAI-compatible (faster-whisper server).

Adapter ini **tidak** mengimpor ``faster-whisper``/``torch``: model berjalan di
proses terpisah (mis. ``faster-whisper-server``, ``speaches``, ``whisper.cpp``)
dan core hanya berbicara HTTP. Kontrak yang dipakai adalah
``POST {base}/v1/audio/transcriptions`` (multipart ``file`` + ``model``),
sehingga server lokal dan vendor OpenAI-compatible sama-sama cocok.

Konfigurasi dibaca dari env lewat :meth:`LocalWhisperConfig.from_env`:

* ``STT_BASE_URL`` (wajib) — kosong berarti :class:`ProviderNotConfigured`.
* ``STT_API_KEY`` (opsional) — dikirim sebagai Bearer hanya bila diisi.
* ``STT_MODEL`` — default ``whisper-1`` (alias yang dipakai kebanyakan server).
* ``STT_TIMEOUT_S`` — default 30 detik; permintaan hanya boleh mempersempit.

Tidak ada token/URL yang dicetak ke log; error dipetakan ke tipe provider agar
pemanggil (webhook) bisa degradasi bertipe, bukan 500.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, replace
from typing import Any

import httpx

from src.providers.base import (
    ProviderAuthError,
    ProviderError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    Usage,
)
from src.providers.stt import STTRequest, Transcript, TranscriptSegment

DEFAULT_MODEL = "whisper-1"
"""Default model: alias yang diterima faster-whisper-server/speaches/OpenAI."""
DEFAULT_TIMEOUT_S = 30.0

MIME_EXTENSIONS: Mapping[str, str] = {
    "audio/ogg": "ogg",
    "audio/opus": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/aac": "aac",
    "audio/amr": "amr",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/webm": "webm",
    "audio/flac": "flac",
}
"""Ekstensi berkas dari MIME: server menebak format dari nama file."""


def _env_float(source: Mapping[str, str], name: str, default: float) -> float:
    try:
        value = float(source.get(name, default))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def audio_filename(mime: str) -> str:
    """Nama file aman untuk multipart dari MIME audio (``audio.ogg`` dst.)."""
    base = str(mime or "").split(";")[0].strip().lower()
    return f"audio.{MIME_EXTENSIONS.get(base, 'ogg')}"


def api_endpoint(base_url: str, path: str) -> str:
    """Gabungkan base URL + path OpenAI tanpa menggandakan ``/v1``.

    ``https://stt.test`` → ``https://stt.test/v1/audio/transcriptions``;
    ``https://stt.test/v1/`` → ``https://stt.test/v1/audio/transcriptions``.
    """
    base = str(base_url or "").strip().rstrip("/")
    if not base:
        raise ProviderNotConfigured("STT_BASE_URL/TTS_BASE_URL belum diisi")
    return f"{base}{path}" if base.endswith("/v1") else f"{base}/v1{path}"


def _retry_after_s(response: httpx.Response) -> float | None:
    try:
        return float(response.headers.get("retry-after", ""))
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True, slots=True)
class LocalWhisperConfig:
    """Konfigurasi adapter STT lokal. ``base_url`` wajib terisi."""

    base_url: str
    api_key: str = ""
    model: str = DEFAULT_MODEL
    timeout_s: float = DEFAULT_TIMEOUT_S

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> LocalWhisperConfig:
        """Bangun konfigurasi dari env; ``STT_BASE_URL`` kosong = belum siap."""
        source = os.environ if environ is None else environ
        base_url = str(source.get("STT_BASE_URL") or "").strip().rstrip("/")
        if not base_url:
            raise ProviderNotConfigured("STT_BASE_URL required for local speech-to-text")
        return cls(
            base_url=base_url,
            api_key=str(source.get("STT_API_KEY") or "").strip(),
            model=str(source.get("STT_MODEL") or "").strip() or DEFAULT_MODEL,
            timeout_s=_env_float(source, "STT_TIMEOUT_S", DEFAULT_TIMEOUT_S),
        )

    def transcription_url(self) -> str:
        return api_endpoint(self.base_url, "/audio/transcriptions")

    def headers(self) -> dict[str, str]:
        """Header auth opsional — server lokal biasanya tanpa API key."""
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}


class LocalWhisperSTT:
    """``STTProvider`` untuk faster-whisper server (nama: ``local_whisper``)."""

    name = "local_whisper"

    def __init__(
        self,
        config: LocalWhisperConfig | None = None,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config
        self._client = client
        self._owns_client = client is None

    # -- konfigurasi & klien ----------------------------------------------

    def config(self) -> LocalWhisperConfig:
        """Konfigurasi efektif; tanpa override dibaca dari env setiap panggilan."""
        return self._config or LocalWhisperConfig.from_env()

    def with_model(self, model: str) -> LocalWhisperSTT:
        """Copy of this adapter with another model (shared injected client)."""
        return LocalWhisperSTT(
            replace(self.config(), model=model),
            client=None if self._owns_client else self._client,
        )

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(follow_redirects=False)
        return self._client

    # -- kontrak STTProvider ----------------------------------------------

    async def transcribe(self, req: STTRequest) -> Transcript:
        """Transkrip satu klip audio. Error transport = exception provider bertipe."""
        config = self.config()
        audio = req.audio
        if not audio.data:
            raise ProviderError("STT audio kosong")
        timeout_s = min(float(req.timeout_s or config.timeout_s), config.timeout_s)
        timeout = httpx.Timeout(max(timeout_s, 0.1), connect=5.0)
        files = {"file": (audio_filename(audio.mime), audio.data, audio.mime or "audio/ogg")}
        data: dict[str, str] = {"model": config.model}
        if req.language:
            data["language"] = req.language
        prompt = (req.prompt or "").strip()
        if prompt:
            data["prompt"] = prompt[:1000]

        response: httpx.Response | None = None
        # Server lama hanya mengenal ``json``: coba verbose_json dulu, lalu turun
        # ke json bila endpoint menolaknya (400). Tanpa fallback ini adapter gagal
        # di server yang belum mendukung timestamps.
        for response_format in ("verbose_json", "json"):
            data["response_format"] = response_format
            try:
                response = await self._http().post(
                    config.transcription_url(),
                    headers=config.headers(),
                    files=files,
                    data=data,
                    timeout=timeout,
                    follow_redirects=False,
                )
            except httpx.TimeoutException as exc:
                raise ProviderTimeout(f"STT timeout setelah {timeout_s:g} dtk") from exc
            except httpx.HTTPError as exc:
                raise ProviderUnavailable(f"STT transport error: {type(exc).__name__}") from exc
            if response.status_code == 400 and response_format == "verbose_json":
                continue
            break

        if response is None:  # pragma: no cover - loop selalu mengisi iterasi pertama
            raise ProviderError("STT request tidak sempat dikirim")
        self._raise_for_status(response)
        return _parse_transcript(response, fallback_seconds=audio.duration_s or 0.0)

    async def stream(self, req: STTRequest) -> AsyncIterator[TranscriptSegment]:
        """Fallback streaming: satu segmen berisi transkrip utuh, bukan partial."""
        transcript = await self.transcribe(req)
        if transcript.text:
            yield TranscriptSegment(text=transcript.text, start_s=0.0, end_s=None)

    def capabilities(self) -> dict[str, bool]:
        return {
            "streaming": False,
            "diarization": False,
            "language_detect": True,
            "word_timestamps": True,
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
            raise ProviderAuthError(f"STT upstream menolak kredensial (HTTP {status})")
        if status == 429:
            raise ProviderRateLimited(
                "STT rate limited (HTTP 429)", retry_after_s=_retry_after_s(response)
            )
        if status >= 500:
            raise ProviderUnavailable(f"STT upstream tidak tersedia (HTTP {status})")
        raise ProviderError(f"STT upstream HTTP {status}")


def _parse_transcript(response: httpx.Response, *, fallback_seconds: float) -> Transcript:
    """Urai ``verbose_json``/``json``/teks polos tanpa melempar di bentuk asing."""
    payload: Any = None
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        if payload.get("error") and not payload.get("text"):
            raise ProviderError("STT response memuat error provider")
        text = str(payload.get("text") or "").strip()
        language = payload.get("language")
        segments: list[TranscriptSegment] = []
        raw_segments = payload.get("segments")
        if isinstance(raw_segments, list):
            for row in raw_segments:
                if not isinstance(row, Mapping):
                    continue
                segment_text = str(row.get("text") or "").strip()
                if not segment_text:
                    continue
                segments.append(
                    TranscriptSegment(
                        text=segment_text,
                        start_s=_optional_float(row.get("start")),
                        end_s=_optional_float(row.get("end")),
                    )
                )
        seconds = _optional_float(payload.get("duration"))
        return Transcript(
            text=text,
            language=str(language) if language else None,
            segments=segments,
            usage=Usage(audio_seconds=seconds if seconds is not None else fallback_seconds),
            provider=LocalWhisperSTT.name,
        )
    if payload is None:
        content_type = str(response.headers.get("content-type", "")).lower()
        if content_type.startswith("text/plain"):
            return Transcript(
                text=response.text.strip(),
                usage=Usage(audio_seconds=fallback_seconds),
                provider=LocalWhisperSTT.name,
            )
        raise ProviderError("STT response bukan JSON")
    raise ProviderError("STT response bukan objek JSON")


def _optional_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


__all__ = [
    "DEFAULT_MODEL",
    "DEFAULT_TIMEOUT_S",
    "LocalWhisperConfig",
    "LocalWhisperSTT",
    "api_endpoint",
    "audio_filename",
]

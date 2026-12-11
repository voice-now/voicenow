"""Kontrak dasar provider yang netral vendor.

Paket ``src/providers`` adalah satu-satunya jalan I/O ke vendor AI. Modul ini
hanya memuat tipe bersama: error bertipe, usage, audio, dan hasil balasan agen.
Tidak ada impor vendor (ElevenLabs, Qwen, OpenAI, ...) di sini — aturan yang
sama dengan ``src/channels/base.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

ProviderKind = Literal["llm", "stt", "tts", "realtime"]
"""Jenis provider yang dikenal registry."""


class ProviderError(RuntimeError):
    """Kegagalan provider yang aman diteruskan ke boundary HTTP/log."""


class ProviderNotConfigured(ProviderError):
    """Kredensial/endpoint belum diisi — pemanggil WAJIB degradasi, bukan 500."""


class ProviderTimeout(ProviderError):
    """Batas waktu habis. Boleh di-retry hanya bila belum ada output parsial."""


class ProviderRateLimited(ProviderError):
    """429 vendor; simpan retry_after bila ada."""

    def __init__(self, detail: str = "", *, retry_after_s: float | None = None) -> None:
        super().__init__(detail or "provider rate limited")
        self.retry_after_s = retry_after_s


class ProviderAuthError(ProviderError):
    """401/403 vendor: endpoint atau kredensial ditolak; jangan di-retry."""


class ProviderUnavailable(ProviderError):
    """5xx/jaringan: vendor tidak bisa dihubungi saat ini (boleh di-retry nanti)."""


class ProviderUnsupported(ProviderError):
    """Kapabilitas tidak didukung adapter (mis. streaming pada adapter lama)."""


@dataclass(frozen=True, slots=True)
class Usage:
    """Biaya satu operasi. Semua field opsional: adapter lokal mengisi 0."""

    input_tokens: int = 0
    output_tokens: int = 0
    audio_seconds: float = 0.0
    characters: int = 0


@dataclass(frozen=True, slots=True)
class AudioClip:
    """Audio jadi/akan diproses. ``data`` bytes mentah, ``mime`` wajib eksplisit."""

    data: bytes
    mime: str  # "audio/ogg; codecs=opus", "audio/wav", "audio/mpeg"
    sample_rate: int | None = None
    duration_s: float | None = None


@dataclass(frozen=True, slots=True)
class AgentReply:
    """Balasan teks agen untuk satu pesan masuk.

    Tipe netral: dulu tinggal di ``src.meta_voice`` (seam vendor). Sekarang
    menjadi milik kontrak provider dan di-re-export oleh seam agar pemanggil
    lama tetap bekerja.

    ``audio`` opsional: balasan suara (voice note) dari pipeline lokal. Nilainya
    :class:`AudioClip` mentah sehingga **tidak** masuk :meth:`to_payload`
    (payload JSON tidak boleh memuat bytes).
    """

    ok: bool
    text: str | None = None
    conversation_id: str | None = None
    reason: str = "ok"
    detail: str = ""

    booking_offer: str | None = None

    audio: AudioClip | None = None

    # A slow or briefly unreachable provider (for example a local model still
    # loading) is worth retrying; the turn is not a dead conversation. Not part
    # of ``to_payload`` (the wire shape of a successful reply is unchanged).
    retryable: bool = False

    def to_payload(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "text": self.text,
            "conversation_id": self.conversation_id,
            "reason": self.reason,
            "detail": self.detail,
        }


__all__ = [
    "AgentReply",
    "AudioClip",
    "ProviderAuthError",
    "ProviderError",
    "ProviderKind",
    "ProviderNotConfigured",
    "ProviderRateLimited",
    "ProviderTimeout",
    "ProviderUnavailable",
    "ProviderUnsupported",
    "Usage",
]

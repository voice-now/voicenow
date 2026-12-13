"""Adapter settings: env, defaults, transient retry and config.

Imported by ``src.providers.openai_compat``; see the package docstring of
``src.providers.parts.openai_compat``.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx

from src.providers.base import ProviderNotConfigured


DEFAULT_MODEL = "qwen3.8-flash"
"""AIH-MODEL-20261115: default teks (AI Inbox) saat ``LLM_MODEL`` kosong."""

# FIX-02: error transport transient (stale keep-alive pool T-LAT-01 yang ditutup
# vendor saat idle → Errno 54 / RemoteProtocolError pada POST pertama) layak
# retry SEKALI. Hanya sebelum token pertama keluar — sesudahnya retry akan
# menduplikasi ucapan/TTS. Error HTTP (4xx/5xx) bukan transient: tanpa retry.
_TRANSIENT_ERRNOS = frozenset({54, 104, 110})  # reset by peer / by peer / timed out


def _env_float(source: Mapping[str, str], name: str, default: float) -> float:
    try:
        return float(source.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_int(source: Mapping[str, str], name: str, default: int) -> int:
    try:
        return int(source.get(name, default))
    except (TypeError, ValueError):
        return default


def is_transient_llm_error(exc: BaseException) -> bool:
    """Transient transport error yang aman di-retry sebelum token pertama."""
    if isinstance(exc, httpx.ReadTimeout):
        return False  # NR-03: vendor lambat ≠ koneksi basi — retry hanya menggandakan hening
    if isinstance(exc, (httpx.RemoteProtocolError, httpx.ConnectError, httpx.TimeoutException)):
        return True
    if isinstance(exc, OSError) and exc.errno in _TRANSIENT_ERRNOS:
        return True
    return False


@dataclass(frozen=True, slots=True)
class OpenAICompatConfig:
    """Konfigurasi adapter. Dibaca dari env pada setiap panggilan legacy."""

    base_url: str
    api_key: str
    model: str = DEFAULT_MODEL
    temperature: float = 0.6
    max_tokens: int = 240
    read_timeout_s: float = 8.0
    connect_timeout_s: float = 5.0
    request_timeout_s: float = 10.0
    extra_payload: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> OpenAICompatConfig:
        """Bangun konfigurasi dari env; alias ``QWEN_*`` = shim 1 rilis.

        ``environ`` boleh diinjek (registry/test); default ``os.environ``.
        Melempar :class:`ProviderNotConfigured` (subclass ``RuntimeError``)
        dengan pesan yang sama seperti ``_llm_vendor()`` lama.
        """
        source = os.environ if environ is None else environ
        base_url = (source.get("LLM_BASE_URL") or source.get("QWEN_BASE_URL") or "").rstrip("/")
        api_key = source.get("LLM_API_KEY") or source.get("QWEN_API_KEY") or ""
        model = source.get("LLM_MODEL") or source.get("QWEN_MODEL") or ""
        if not (base_url and api_key):
            raise ProviderNotConfigured(
                "LLM_BASE_URL and LLM_API_KEY required for Qwen text support"
            )
        return cls(
            base_url=base_url,
            api_key=api_key,
            model=model or DEFAULT_MODEL,
            temperature=_env_float(source, "LLM_TEMPERATURE", 0.6),
            max_tokens=_env_int(source, "LLM_MAX_TOKENS", 240),
            read_timeout_s=_env_float(source, "LLM_READ_TIMEOUT_S", 8.0),
        )

    def chat_url(self) -> str:
        return f"{self.base_url}/chat/completions"

    def headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

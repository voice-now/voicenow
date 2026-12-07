"""Registry provider: bind runtime + degradasi bertipe tanpa env AI.

Aturan: pemanggil **tidak** mengimpor adapter vendor. Ia meminta jenis provider
(``llm``/``stt``/``tts``/``realtime``) dan menerima :class:`ProviderNotConfigured`
bila belum ada binding/kredensial — bukan exception liar dan bukan 500.

Default bawaan: ``llm`` (OpenAI-compatible), ``stt`` (faster-whisper server
lokal), dan ``tts`` (Kokoro/Piper lokal). Ketiganya tetap **terdegradasi
bertipe** tanpa env: ``STT_BASE_URL``/``TTS_BASE_URL`` kosong berarti
:class:`ProviderNotConfigured`, bukan adapter setengah jadi. ``realtime`` masih
tanpa implementasi core sampai ada adapter yang dibind eksplisit.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from typing import Any

from src.providers.base import (
    ProviderError,
    ProviderKind,
    ProviderNotConfigured,
    ProviderUnsupported,
)
from src.providers.llm import LLMProvider
from src.providers.stt import STTProvider
from src.providers.tts import TTSProvider

_KINDS: tuple[ProviderKind, ...] = ("llm", "stt", "tts", "realtime")


def _default_llm(registry: ProviderRegistry) -> Any:
    """Adapter OpenAI-compatible bila env AI terisi; selain itu degradasi."""
    from src.providers.openai_compat import OpenAICompatConfig, OpenAICompatProvider

    config = OpenAICompatConfig.from_env(registry.environ)  # ProviderNotConfigured bila kosong
    return OpenAICompatProvider(config)


def _default_stt(registry: ProviderRegistry) -> Any:
    """Adapter STT lokal bila ``STT_BASE_URL`` terisi; selain itu degradasi."""
    from src.providers.local_whisper import LocalWhisperConfig, LocalWhisperSTT

    config = LocalWhisperConfig.from_env(registry.environ)  # ProviderNotConfigured bila kosong
    return LocalWhisperSTT(config)


def _default_tts(registry: ProviderRegistry) -> Any:
    """Adapter TTS lokal bila ``TTS_BASE_URL`` terisi; selain itu degradasi."""
    from src.providers.local_kokoro import LocalKokoroConfig, LocalKokoroTTS

    config = LocalKokoroConfig.from_env(registry.environ)  # ProviderNotConfigured bila kosong
    return LocalKokoroTTS(config)


def _missing(kind: ProviderKind) -> Callable[[ProviderRegistry], Any]:
    def _factory(_registry: ProviderRegistry) -> Any:
        raise ProviderNotConfigured(f"provider {kind} belum dikonfigurasi")

    return _factory


_DEFAULT_FACTORIES: dict[ProviderKind, Callable[[ProviderRegistry], Any]] = {
    "llm": _default_llm,
    "stt": _default_stt,
    "tts": _default_tts,
    "realtime": _missing("realtime"),
}


def _protocol_for(kind: ProviderKind) -> type:
    if kind == "llm":
        return LLMProvider
    if kind == "stt":
        return STTProvider
    if kind == "tts":
        return TTSProvider
    # Impor lazy: realtime mengimpor contracts.d24, yang mengimpor paket ini saat import.
    from src.providers.realtime import RealtimeVoiceProvider

    return RealtimeVoiceProvider


class ProviderRegistry:
    """Binding provider per jenis. ``environ`` bisa diinjek untuk test deterministik."""

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self._bindings: dict[ProviderKind, Any] = {}
        self._environ = environ

    # -- binding ----------------------------------------------------------

    def bind(self, kind: ProviderKind, provider: Any, *, validate: bool = True) -> Any:
        """Bind provider runtime; melempar :class:`ProviderUnsupported` bila tidak cocok."""
        if kind not in _KINDS:
            raise ProviderUnsupported(f"jenis provider tidak dikenal: {kind}")
        if validate and not isinstance(provider, _protocol_for(kind)):
            raise ProviderUnsupported(f"objek tidak memenuhi kontrak provider {kind}")
        self._bindings[kind] = provider
        return provider

    def unbind(self, kind: ProviderKind) -> None:
        self._bindings.pop(kind, None)

    def bound(self, kind: ProviderKind) -> bool:
        return kind in self._bindings

    # -- resolusi ---------------------------------------------------------

    def resolve(self, kind: ProviderKind) -> Any:
        """Provider terikat, atau default, atau :class:`ProviderNotConfigured`."""
        if kind not in _KINDS:
            raise ProviderUnsupported(f"jenis provider tidak dikenal: {kind}")
        if kind in self._bindings:
            return self._bindings[kind]
        return _DEFAULT_FACTORIES[kind](self)

    def resolve_or_none(self, kind: ProviderKind) -> Any | None:
        """Degradasi aman: ``None`` bila belum dikonfigurasi, bukan exception."""
        try:
            return self.resolve(kind)
        except ProviderNotConfigured:
            return None

    def available(self, kind: ProviderKind) -> bool:
        return self.resolve_or_none(kind) is not None

    # -- observability ----------------------------------------------------

    def status(self) -> dict[str, dict[str, Any]]:
        """Ringkasan untuk /health. Tanpa kredensial/URL rahasia."""
        out: dict[str, dict[str, Any]] = {}
        for kind in _KINDS:
            try:
                provider = self.resolve(kind)
            except ProviderError as exc:
                out[kind] = {"configured": False, "reason": str(exc)[:200]}
                continue
            except Exception as exc:
                out[kind] = {"configured": False, "reason": type(exc).__name__}
                continue
            entry: dict[str, Any] = {
                "configured": True,
                "provider": str(getattr(provider, "name", type(provider).__name__)),
            }
            capabilities = getattr(provider, "capabilities", None)
            if callable(capabilities):
                try:
                    entry["capabilities"] = dict(capabilities())
                except Exception:
                    entry["capabilities"] = {}
            out[kind] = entry
        return out

    def env(self, name: str) -> str:
        source = self._environ if self._environ is not None else os.environ
        return str(source.get(name, "") or "")

    @property
    def environ(self) -> Mapping[str, str]:
        """Sumber env efektif (injek atau proses); dipakai factory default."""
        return self._environ if self._environ is not None else os.environ


_REGISTRY: ProviderRegistry | None = None


def get_registry() -> ProviderRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = ProviderRegistry()
    return _REGISTRY


def reset_registry() -> None:
    """Kembalikan singleton ke kosong (dipakai test)."""
    global _REGISTRY
    _REGISTRY = None


def register(kind: ProviderKind, provider: Any, *, validate: bool = True) -> Any:
    return get_registry().bind(kind, provider, validate=validate)


def resolve(kind: ProviderKind) -> Any:
    return get_registry().resolve(kind)


__all__ = [
    "ProviderRegistry",
    "get_registry",
    "register",
    "reset_registry",
    "resolve",
]

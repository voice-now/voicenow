"""Provider registry: runtime bindings + adapter selection via env + typed fallback.

Callers never import a vendor adapter. They ask for a provider kind
(``llm``/``stt``/``tts``/``realtime``) and either get the bound runtime object or a
:class:`ProviderNotConfigured` — not a stray exception and not a 500.

Resolution order per kind: :meth:`ProviderRegistry.bind` →
:meth:`ProviderRegistry.configure` → env ``<KIND>_PROVIDER`` → built-in default.
The ``llm`` adapter's *environment* comes from the single effective model
configuration (:mod:`src.model_config`): an explicit operator ``LLM_*`` wins,
then the owner-saved destination, then the bundled Compose default. An injected
``environ`` is always used verbatim, so tests never read the saved store.
The built-in defaults keep a configuration-free install working exactly as
before (``llm`` = OpenAI-compatible, ``stt`` = local Whisper HTTP, ``tts`` =
local Kokoro HTTP); each still degrades to :class:`ProviderNotConfigured` when
its endpoint/credentials are absent. ``realtime`` has no default: it is active
only when chosen explicitly, so a demo API key cannot silently turn it on.

Known adapter names:

* ``LLM_PROVIDER``: ``openai_compat`` (model ``LLM_MODEL``) or opt-in
  ``anthropic_messages`` (same ``LLM_*`` transport, native Messages wire)
* ``STT_PROVIDER``: ``local_whisper`` (``STT_BASE_URL``)
* ``TTS_PROVIDER``: ``qwen_tts`` (model ``QWEN_TTS_MODEL``), ``local_kokoro`` (``TTS_BASE_URL``)
* ``REALTIME_PROVIDER``: ``qwen_realtime`` (model ``QWEN_REALTIME_MODEL``)

Adapters read their own env. Runtime overrides go through
``configure(kind, model=...)`` or the one-shot ``with_model(kind, model)``.
Providers are rebuilt on every resolve (cheap constructors, no connections) so a
changed selection takes effect immediately.
"""

from __future__ import annotations

import importlib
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

AdapterFactory = Callable[[Mapping[str, str]], Any]


def _adapter(module: str, provider: str, config: str) -> AdapterFactory:
    """Lazy factory: the vendor module is imported only when selected (avoids import cycles)."""

    def build(environ: Mapping[str, str]) -> Any:
        mod = importlib.import_module(f"src.providers.{module}")
        # Config.from_env raises ProviderNotConfigured when credentials are empty.
        return getattr(mod, provider)(getattr(mod, config).from_env(environ))

    return build


_ADAPTERS: dict[ProviderKind, dict[str, AdapterFactory]] = {
    "llm": {
        "openai_compat": _adapter("openai_compat", "OpenAICompatProvider", "OpenAICompatConfig"),
        # Native Anthropic Messages; opt-in via LLM_PROVIDER=anthropic_messages.
        "anthropic_messages": _adapter(
            "anthropic_messages", "AnthropicMessagesProvider", "AnthropicMessagesConfig"
        ),
    },
    "stt": {"local_whisper": _adapter("local_whisper", "LocalWhisperSTT", "LocalWhisperConfig")},
    "tts": {
        "qwen_tts": _adapter("qwen_tts", "QwenTTSProvider", "QwenTTSConfig"),
        "local_kokoro": _adapter("local_kokoro", "LocalKokoroTTS", "LocalKokoroConfig"),
    },
    "realtime": {"qwen_realtime": _adapter("qwen_realtime", "QwenRealtimeProvider", "QwenRealtimeConfig")},
}

# Defaults preserve the pre-existing self-hosted behaviour. `realtime` is absent
# on purpose: it must be selected or bound explicitly.
_DEFAULT_ADAPTER: dict[ProviderKind, str] = {
    "llm": "openai_compat",
    "stt": "local_whisper",
    "tts": "local_kokoro",
}


def _protocol_for(kind: ProviderKind) -> type:
    if kind == "llm":
        return LLMProvider
    if kind == "stt":
        return STTProvider
    if kind == "tts":
        return TTSProvider
    # Lazy import: realtime imports contracts.d24, which imports this package at import time.
    from src.providers.realtime import RealtimeVoiceProvider

    return RealtimeVoiceProvider


class ProviderRegistry:
    """Per-kind provider binding. ``environ`` can be injected for deterministic tests."""

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self._bindings: dict[ProviderKind, Any] = {}
        self._selected: dict[ProviderKind, str] = {}
        self._models: dict[ProviderKind, str] = {}
        self._environ = environ

    @staticmethod
    def _check(kind: ProviderKind) -> None:
        if kind not in _KINDS:
            raise ProviderUnsupported(f"unknown provider kind: {kind}")

    # -- binding ----------------------------------------------------------

    def bind(self, kind: ProviderKind, provider: Any, *, validate: bool = True) -> Any:
        """Bind a runtime provider; raises :class:`ProviderUnsupported` on a protocol mismatch."""
        self._check(kind)
        if validate and not isinstance(provider, _protocol_for(kind)):
            raise ProviderUnsupported(f"object does not satisfy the {kind} provider contract")
        self._bindings[kind] = provider
        return provider

    def unbind(self, kind: ProviderKind) -> None:
        self._bindings.pop(kind, None)

    def bound(self, kind: ProviderKind) -> bool:
        return kind in self._bindings

    def configure(
        self, kind: ProviderKind, provider: str | None = None, *, model: str | None = None
    ) -> None:
        """Choose the adapter/model at runtime (overrides env). ``None`` = back to env.

        A bound instance for this kind is released so the new choice applies.
        """
        self._check(kind)
        if provider is not None and provider not in _ADAPTERS[kind]:
            raise ProviderUnsupported(f"unknown {kind} adapter: {provider}")
        self.unbind(kind)
        for store, value in ((self._selected, provider), (self._models, model)):
            if value:
                store[kind] = value
            else:
                store.pop(kind, None)

    def selected(self, kind: ProviderKind) -> str:
        """Selected adapter name: ``configure()`` → env ``<KIND>_PROVIDER`` → default."""
        self._check(kind)
        # The process LLM selection lives in the effective configuration (the
        # saved row can select Anthropic), not only in raw ``os.environ``.
        source = self._factory_environ(kind)
        return (
            self._selected.get(kind)
            or str(source.get(f"{kind.upper()}_PROVIDER", "") or "").strip().lower()
            or _DEFAULT_ADAPTER.get(kind, "")
        )

    # -- resolution -------------------------------------------------------

    def resolve(self, kind: ProviderKind) -> Any:
        """Bound provider, or the selected adapter, or :class:`ProviderNotConfigured`."""
        self._check(kind)
        if kind in self._bindings:
            return self._bindings[kind]
        name = self.selected(kind)
        if not name:
            raise ProviderNotConfigured(f"provider {kind} is not configured")
        factory = _ADAPTERS[kind].get(name)
        if factory is None:
            # Env typo = typed degradation, not a boot crash.
            raise ProviderNotConfigured(f"provider {kind} '{name}' is not known")
        provider = factory(self._factory_environ(kind))
        model = self._models.get(kind)
        return provider.with_model(model) if model else provider

    def _factory_environ(self, kind: ProviderKind) -> Mapping[str, str]:
        """Environment the adapter reads.

        The process registry resolves the LLM through the single effective
        configuration (operator, then saved, then bundled). An injected
        ``environ`` is an explicit configuration and is always used verbatim, so
        tests and alternate resolvers never touch the saved store. A resolver
        failure degrades to this environment, exactly as before.
        """
        if kind != "llm" or self._environ is not None:
            return self.environ
        try:
            from src.model_config import effective_llm_env

            return effective_llm_env()
        except Exception:  # noqa: BLE001 - a broken store must not break every turn
            return self.environ

    def with_model(self, kind: ProviderKind, model: str) -> Any:
        """Provider ``kind`` with another model, one shot (does not change the selection)."""
        provider = self.resolve(kind)
        swap = getattr(provider, "with_model", None)
        if not callable(swap):
            raise ProviderUnsupported(f"provider {kind} does not support changing models")
        return swap(model)

    def resolve_or_none(self, kind: ProviderKind) -> Any | None:
        """Safe degradation: ``None`` when unconfigured, not an exception."""
        try:
            return self.resolve(kind)
        except ProviderNotConfigured:
            return None

    def available(self, kind: ProviderKind) -> bool:
        return self.resolve_or_none(kind) is not None

    # -- observability ----------------------------------------------------

    def status(self) -> dict[str, dict[str, Any]]:
        """Summary for /health. No credentials or secret URLs."""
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
        """Effective env source (injected or process); used by the default factory."""
        return self._environ if self._environ is not None else os.environ


_REGISTRY: ProviderRegistry | None = None


def get_registry() -> ProviderRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = ProviderRegistry()
    return _REGISTRY


def reset_registry() -> None:
    """Return the singleton to an empty state (used by tests)."""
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

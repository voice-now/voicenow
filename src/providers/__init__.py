"""Kontrak provider netral vendor + registry resolusi.

Impor yang disarankan::

    from src.providers import LLMProvider, ProviderNotConfigured
    from src.providers.registry import get_registry

Tipe realtime sengaja diekspor lazy lewat ``__getattr__``: modul
``src.providers.realtime`` mengimpor ``src.contracts.d24``, sementara ``d24``
mengimpor default vendor dari paket ini — impor eager akan membuat siklus.
"""

from __future__ import annotations

from typing import Any

from src.providers.base import (
    AgentReply,
    AudioClip,
    ProviderAuthError,
    ProviderError,
    ProviderKind,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUnsupported,
    Usage,
)
from src.providers.local_kokoro import LocalKokoroConfig, LocalKokoroTTS
from src.providers.local_whisper import LocalWhisperConfig, LocalWhisperSTT
from src.providers.llm import (
    LLMDelta,
    LLMMessage,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMToolCall,
    LLMToolSpec,
    Role,
)
from src.providers.registry import (
    ProviderRegistry,
    get_registry,
    register,
    reset_registry,
    resolve,
)
from src.providers.stt import STTProvider, STTRequest, Transcript, TranscriptSegment
from src.providers.tts import TTS_MIME, TTSFormat, TTSProvider, TTSRequest, TTSResult, VoiceSpec

_REALTIME_EXPORTS = frozenset(
    {
        "RealtimeEvent",
        "RealtimeEventType",
        "RealtimeSession",
        "RealtimeSessionConfig",
        "RealtimeVoiceProvider",
    }
)


def __getattr__(name: str) -> Any:
    if name in _REALTIME_EXPORTS:
        from src.providers import realtime

        return getattr(realtime, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "AgentReply",
    "AudioClip",
    "LLMDelta",
    "LLMMessage",
    "LLMProvider",
    "LLMRequest",
    "LLMResponse",
    "LLMToolCall",
    "LLMToolSpec",
    "LocalKokoroConfig",
    "LocalKokoroTTS",
    "LocalWhisperConfig",
    "LocalWhisperSTT",
    "ProviderAuthError",
    "ProviderError",
    "ProviderKind",
    "ProviderNotConfigured",
    "ProviderRateLimited",
    "ProviderRegistry",
    "ProviderTimeout",
    "ProviderUnavailable",
    "ProviderUnsupported",
    "Role",
    "STTProvider",
    "STTRequest",
    "TTS_MIME",
    "TTSFormat",
    "TTSProvider",
    "TTSRequest",
    "TTSResult",
    "Transcript",
    "TranscriptSegment",
    "Usage",
    "VoiceSpec",
    "get_registry",
    "register",
    "reset_registry",
    "resolve",
]

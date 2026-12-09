"""Voice, speaking-pause, and queue settings for a tenant agent."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final, Literal

from .constants import DEFAULT_TTS_MODEL
from .validation import _number, _require_text

# ---------------------------------------------------------------------------
# Suara, jeda bicara, dan antrean
# ---------------------------------------------------------------------------

TtsStyleCode = Literal["ramah", "cepat", "sabar"]


@dataclass(frozen=True, slots=True)
class TtsStylePreset:
    code: str
    label_id: str
    description_id: str
    stability: float
    speed: float
    similarity_boost: float
    expressive_mode: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label_id,
            "description": self.description_id,
            "speed": self.speed,
        }


TTS_STYLE_PRESETS: Final = MappingProxyType(
    {
        "ramah": TtsStylePreset(
            code="ramah",
            label_id="Ramah & Santai",
            description_id="Nada hangat dan tidak terburu-buru.",
            stability=0.45,
            speed=0.95,
            similarity_boost=0.75,
            expressive_mode=True,
        ),
        "cepat": TtsStylePreset(
            code="cepat",
            label_id="Cepat & Profesional",
            description_id="Ringkas dan sigap untuk bisnis dengan banyak panggilan.",
            stability=0.35,
            speed=1.10,
            similarity_boost=0.70,
            expressive_mode=True,
        ),
        "sabar": TtsStylePreset(
            code="sabar",
            label_id="Sabar & Jelas",
            description_id="Artikulasi jelas untuk pelanggan yang butuh penjelasan.",
            stability=0.65,
            speed=0.90,
            similarity_boost=0.80,
            expressive_mode=False,
        ),
    }
)


@dataclass(frozen=True, slots=True)
class AudioConfig:
    voice_id: str
    voice_name: str = ""
    style: str = "ramah"
    speed: float | None = None
    stability: float | None = None

    def __post_init__(self) -> None:
        _require_text(self.voice_id, "Agent voice", max_len=120)
        if self.style not in TTS_STYLE_PRESETS:
            raise ValueError("unknown speaking style")
        if self.speed is not None:
            object.__setattr__(
                self,
                "speed",
                _number(self.speed, "Kecepatan bicara", low=0.7, high=1.2),
            )
        if self.stability is not None:
            object.__setattr__(
                self,
                "stability",
                _number(self.stability, "Ketenangan suara", low=0.0, high=1.0),
            )

    @property
    def preset(self) -> TtsStylePreset:
        return TTS_STYLE_PRESETS[self.style]

    def to_tts_payload(self) -> dict[str, Any]:
        preset = self.preset
        return {
            "voice_id": self.voice_id,
            "model_id": DEFAULT_TTS_MODEL,
            "stability": float(self.stability if self.stability is not None else preset.stability),
            "similarity_boost": preset.similarity_boost,
            "speed": float(self.speed if self.speed is not None else preset.speed),
            "expressive_mode": preset.expressive_mode,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "voice_id": self.voice_id,
            "voice_name": self.voice_name,
            "style": self.style,
            "speed": self.speed,
            "stability": self.stability,
        }


_TURN_EAGERNESS: Final = MappingProxyType(
    {"santai": "patient", "normal": "normal", "sigap": "eager"}
)


@dataclass(frozen=True, slots=True)
class TurnConfig:
    style: str = "normal"
    turn_timeout_s: float = 7.0
    noisy_environment_detection: bool = False
    soft_timeout_enabled: bool = True

    def __post_init__(self) -> None:
        if self.style not in _TURN_EAGERNESS:
            raise ValueError("unknown speech pause style")
        object.__setattr__(
            self,
            "turn_timeout_s",
            _number(
                self.turn_timeout_s,
                "Batas tunggu jawaban",
                low=3.0,
                high=15.0,
                unit=" detik",
            ),
        )

    def to_payload(self) -> dict[str, Any]:
        return {
            "turn_eagerness": _TURN_EAGERNESS[self.style],
            "turn_timeout": float(self.turn_timeout_s),
            "noisy_environment_detection": bool(self.noisy_environment_detection),
            "soft_timeout_config": {"enabled": bool(self.soft_timeout_enabled)},
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "style": self.style,
            "turn_timeout_s": float(self.turn_timeout_s),
            "noisy_environment_detection": bool(self.noisy_environment_detection),
            "soft_timeout_enabled": bool(self.soft_timeout_enabled),
        }


@dataclass(frozen=True, slots=True)
class QueueConfig:
    enabled: bool = False
    wait_timeout_seconds: int = 60
    hold_audio: str = "none"
    hold_audio_url: str = ""

    def __post_init__(self) -> None:
        if self.hold_audio not in ("none", "default", "custom"):
            raise ValueError("unknown hold audio kind")
        seconds = _number(
            self.wait_timeout_seconds,
            "Batas waktu tunggu",
            low=15,
            high=300,
            unit=" detik",
        )
        if int(seconds) != seconds:
            raise ValueError("the wait timeout must be a whole number of seconds")
        object.__setattr__(self, "wait_timeout_seconds", int(seconds))
        if self.hold_audio == "custom":
            url = (self.hold_audio_url or "").strip()
            if not url.startswith("https://"):
                raise ValueError("custom hold audio must use an HTTPS address")
            if len(url) > 2048:
                raise ValueError("the hold audio address is too long")
            object.__setattr__(self, "hold_audio_url", url)

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "enabled": bool(self.enabled),
            "wait_timeout_seconds": int(self.wait_timeout_seconds),
        }
        if self.hold_audio == "default":
            payload["hold_audio"] = {"type": "default"}
        elif self.hold_audio == "custom":
            payload["hold_audio"] = {"type": "custom", "url": self.hold_audio_url}
        return payload

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "wait_timeout_seconds": int(self.wait_timeout_seconds),
            "hold_audio": self.hold_audio,
            "hold_audio_url": self.hold_audio_url,
        }

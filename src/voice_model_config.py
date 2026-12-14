"""Owner-saved Voice AI credentials for two roles: voice notes and calls.

One tenant-scoped row per role (``public.tenant_voice_ai_configs``). The
browser can only name server-defined preset ids, bounded model/voice ids and
an optional write-only API key. A preset owns its protocol and base URL, so the
API is never an open proxy and no URL is ever accepted from (or returned to)
the browser.

Key handling is the same cipher as the chat model setup
(:mod:`src.model_credentials`): only Fernet ciphertext reaches Postgres, and a
plain key is never returned. A saved ciphertext is reused **only** when the
role's provider id is unchanged and the incoming key is omitted/blank; switching
a destination clears the old ciphertext so it cannot be sent to a new host.

The two roles are deliberately honest about capability:

* ``voice_note`` is a real runtime path: :func:`effective_voice_note_env`
  returns the STT/TTS/LLM environment for a voice note, and an operator-managed
  environment still wins.
* ``voice_call`` stores configuration only. Live WhatsApp Calling audio is not
  implemented, so :func:`status_snapshot` reports
  ``transport_ready: false`` from the live ``meta_voice.calling_status()``
  (never a stored promise).

No response from this module contains a URL, a key, a ciphertext or raw
upstream/exception text.
"""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any

from src import model_config, model_credentials
from src.control_plane import db
from src.model_profiles import (
    ANTHROPIC_PROTOCOL,
    ProviderPreset,
    advanced_profiles,
    advanced_profiles_enabled,
)

ROLE_VOICE_NOTE = "voice_note"
ROLE_VOICE_CALL = "voice_call"
ROLES = (ROLE_VOICE_NOTE, ROLE_VOICE_CALL)

ARCHITECTURE_CASCADE = "cascade"
ARCHITECTURE_SPEECH_TO_SPEECH = "speech_to_speech"
ARCHITECTURES = (ARCHITECTURE_CASCADE, ARCHITECTURE_SPEECH_TO_SPEECH)

LLM_MODE_CHAT = "use_chat_model"
LLM_MODE_CUSTOM = "custom"
LLM_MODES = (LLM_MODE_CHAT, LLM_MODE_CUSTOM)

#: Same bounded model id as the chat setup.
MODEL_PATTERN = model_config.MODEL_PATTERN
#: Voice ids are provider-defined short names, never a path or URL.
VOICE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")

BUNDLED_STT_URL = "http://stt:8080/v1"
BUNDLED_TTS_URL = "http://tts:8880/v1"
DASHSCOPE_TTS_URL = "https://dashscope.aliyuncs.com/api/v1"
OPENAI_REALTIME_URL = "wss://api.openai.com/v1/realtime"
GEMINI_LIVE_URL = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
QWEN_REALTIME_URL = "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"

_KEY_RE = model_config.KEY_PATTERN


class VoiceConfigError(ValueError):
    """A validation refusal with a bounded, owner-safe code and sentence."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class VoiceStoreError(RuntimeError):
    """The saved voice configuration store is unavailable. Safe for a boundary."""


@dataclass(frozen=True, slots=True)
class VoicePreset:
    """A server-defined destination. Never a browser-supplied URL."""

    id: str
    requires_key: bool
    default_model: str
    base_url: str
    is_local: bool = False
    default_voice: str = ""
    protocol: str = "openai_compat"
    catalog: str = "openai_models"
    api_version: str = ""

    def public(self, *, voice: bool = False) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "id": self.id,
            "requires_key": self.requires_key,
            "default_model": self.default_model,
            "is_local": self.is_local,
        }
        if voice:
            entry["default_voice"] = self.default_voice
        return entry


STT_PRESETS: dict[str, VoicePreset] = {
    "bundled_whisper": VoicePreset(
        id="bundled_whisper",
        requires_key=False,
        default_model="whisper-1",
        base_url=BUNDLED_STT_URL,
        is_local=True,
    ),
    "openai_stt": VoicePreset(
        id="openai_stt",
        requires_key=True,
        default_model="whisper-1",
        base_url="https://api.openai.com/v1",
    ),
    "gemini_stt": VoicePreset(
        id="gemini_stt",
        requires_key=True,
        default_model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
    ),
}

TTS_PRESETS: dict[str, VoicePreset] = {
    "bundled_kokoro": VoicePreset(
        id="bundled_kokoro",
        requires_key=False,
        default_model="kokoro",
        base_url=BUNDLED_TTS_URL,
        is_local=True,
        default_voice="af_heart",
    ),
    "openai_tts": VoicePreset(
        id="openai_tts",
        requires_key=True,
        default_model="tts-1",
        base_url="https://api.openai.com/v1",
        default_voice="alloy",
    ),
    "qwen_tts": VoicePreset(
        id="qwen_tts",
        requires_key=True,
        default_model="qwen-audio-3.1-tts-plus",
        base_url=DASHSCOPE_TTS_URL,
        default_voice="longanlingxin_v3.1",
    ),
    "minimax_tts": VoicePreset(
        id="minimax_tts",
        requires_key=True,
        default_model="speech-2.8-hd",
        base_url="https://api.minimax.io/v1",
        default_voice="English_expressive_narrator",
    ),
}

REALTIME_PRESETS: dict[str, VoicePreset] = {
    "openai_realtime": VoicePreset(
        id="openai_realtime",
        requires_key=True,
        default_model="gpt-4o-realtime-preview",
        base_url=OPENAI_REALTIME_URL,
        default_voice="alloy",
    ),
    "gemini_live": VoicePreset(
        id="gemini_live",
        requires_key=True,
        default_model="gemini-2.0-flash-live-001",
        base_url=GEMINI_LIVE_URL,
        default_voice="Puck",
    ),
    "qwen_realtime": VoicePreset(
        id="qwen_realtime",
        requires_key=True,
        default_model="qwen-audio-3.1-realtime-flash",
        base_url=QWEN_REALTIME_URL,
        default_voice="longanlingxin_v3.1",
    ),
}

#: Every built-in chat preset is selectable for a custom voice-note LLM. The
#: two ``custom_*`` templates are deliberately absent: this API never accepts a
#: browser URL, so an owner-configurable chat endpoint is chosen in the chat
#: setup and reused through ``use_chat_model``.
_CHAT_PRESET_IDS = (
    "bundled_ollama",
    "openai",
    "anthropic",
    "gemini",
    "opencode_go",
    "kimi_coding",
    "kimi_api",
    "minimax",
    "qwen",
    "deepseek",
)


def _chat_voice_presets(environ: Mapping[str, str] | None = None) -> dict[str, VoicePreset]:
    """The chat destinations, reused for a custom voice-note LLM."""
    out: dict[str, VoicePreset] = {}
    for preset_id in _CHAT_PRESET_IDS:
        preset = model_config.PRESETS.get(preset_id)
        if preset is not None:
            out[preset_id] = _voice_preset_from_provider(preset)
    if advanced_profiles_enabled(environ):
        try:
            profiles = advanced_profiles(environ)
        except Exception:  # noqa: BLE001 - a malformed operator list degrades to none
            profiles = {}
        for preset_id, preset in profiles.items():
            out[preset_id] = _voice_preset_from_provider(preset)
    return out


def _voice_preset_from_provider(preset: ProviderPreset) -> VoicePreset:
    return VoicePreset(
        id=preset.id,
        requires_key=preset.requires_key,
        default_model=preset.default_model,
        base_url=preset.base_url,
        is_local=preset.is_local,
        protocol=preset.protocol,
        catalog=preset.catalog,
        api_version=preset.api_version,
    )


def llm_presets(environ: Mapping[str, str] | None = None) -> dict[str, VoicePreset]:
    """``use_chat_model`` first, then the explicit destinations."""
    presets: dict[str, VoicePreset] = {
        "use_chat_model": VoicePreset(
            id="use_chat_model",
            requires_key=False,
            default_model="",
            base_url="",
        )
    }
    presets.update(_chat_voice_presets(environ))
    return presets


def presets_public(environ: Mapping[str, str] | None = None) -> dict[str, list[dict[str, Any]]]:
    """The owner form's preset lists. No URL, no key, no secret."""
    return {
        "stt": [preset.public() for preset in STT_PRESETS.values()],
        "tts": [preset.public(voice=True) for preset in TTS_PRESETS.values()],
        "realtime": [preset.public(voice=True) for preset in REALTIME_PRESETS.values()],
        "llm": [preset.public() for preset in llm_presets(environ).values()],
    }


@dataclass(frozen=True, slots=True)
class VoiceRow:
    """One saved row. Ciphertext fields stay inside this module."""

    tenant_id: str
    role: str
    architecture: str = ARCHITECTURE_CASCADE
    whatsapp_call_enabled: bool = False
    voice_call_enabled: bool = False
    voice_note_enabled: bool = True
    llm_mode: str = LLM_MODE_CHAT
    llm_provider_id: str = ""
    llm_model: str = ""
    llm_key_ciphertext: str = ""
    stt_provider_id: str = ""
    stt_model: str = ""
    stt_key_ciphertext: str = ""
    tts_provider_id: str = ""
    tts_model: str = ""
    tts_voice: str = ""
    tts_key_ciphertext: str = ""
    realtime_provider_id: str = ""
    realtime_model: str = ""
    realtime_voice: str = ""
    realtime_key_ciphertext: str = ""
    updated_at: str = ""

    def as_values(self) -> dict[str, Any]:
        return {field.name: getattr(self, field.name) for field in fields(self)}


_COLUMNS = tuple(
    field.name
    for field in fields(VoiceRow)
    if field.name not in ("tenant_id", "role", "updated_at")
)

_LOCK = threading.Lock()


def _clean(value: object) -> str:
    return str(value or "").strip()


def _bool(value: object, default: bool = False) -> bool:
    return value if isinstance(value, bool) else default


def _json_line(text: str) -> dict[str, Any]:
    if not text or not text.strip():
        return {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        import json

        try:
            value = json.loads(line)
        except (ValueError, TypeError):
            return {}
        return value if isinstance(value, dict) else {}
    return {}


def _row_from_json(payload: Mapping[str, Any]) -> VoiceRow:
    def text(name: str) -> str:
        return _clean(payload.get(name))

    architecture = text("architecture") or ARCHITECTURE_CASCADE
    if architecture not in ARCHITECTURES:
        architecture = ARCHITECTURE_CASCADE
    llm_mode = text("llm_mode") or LLM_MODE_CHAT
    if llm_mode not in LLM_MODES:
        llm_mode = LLM_MODE_CHAT
    return VoiceRow(
        tenant_id=text("tenant_id"),
        role=text("role"),
        architecture=architecture,
        whatsapp_call_enabled=_bool(payload.get("whatsapp_call_enabled")),
        voice_call_enabled=_bool(payload.get("voice_call_enabled")),
        voice_note_enabled=_bool(payload.get("voice_note_enabled"), True),
        llm_mode=llm_mode,
        llm_provider_id=text("llm_provider_id"),
        llm_model=text("llm_model"),
        llm_key_ciphertext=text("llm_key_ciphertext"),
        stt_provider_id=text("stt_provider_id"),
        stt_model=text("stt_model"),
        stt_key_ciphertext=text("stt_key_ciphertext"),
        tts_provider_id=text("tts_provider_id"),
        tts_model=text("tts_model"),
        tts_voice=text("tts_voice"),
        tts_key_ciphertext=text("tts_key_ciphertext"),
        realtime_provider_id=text("realtime_provider_id"),
        realtime_model=text("realtime_model"),
        realtime_voice=text("realtime_voice"),
        realtime_key_ciphertext=text("realtime_key_ciphertext"),
        updated_at=text("updated_at"),
    )


def _read_row(tenant_id: str, role: str) -> VoiceRow | None:
    """Read one saved row. Ciphertext only; never logs or returns the key."""
    if not tenant_id or role not in ROLES:
        return None
    sql = f"""
        select coalesce(json_build_object(
                 'tenant_id', tenant_id::text,
                 'role', role,
                 'architecture', architecture,
                 'whatsapp_call_enabled', whatsapp_call_enabled,
                 'voice_call_enabled', voice_call_enabled,
                 'voice_note_enabled', voice_note_enabled,
                 'llm_mode', llm_mode,
                 'llm_provider_id', llm_provider_id,
                 'llm_model', llm_model,
                 'llm_key_ciphertext', llm_key_ciphertext,
                 'stt_provider_id', stt_provider_id,
                 'stt_model', stt_model,
                 'stt_key_ciphertext', stt_key_ciphertext,
                 'tts_provider_id', tts_provider_id,
                 'tts_model', tts_model,
                 'tts_voice', tts_voice,
                 'tts_key_ciphertext', tts_key_ciphertext,
                 'realtime_provider_id', realtime_provider_id,
                 'realtime_model', realtime_model,
                 'realtime_voice', realtime_voice,
                 'realtime_key_ciphertext', realtime_key_ciphertext,
                 'updated_at', to_char(updated_at at time zone 'UTC',
                                       'YYYY-MM-DD"T"HH24:MI:SS"Z"')
               )::text, '')
          from public.tenant_voice_ai_configs
         where tenant_id = {db.sql_literal(tenant_id)}::uuid
           and role = {db.sql_literal(role)}
    """
    try:
        raw = db.psql_service(sql)
    except Exception as exc:  # noqa: BLE001 - typed boundary below
        raise VoiceStoreError("voice configuration store unavailable") from exc
    payload = _json_line(raw)
    return _row_from_json(payload) if payload else None


def load_row(tenant_id: str | None, role: str) -> VoiceRow | None:
    """Saved row for one role, or ``None`` when unset/unavailable tenant."""
    if not tenant_id or role not in ROLES:
        return None
    try:
        return _read_row(tenant_id, role)
    except VoiceStoreError:
        return None


def invalidate_cache() -> None:
    """Compatibility hook. No process cache is kept; rows are read directly."""
    with _LOCK:
        return None


def _encrypt(value: str) -> str:
    try:
        return model_credentials.encrypt_secret(value)
    except model_credentials.CredentialStorageError as exc:
        raise VoiceConfigError(
            "storage_unavailable",
            "Secure key storage is unavailable on this server. Ask the operator to set "
            "MODEL_CONFIG_ENCRYPTION_KEY or JWT_SECRET.",
        ) from exc


def _decrypt(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return model_credentials.decrypt_secret(ciphertext)
    except model_credentials.CredentialStorageError:
        return ""


def _key_hint(ciphertext: str) -> str:
    plain = _decrypt(ciphertext)
    return model_credentials.key_hint(plain) if plain else ""


def _existing_field(existing: VoiceRow | None, name: str, default: Any = "") -> Any:
    return getattr(existing, name, default) if existing is not None else default


def _reject_model(value: str, label: str) -> None:
    if not MODEL_PATTERN.fullmatch(value):
        raise VoiceConfigError(
            "invalid_model",
            f"Use a model name with letters, numbers, dots, slashes, colons or dashes for {label}.",
        )


def _reject_voice(value: str) -> None:
    if value and not VOICE_PATTERN.fullmatch(value):
        raise VoiceConfigError(
            "invalid_voice",
            "Use a voice name with letters, numbers, dots, colons or dashes.",
        )


#: Mapped chat provider ids whose verified saved key may satisfy matching
#: native speech presets when saving voice credentials without re-typing it.
_SHARED_CHAT_PROVIDER: dict[str, str] = {
    "openai_realtime": "openai",
    "openai_stt": "openai",
    "openai_tts": "openai",
    "gemini_live": "gemini",
    "gemini_stt": "gemini",
    "qwen_realtime": "qwen",
    "qwen_tts": "qwen",
}


def _saved_chat_ciphertext(tenant_id: str | None, chat_provider_id: str) -> str:
    """Return encrypted chat key only when the saved chat preset matches vendor and tenant."""
    try:
        saved = model_config.load_saved_config()
    except Exception:  # noqa: BLE001 - network/DB-free callers treat store outage as absent
        return ""
    if saved is None or not _clean(saved.api_key_ciphertext):
        return ""
    if tenant_id and _clean(saved.tenant_id) != _clean(tenant_id):
        return ""
    chat_id, _ = model_config.parse_stored_provider_id(saved.provider_id)
    if chat_id != chat_provider_id:
        return ""
    return _clean(saved.api_key_ciphertext)


def _resolve_key(
    *,
    preset: VoicePreset,
    existing: VoiceRow | None,
    prefix: str,
    raw_key: object,
    tenant_id: str | None = None,
) -> str:
    """Ciphertext for one destination; reuses only the same destination's key."""
    incoming = _clean(raw_key)
    same_destination = _clean(_existing_field(existing, f"{prefix}_provider_id")) == preset.id
    if incoming:
        if not _KEY_RE.fullmatch(incoming):
            raise VoiceConfigError(
                "invalid_key_format",
                "The API key contains characters that cannot be sent safely.",
            )
        return _encrypt(incoming)
    saved = _clean(_existing_field(existing, f"{prefix}_key_ciphertext"))
    if same_destination and saved:
        return saved
    if preset.requires_key and prefix in ("realtime", "stt", "tts"):
        shared_chat = _SHARED_CHAT_PROVIDER.get(preset.id)
        if shared_chat:
            inherited = _saved_chat_ciphertext(tenant_id, shared_chat)
            if inherited:
                return inherited
    if preset.requires_key:
        raise VoiceConfigError("key_required", "Enter an API key for this provider.")
    # A switched destination never inherits the previous ciphertext.
    return ""


def _group(
    *,
    prefix: str,
    presets: Mapping[str, VoicePreset],
    payload: Mapping[str, Any],
    existing: VoiceRow | None,
    label: str,
    required: bool,
    voice: bool = False,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    provider_id = _clean(payload.get(f"{prefix}_provider_id"))
    if not provider_id:
        saved_provider = _clean(_existing_field(existing, f"{prefix}_provider_id"))
        if existing is not None and saved_provider:
            # An omitted optional leg keeps its saved destination. The save still
            # validates completeness below, so this cannot store a half row.
            return {
                f"{prefix}_provider_id": saved_provider,
                f"{prefix}_model": _clean(_existing_field(existing, f"{prefix}_model")),
                f"{prefix}_key_ciphertext": _clean(
                    _existing_field(existing, f"{prefix}_key_ciphertext")
                ),
                **(
                    {f"{prefix}_voice": _clean(_existing_field(existing, f"{prefix}_voice"))}
                    if voice
                    else {}
                ),
            }
        if required:
            raise VoiceConfigError("unknown_provider", f"Choose an allowed {label} provider.")
        return {}
    preset = presets.get(provider_id)
    if preset is None:
        raise VoiceConfigError("unknown_provider", f"Choose an allowed {label} provider.")
    model = _clean(payload.get(f"{prefix}_model")) or preset.default_model
    if not model:
        raise VoiceConfigError("invalid_model", f"Enter a model for {label}.")
    _reject_model(model, label)
    values: dict[str, Any] = {
        f"{prefix}_provider_id": provider_id,
        f"{prefix}_model": model,
        f"{prefix}_key_ciphertext": _resolve_key(
            preset=preset,
            existing=existing,
            prefix=prefix,
            raw_key=payload.get(f"{prefix}_api_key"),
            tenant_id=tenant_id,
        ),
    }
    if voice:
        voice_value = _clean(payload.get(f"{prefix}_voice")) or preset.default_voice
        _reject_voice(voice_value)
        values[f"{prefix}_voice"] = voice_value
    return values


def _llm_values(
    payload: Mapping[str, Any],
    existing: VoiceRow | None,
    environ: Mapping[str, str] | None,
) -> dict[str, Any]:
    mode = _clean(payload.get("llm_mode")) or _clean(
        _existing_field(existing, "llm_mode", LLM_MODE_CHAT)
    )
    if mode not in LLM_MODES:
        raise VoiceConfigError("invalid_llm_mode", "Choose the saved chat model or a custom model.")
    if mode == LLM_MODE_CHAT:
        return {
            "llm_mode": LLM_MODE_CHAT,
            "llm_provider_id": "",
            "llm_model": "",
            "llm_key_ciphertext": "",
        }
    provider_id = _clean(payload.get("llm_provider_id")) or _clean(
        _existing_field(existing, "llm_provider_id")
    )
    presets = llm_presets(environ)
    preset = presets.get(provider_id)
    if preset is None or provider_id == "use_chat_model":
        raise VoiceConfigError("unknown_provider", "Choose an allowed voice LLM provider.")
    model = _clean(payload.get("llm_model")) or _clean(
        _existing_field(existing, "llm_model")
    ) or preset.default_model
    if not model:
        raise VoiceConfigError("invalid_model", "Enter a model for the voice LLM.")
    _reject_model(model, "the voice LLM")
    return {
        "llm_mode": LLM_MODE_CUSTOM,
        "llm_provider_id": provider_id,
        "llm_model": model,
        "llm_key_ciphertext": _resolve_key(
            preset=preset,
            existing=existing,
            prefix="llm",
            raw_key=payload.get("llm_api_key"),
        ),
    }


def _flags(payload: Mapping[str, Any], existing: VoiceRow | None) -> dict[str, Any]:
    return {
        "whatsapp_call_enabled": _bool(
            payload.get("whatsapp_call_enabled"),
            _bool(_existing_field(existing, "whatsapp_call_enabled")),
        ),
        "voice_call_enabled": _bool(
            payload.get("voice_call_enabled"),
            _bool(_existing_field(existing, "voice_call_enabled")),
        ),
        "voice_note_enabled": _bool(
            payload.get("voice_note_enabled"),
            _bool(_existing_field(existing, "voice_note_enabled"), True),
        ),
    }


def prepare_values(
    role: str,
    payload: Mapping[str, Any],
    existing: VoiceRow | None = None,
    environ: Mapping[str, str] | None = None,
    *,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """Validate a save payload and return the complete row values.

    Raises :class:`VoiceConfigError` before anything is written. A blank key
    reuses the saved ciphertext only for the same provider id (or matching
    saved chat provider for native speech presets).
    """
    owner_tenant = tenant_id or (_clean(existing.tenant_id) if existing is not None else "") or None
    if role not in ROLES:
        raise VoiceConfigError("invalid_role", "Choose the voice note or voice call role.")
    k = (
        {
            "architecture": _existing_field(existing, "architecture", ARCHITECTURE_CASCADE),
            **{
                name: _existing_field(existing, name, "")
                for name in (
                    "llm_mode",
                    "llm_provider_id",
                    "llm_model",
                    "llm_key_ciphertext",
                    "realtime_provider_id",
                    "realtime_model",
                    "realtime_voice",
                    "realtime_key_ciphertext",
                    "stt_provider_id",
                    "stt_model",
                    "stt_key_ciphertext",
                    "tts_provider_id",
                    "tts_model",
                    "tts_voice",
                    "tts_key_ciphertext",
                )
            },
        }
        if existing is not None
        else {
            "architecture": ARCHITECTURE_CASCADE,
            "llm_mode": LLM_MODE_CHAT,
            "llm_provider_id": "",
            "llm_model": "",
            "llm_key_ciphertext": "",
            "realtime_provider_id": "",
            "realtime_model": "",
            "realtime_voice": "",
            "realtime_key_ciphertext": "",
            "stt_provider_id": "",
            "stt_model": "",
            "stt_key_ciphertext": "",
            "tts_provider_id": "",
            "tts_model": "",
            "tts_voice": "",
            "tts_key_ciphertext": "",
        }
    )
    values: dict[str, Any] = dict(k)
    values.update(_flags(payload, existing))
    values.update(_llm_values(payload, existing, environ))
    if role == ROLE_VOICE_NOTE:
        values["architecture"] = ARCHITECTURE_CASCADE
        values["voice_call_enabled"] = False
        values.update(
            _group(
                prefix="stt",
                presets=STT_PRESETS,
                payload=payload,
                existing=existing,
                label="speech-to-text",
                required=True,
                tenant_id=owner_tenant,
            )
        )
        values.update(
            _group(
                prefix="tts",
                presets=TTS_PRESETS,
                payload=payload,
                existing=existing,
                label="text-to-speech",
                required=True,
                voice=True,
                tenant_id=owner_tenant,
            )
        )
        _require_complete(role, values)
        return values
    architecture = _clean(payload.get("architecture")) or values["architecture"]
    if architecture not in ARCHITECTURES:
        raise VoiceConfigError("invalid_architecture", "Choose cascade or speech-to-speech calls.")
    values["architecture"] = architecture
    if architecture == ARCHITECTURE_SPEECH_TO_SPEECH:
        values.update(
            _group(
                prefix="realtime",
                presets=REALTIME_PRESETS,
                payload=payload,
                existing=existing,
                label="realtime speech-to-speech",
                required=True,
                voice=True,
                tenant_id=owner_tenant,
            )
        )
    elif _clean(payload.get("realtime_provider_id")):
        values.update(
            _group(
                prefix="realtime",
                presets=REALTIME_PRESETS,
                payload=payload,
                existing=existing,
                label="realtime speech-to-speech",
                required=True,
                voice=True,
                tenant_id=owner_tenant,
            )
        )
    if architecture == ARCHITECTURE_CASCADE:
        values.update(
            _group(
                prefix="stt",
                presets=STT_PRESETS,
                payload=payload,
                existing=existing,
                label="speech-to-text",
                required=False,
                tenant_id=owner_tenant,
            )
        )
        values.update(
            _group(
                prefix="tts",
                presets=TTS_PRESETS,
                payload=payload,
                existing=existing,
                label="text-to-speech",
                required=False,
                voice=True,
                tenant_id=owner_tenant,
            )
        )
    elif _clean(payload.get("stt_provider_id")):
        values.update(
            _group(
                prefix="stt",
                presets=STT_PRESETS,
                payload=payload,
                existing=existing,
                label="speech-to-text",
                required=False,
                tenant_id=owner_tenant,
            )
        )
    _require_complete(role, values)
    return values


def _require_complete(role: str, values: Mapping[str, Any]) -> None:
    """Refuse a row that would claim a role without its required legs."""
    if role == ROLE_VOICE_NOTE:
        missing = [
            label
            for label, prefix in (("speech-to-text", "stt"), ("text-to-speech", "tts"))
            if not _clean(values.get(f"{prefix}_provider_id"))
            or not _clean(values.get(f"{prefix}_model"))
        ]
    elif _clean(values.get("architecture")) == ARCHITECTURE_SPEECH_TO_SPEECH:
        missing = [
            "realtime speech-to-speech"
            if not _clean(values.get("realtime_provider_id"))
            or not _clean(values.get("realtime_model"))
            else None
        ]
    else:
        missing = [
            label
            for label, prefix in (("speech-to-text", "stt"), ("text-to-speech", "tts"))
            if not _clean(values.get(f"{prefix}_provider_id"))
            or not _clean(values.get(f"{prefix}_model"))
        ]
    missing = [label for label in missing if label]
    if missing:
        raise VoiceConfigError(
            "incomplete_configuration",
            "Choose a provider and model for " + ", ".join(missing) + ".",
        )


def _upsert_row(tenant_id: str, role: str, values: Mapping[str, Any], actor_id: str) -> None:
    inserts = {
        "tenant_id": db.sql_literal(tenant_id) + "::uuid",
        "role": db.sql_literal(role),
        "updated_by": db.sql_literal(actor_id or None) + "::uuid"
        if actor_id
        else "NULL",
    }
    columns: list[str] = []
    for name in _COLUMNS:
        if name not in values:
            continue
        columns.append(name)
        inserts[name] = db.sql_literal(values[name])
    columns.extend(("updated_by", "updated_at"))
    inserts["updated_at"] = "now()"
    all_columns = ["tenant_id", "role", *columns]
    row_values = [inserts[name] for name in all_columns]
    update_columns = list(dict.fromkeys([*columns, "updated_at"]))
    updates = ", ".join(
        f"{name} = excluded.{name}" for name in update_columns if name != "tenant_id"
    )
    sql = f"""
        insert into public.tenant_voice_ai_configs ({", ".join(all_columns)})
        values ({", ".join(row_values)})
        on conflict (tenant_id, role) do update set {updates}
    """
    try:
        db.psql_service(sql)
    except Exception as exc:  # noqa: BLE001 - typed boundary below
        raise VoiceStoreError("voice configuration store unavailable") from exc


def save_config(
    tenant_id: str, role: str, values: Mapping[str, Any], *, actor_id: str
) -> VoiceRow:
    """Persist one validated row. Ciphertext only; the plain key never arrives here."""
    if not tenant_id:
        raise VoiceConfigError("missing_tenant", "This install has no tenant to save for.")
    if role not in ROLES:
        raise VoiceConfigError("invalid_role", "Choose the voice note or voice call role.")
    _upsert_row(tenant_id, role, values, actor_id)
    return VoiceRow(tenant_id=tenant_id, role=role, **{
        name: values[name] for name in _COLUMNS if name in values
    })


def _credential_status(
    prefix: str, row: VoiceRow | None, *, voice: bool = False
) -> dict[str, Any]:
    ciphertext = _clean(getattr(row, f"{prefix}_key_ciphertext")) if row else ""
    entry: dict[str, Any] = {
        "provider_id": _clean(getattr(row, f"{prefix}_provider_id")) if row else "",
        "model": _clean(getattr(row, f"{prefix}_model")) if row else "",
    }
    if voice:
        entry["voice"] = _clean(getattr(row, f"{prefix}_voice")) if row else ""
    entry["key_saved"] = bool(ciphertext)
    entry["key_hint"] = _key_hint(ciphertext)
    return entry


def _llm_status(row: VoiceRow | None) -> dict[str, Any]:
    ciphertext = _clean(row.llm_key_ciphertext) if row else ""
    return {
        "llm_mode": _clean(row.llm_mode) if row else LLM_MODE_CHAT,
        "llm_provider_id": _clean(row.llm_provider_id) if row else "",
        "llm_model": _clean(row.llm_model) if row else "",
        "llm_key_saved": bool(ciphertext),
        "llm_key_hint": _key_hint(ciphertext),
    }


def _voice_note_status(row: VoiceRow | None) -> dict[str, Any]:
    stt = _credential_status("stt", row)
    tts = _credential_status("tts", row, voice=True)
    configured = bool(row and stt["provider_id"] and tts["provider_id"])
    return {
        "configured": configured,
        "active": bool(configured and row and row.voice_note_enabled),
        "stt": stt,
        "tts": tts,
        **_llm_status(row),
        "updated_at": _clean(row.updated_at) or None if row else None,
    }


def _voice_call_status(row: VoiceRow | None) -> dict[str, Any]:
    calling = _calling_status()
    media_bridge = _clean(calling.get("media_bridge")) or "not_implemented"
    if media_bridge not in ("implemented", "not_implemented"):
        media_bridge = "not_implemented"
    transport_ready = media_bridge == "implemented" and calling.get("proven") is True
    architecture = _clean(row.architecture) if row else ARCHITECTURE_CASCADE
    if architecture not in ARCHITECTURES:
        architecture = ARCHITECTURE_CASCADE
    realtime = _credential_status("realtime", row, voice=True)
    stt = _credential_status("stt", row)
    tts = _credential_status("tts", row, voice=True)
    if architecture == ARCHITECTURE_SPEECH_TO_SPEECH:
        configured = bool(row and realtime["provider_id"] and realtime["model"])
    else:
        configured = bool(row and stt["provider_id"] and tts["provider_id"])
    return {
        "configured": configured,
        "architecture": architecture,
        "whatsapp_call_enabled": bool(row and row.whatsapp_call_enabled),
        "voice_call_enabled": bool(row and row.voice_call_enabled),
        "transport_ready": transport_ready,
        "media_bridge": media_bridge,
        "blocker": None if transport_ready else "media_bridge_unavailable",
        "realtime": realtime,
        "cascade": {
            **_llm_status(row),
            "stt_provider_id": stt["provider_id"],
            "stt_model": stt["model"],
            "stt_key_saved": stt["key_saved"],
            "stt_key_hint": stt["key_hint"],
            "tts_provider_id": tts["provider_id"],
            "tts_model": tts["model"],
            "tts_voice": tts["voice"],
            "tts_key_saved": tts["key_saved"],
            "tts_key_hint": tts["key_hint"],
        },
        "updated_at": _clean(row.updated_at) or None if row else None,
    }


def _calling_status() -> dict[str, Any]:
    try:
        from src import meta_voice

        return meta_voice.calling_status()
    except Exception:  # noqa: BLE001 - status must never fail closed into a claim
        return {"proven": False, "media_bridge": "not_implemented"}


def status_snapshot(
    tenant_id: str | None, environ: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """The shared ``/api/model/voice/status`` payload. Secrets never included."""
    # Status must not pretend "nothing is saved" during an outage: let the
    # route answer 503 instead of a misleading empty configuration.
    note = _read_row(tenant_id, ROLE_VOICE_NOTE) if tenant_id else None
    call = _read_row(tenant_id, ROLE_VOICE_CALL) if tenant_id else None
    return {
        "voice_note": _voice_note_status(note),
        "voice_call": _voice_call_status(call),
        "presets": presets_public(environ),
        "storage_ready": model_credentials.storage_ready(environ),
    }


# ---------------------------------------------------------------------------
# Runtime: voice-note environment
# ---------------------------------------------------------------------------


def _operator_managed_stt(environ: Mapping[str, str]) -> bool:
    base = _clean(environ.get("STT_BASE_URL")).rstrip("/")
    return bool(base) and base != BUNDLED_STT_URL


def _operator_managed_tts(environ: Mapping[str, str]) -> bool:
    base = _clean(environ.get("TTS_BASE_URL")).rstrip("/")
    return bool(base) and base != BUNDLED_TTS_URL


def _stt_overlay(preset: VoicePreset, row: VoiceRow) -> dict[str, str]:
    key = _decrypt(row.stt_key_ciphertext)
    overlay = {
        "STT_PROVIDER": "local_whisper",
        "STT_BASE_URL": preset.base_url,
        "STT_MODEL": _clean(row.stt_model) or preset.default_model,
        "STT_API_KEY": key,
    }
    return overlay


def _tts_overlay(preset: VoicePreset, row: VoiceRow) -> dict[str, str]:
    key = _decrypt(row.tts_key_ciphertext)
    if preset.id == "qwen_tts":
        overlay = {
            "TTS_PROVIDER": "qwen_tts",
            "TTS_API_KEY": key,
            "QWEN_TTS_MODEL": _clean(row.tts_model) or preset.default_model,
            "TTS_VOICE": _clean(row.tts_voice) or preset.default_voice,
        }
        return overlay
    return {
        "TTS_PROVIDER": "local_kokoro",
        "TTS_BASE_URL": preset.base_url,
        "TTS_MODEL": _clean(row.tts_model) or preset.default_model,
        "TTS_VOICE": _clean(row.tts_voice) or preset.default_voice,
        "TTS_API_KEY": key,
    }


def _llm_overlay(preset: VoicePreset, row: VoiceRow) -> dict[str, str]:
    key = _decrypt(row.llm_key_ciphertext)
    overlay = {
        "LLM_BASE_URL": preset.base_url,
        "LLM_MODEL": _clean(row.llm_model) or preset.default_model,
        "LLM_PROVIDER": preset.protocol,
        "LLM_API_KEY": key,
    }
    if preset.protocol == ANTHROPIC_PROTOCOL:
        overlay["ANTHROPIC_VERSION"] = preset.api_version
    return overlay


def voice_note_configured(tenant_id: str | None) -> bool:
    """True when a saved voice_note row exists and is enabled."""
    row = load_row(tenant_id, ROLE_VOICE_NOTE)
    return bool(row and row.voice_note_enabled and row.stt_provider_id and row.tts_provider_id)


def stored_key_for_provider(tenant_id: str | None, provider_id: str) -> str:
    """Return a saved decrypted key matching ``provider_id`` across voice roles."""
    clean_id = _clean(provider_id)
    if not clean_id or not tenant_id:
        return ""
    for role in (ROLE_VOICE_CALL, ROLE_VOICE_NOTE):
        row = load_row(tenant_id, role)
        if row is None:
            continue
        for leg in ("realtime", "stt", "tts", "llm"):
            if _clean(getattr(row, f"{leg}_provider_id", "")) == clean_id:
                plain = _decrypt(_clean(getattr(row, f"{leg}_key_ciphertext", "")))
                if plain:
                    return plain
    return ""


def effective_voice_note_env(
    tenant_id: str | None = None, *, environ: Mapping[str, str] | None = None
) -> Mapping[str, str]:
    """Environment for one tenant's WhatsApp voice notes.

    Operator-managed STT/TTS/LLM configuration still wins: only a bundled
    default (or an unset value) is replaced by the saved row. When no saved,
    enabled row exists the environment is returned unchanged.
    """
    source = dict(os.environ if environ is None else environ)
    operator_llm = model_config.env_source(source) == "operator"
    if environ is None:
        # The process registry resolves the chat LLM through this same view. An
        # explicit registry environ bypasses that resolver, so bake it in now:
        # `use_chat_model` must keep a saved chat destination.
        source.update(model_config.effective_llm_env())
    tenant = tenant_id or model_config.install_tenant_id()
    row = load_row(tenant, ROLE_VOICE_NOTE)
    if row is None or not row.voice_note_enabled:
        return source
    if not _operator_managed_stt(source):
        preset = STT_PRESETS.get(row.stt_provider_id)
        if preset is not None:
            source.update(_stt_overlay(preset, row))
    if not _operator_managed_tts(source):
        preset = TTS_PRESETS.get(row.tts_provider_id)
        if preset is not None:
            source.update(_tts_overlay(preset, row))
    if row.llm_mode == LLM_MODE_CUSTOM and row.llm_provider_id and not operator_llm:
        preset = llm_presets(source).get(row.llm_provider_id)
        if preset is not None:
            source.update(_llm_overlay(preset, row))
    return source


__all__ = [
    "ARCHITECTURES",
    "ARCHITECTURE_CASCADE",
    "ARCHITECTURE_SPEECH_TO_SPEECH",
    "LLM_MODES",
    "LLM_MODE_CHAT",
    "LLM_MODE_CUSTOM",
    "MODEL_PATTERN",
    "REALTIME_PRESETS",
    "ROLES",
    "ROLE_VOICE_CALL",
    "ROLE_VOICE_NOTE",
    "STT_PRESETS",
    "TTS_PRESETS",
    "VOICE_PATTERN",
    "VoiceConfigError",
    "VoicePreset",
    "VoiceRow",
    "VoiceStoreError",
    "effective_voice_note_env",
    "invalidate_cache",
    "llm_presets",
    "load_row",
    "prepare_values",
    "presets_public",
    "save_config",
    "status_snapshot",
    "stored_key_for_provider",
    "voice_note_configured",
]

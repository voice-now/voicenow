"""Owner-only in-app AI model setup: status, test and save.

The first-run form posts here. Three properties matter:

* **Owner authority is server-derived.** The acting user and tenant come from
  the verified bearer token (``resolve_staff_access``), never from the body.
  Staff, anonymous and cross-tenant callers are refused before any read, write
  or outbound request. A body can only name a server-defined ``provider_id``,
  never a URL, header or tenant id (``extra="forbid"``).
* **Nothing secret comes back.** Responses carry the adapter, the model id and a
  masked key hint. They never carry the URL, the key, the ciphertext, the
  request body or raw upstream/exception text. The unified app installs a 422
  handler that redacts the echo of the submitted body for ``/api/model/*``.
* **Validation is honest and bounded.** A save is only written after a bounded
  ``GET {base}/models`` catalog read proves the destination answered and lists
  the model. The copy says "catalog", not "inference". 401/403 keeps
  ``invalid_key``, a missing model keeps ``model_missing``, and an unreachable or
  loading endpoint is retryable — in every failing case the previous
  last-known-good row is untouched. Redirects are refused by the probe, and no
  request body is ever sent to the provider.

Test and save are rate limited per owner (in-process sliding window; a restart
resets it). The store is the same row the runtime reads (``src.model_config``),
not a parallel simulation.

The same router owns the two-role Voice AI configuration
(``/api/model/voice/status`` and ``/api/model/voice/save``). Those endpoints are
owner-only and rate limited too, store only Fernet ciphertext
(``src.voice_model_config``) and report the live media-bridge blocker instead of
a stored promise.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, ValidationError

from src import model_catalog, model_config, model_credentials, voice_model_config
from src.tenant_staff_access import StaffAccess, resolve_staff_access

router = APIRouter(prefix="/api/model", tags=["model"])

#: Sliding window: saves are rarer than tests.
_RATE_WINDOW_S = 60.0
_RATE_LIMITS = {
    "test": 10,
    "save": 5,
    "status_refresh": 10,
    "voice_save": 10,
    "catalog": 10,
}
#: A browser catalog answer is capped so one endpoint cannot flood the form.
MAX_CATALOG_MODELS = 200

_RATE_LOCK = threading.Lock()
_RATE_HITS: dict[tuple[str, str], list[float]] = {}

_STATE_MESSAGES = {
    model_config.STATE_VERIFIED: "The model endpoint answered and lists this model.",
    model_config.STATE_NOT_CONFIGURED: "No model endpoint is configured yet.",
    model_config.STATE_UNREACHABLE: "The model endpoint could not be reached.",
    model_config.STATE_LOADING: "The model server is starting or busy. Try again in a moment.",
    model_config.STATE_INVALID_KEY: "The provider rejected this API key.",
    model_config.STATE_MODEL_MISSING: "That model is not offered by this endpoint.",
    model_config.STATE_CATALOG_UNSUPPORTED: (
        "This endpoint does not publish a model list, so it cannot be verified in this build."
    ),
    model_config.STATE_SAVED_PROFILE_UNAVAILABLE: (
        "The saved model profile is no longer available. Choose a current destination."
    ),
    model_config.STATE_DESTINATION_CHANGED: (
        "The saved destination changed. Reselect it and verify the new destination."
    ),
    model_config.STATE_DESTINATION_UNPINNED: (
        "The saved custom destination is not bound. Reselect and verify it."
    ),
}


class ModelSelectionBody(BaseModel):
    """A preset id, a bounded model id, an optional key and a custom URL."""

    model_config = ConfigDict(extra="forbid")

    provider_id: str
    model: str
    api_key: str | None = None
    #: Only ``custom_*`` templates accept this; a fixed preset refuses it.
    base_url: str | None = None


class ModelCatalogBody(BaseModel):
    """The "Other" destination form: a template id, optional URL and key."""

    model_config = ConfigDict(extra="forbid")

    provider_id: str
    api_key: str | None = None
    base_url: str | None = None


def reset_rate_limits() -> None:
    """Test helper: forget every recorded hit."""
    with _RATE_LOCK:
        _RATE_HITS.clear()


def _rate_ok(owner: str, action: str) -> bool:
    limit = _RATE_LIMITS[action]
    now = time.monotonic()
    key = (owner, action)
    with _RATE_LOCK:
        hits = _RATE_HITS.setdefault(key, [])
        cutoff = now - _RATE_WINDOW_S
        hits[:] = [hit for hit in hits if hit > cutoff]
        if len(hits) >= limit:
            return False
        hits.append(now)
        if len(_RATE_HITS) > 2000:  # bound memory in a long-lived process
            for stale in [k for k, window in _RATE_HITS.items() if not window][:500]:
                _RATE_HITS.pop(stale, None)
    return True


def _owner(request: Request) -> tuple[StaffAccess, str]:
    """Authenticate the owner of this install before anyone reads or calls out."""
    actor = resolve_staff_access(request)
    if actor.role != "owner":
        raise HTTPException(403, "owner access required")
    try:
        install_tenant = model_config.install_tenant_id()
    except Exception:  # noqa: BLE001 - the store boundary below is typed
        raise HTTPException(503, "model configuration store unavailable") from None
    if install_tenant and install_tenant != actor.tenant_id:
        # The runtime model is install-wide; only the install's owner may set it.
        raise HTTPException(403, "this install's model is managed by the install owner")
    return actor, (install_tenant or actor.tenant_id)


def _refuse(exc: model_config.ModelSetupError) -> JSONResponse:
    retryable = {"unreachable", "loading", "storage_unavailable"}
    return JSONResponse(
        {
            "detail": {
                "code": exc.code,
                "message": exc.message,
                "retryable": exc.code in retryable,
            }
        },
        status_code=409 if exc.code in retryable else 422,
    )


def _payload(config: model_config.EffectiveConfig, result: model_config.Readiness) -> dict[str, Any]:
    saved = model_config.load_saved_config() if config.source == "saved" else None
    payload = model_config.readiness_json(config, result, saved)
    payload["message"] = _STATE_MESSAGES.get(result.state, "")
    payload["needs_setup"] = result.state != model_config.STATE_VERIFIED
    payload["secure_storage"] = model_credentials.storage_ready()
    return payload


def _probe(config: model_config.EffectiveConfig) -> model_config.Readiness:
    """Probe the exact selected config, including its native protocol/catalog."""
    return model_config.probe(
        config.base_url,
        config.api_key,
        config.model,
        protocol=config.provider,
        catalog=config.catalog,
        api_version=config.api_version,
    )


@router.get("/status")
def model_status(request: Request, refresh: bool = False) -> dict[str, Any]:
    """Owner-only: what the runtime would use, and whether it answers right now."""
    actor, _tenant = _owner(request)
    if refresh and not _rate_ok(actor.user_id, "status_refresh"):
        raise HTTPException(429, "too many model checks; try again in a minute")
    config = model_config.effective_config()
    result = model_config.readiness(config, refresh=refresh)
    return _payload(config, result)


@router.post("/test")
def test_model(request: Request, body: ModelSelectionBody) -> Any:
    """Owner-only explicit connection test. Writes nothing."""
    actor, _tenant = _owner(request)
    if not _rate_ok(actor.user_id, "test"):
        raise HTTPException(429, "too many model tests; try again in a minute")
    if model_config.env_source() == "operator":
        return _refuse(
            model_config.ModelSetupError(
                "operator_managed",
                "This install's AI model is managed by the server operator.",
            )
        )
    existing = model_config.load_saved_config()
    try:
        preset, model, api_key = model_config.validate_selection(
            body.provider_id,
            body.model,
            body.api_key,
            allow_missing_key=True,
            base_url=body.base_url,
        )
    except model_config.ModelSetupError as exc:
        return _refuse(exc)
    same_destination = model_config.same_saved_destination(existing, preset)
    existing_key = model_config.stored_key(existing) if same_destination else ""
    if existing is not None and not same_destination and not api_key:
        return _refuse(
            model_config.ModelSetupError(
                "destination_reselection_required",
                "The saved destination changed. Save it explicitly under the new binding "
                "before testing it.",
            )
        )
    if preset.requires_key and not (api_key or existing_key):
        return _refuse(
            model_config.ModelSetupError("key_required", "Enter an API key for this provider.")
        )
    config = model_config.resolution_for(
        preset,
        model,
        api_key,
        existing_key=existing_key,
    )
    result = _probe(config)
    return {"ok": True, "saved": False, **_payload(config, result)}


@router.post("/save")
def save_model(request: Request, body: ModelSelectionBody) -> Any:
    """Owner-only: validate, prove the catalog, then persist ciphertext only."""
    actor, tenant = _owner(request)
    if not _rate_ok(actor.user_id, "save"):
        raise HTTPException(429, "too many model saves; try again in a minute")
    if model_config.env_source() == "operator":
        return _refuse(
            model_config.ModelSetupError(
                "operator_managed",
                "This install's AI model is managed by the server operator.",
            )
        )
    existing = model_config.load_saved_config()
    try:
        preset, model, api_key = model_config.validate_selection(
            body.provider_id,
            body.model,
            body.api_key,
            allow_missing_key=True,
            base_url=body.base_url,
        )
    except model_config.ModelSetupError as exc:
        return _refuse(exc)
    same_destination = model_config.same_saved_destination(existing, preset)
    try:
        stored_provider_id = model_config.provider_id_for_save(preset)
    except ValueError:
        return _refuse(
            model_config.ModelSetupError(
                "profile_id_too_long",
                "This custom profile id cannot be stored with a destination binding.",
            )
        )
    existing_ciphertext = existing.api_key_ciphertext if same_destination else None
    if existing is not None and not same_destination and not api_key and preset.requires_key:
        return _refuse(
            model_config.ModelSetupError(
                "destination_reselection_required",
                "The saved destination changed. Reselect it and save it with a new key "
                "under the new binding.",
            )
        )
    if preset.requires_key and not (api_key or existing_ciphertext):
        return _refuse(
            model_config.ModelSetupError("key_required", "Enter an API key for this provider.")
        )
    config = model_config.resolution_for(
        preset,
        model,
        api_key,
        existing_key=model_config.stored_key(existing) if same_destination else "",
    )
    result = _probe(config)
    if result.state != model_config.STATE_VERIFIED:
        return _refuse(
            model_config.ModelSetupError(
                result.state,
                _STATE_MESSAGES.get(result.state, "The model endpoint could not be verified."),
                retryable=result.state in (model_config.STATE_UNREACHABLE, model_config.STATE_LOADING),
            )
        )
    if api_key is not None:
        try:
            ciphertext: str | None = model_credentials.encrypt_secret(api_key)
        except model_credentials.CredentialStorageError:
            return _refuse(
                model_config.ModelSetupError(
                    "storage_unavailable",
                    "Secure key storage is unavailable on this server. Ask the operator to set "
                    "MODEL_CONFIG_ENCRYPTION_KEY or JWT_SECRET.",
                )
            )
    else:
        ciphertext = None if not preset.requires_key else existing_ciphertext
    try:
        model_config.save_config(
            tenant,
            stored_provider_id,
            model,
            ciphertext,
            actor_id=actor.user_id,
            custom_base_url=preset.base_url if preset.is_custom else None,
            custom_protocol=preset.protocol if preset.is_custom else None,
        )
    except model_config.ModelStoreError:
        raise HTTPException(503, "model configuration store unavailable") from None
    model_config.reset_probe_cache()
    model_config.load_saved_config(refresh=True)
    config = model_config.effective_config()
    if (
        config.source != "saved"
        or config.provider_id != preset.id
        or config.provider != preset.protocol
    ):
        return _refuse(
            model_config.ModelSetupError(
                "destination_binding_failed",
                "The saved destination could not be bound. Save it again.",
            )
        )
    return {"ok": True, "saved": True, **_payload(config, result)}


def _catalog_state(code: str) -> str:
    """Map one bounded catalog refusal to the shared model state vocabulary."""
    return {
        model_catalog.CODE_INVALID_KEY: model_config.STATE_INVALID_KEY,
        model_catalog.CODE_LOADING: model_config.STATE_LOADING,
        model_catalog.CODE_CATALOG_UNSUPPORTED: model_config.STATE_CATALOG_UNSUPPORTED,
    }.get(code, model_config.STATE_UNREACHABLE)


#: Voice presets map onto their official vendor catalog destination (read-only).
#: All mapped targets are fixed built-ins, so browser base_url overrides remain refused.
_VOICE_CATALOG_ALIAS: dict[str, tuple[str, str]] = {
    "openai_realtime": ("openai", "realtime"),
    "openai_stt": ("openai", "stt"),
    "openai_tts": ("openai", "tts"),
    "gemini_live": ("gemini", "realtime"),
    "gemini_stt": ("gemini", "stt"),
    "qwen_realtime": ("qwen", "realtime"),
    "qwen_tts": ("qwen", "tts"),
    "minimax_tts": ("minimax", "tts"),
}

_VOICE_ROLE_HINTS: dict[str, tuple[str, ...]] = {
    "realtime": ("omni", "realtime", "live", "audio", "voice", "native-audio"),
    "tts": ("tts", "speech", "audio", "voice"),
    "stt": ("whisper", "transcribe", "asr", "audio", "omni", "flash"),
}


def _prioritize_voice_models(models: list[str], voice_role: str) -> list[str]:
    """Put voice/speech/omni matches first before the MAX_CATALOG_MODELS cap."""
    hints = _VOICE_ROLE_HINTS.get(voice_role)
    if not hints:
        return models[:MAX_CATALOG_MODELS]
    preferred: list[str] = []
    fallback: list[str] = []
    for name in models:
        lower = name.lower()
        if any(hint in lower for hint in hints):
            preferred.append(name)
        else:
            fallback.append(name)
    return (preferred + fallback)[:MAX_CATALOG_MODELS]


def _catalog_key(
    existing: model_config.SavedConfig | None,
    preset: model_config.ProviderPreset,
    body: ModelCatalogBody,
    *,
    tenant_id: str | None = None,
) -> str:
    """The submitted key, or the saved one only for the exact same destination."""
    incoming = (body.api_key or "").strip()
    if incoming:
        if not model_config.KEY_PATTERN.fullmatch(incoming):
            raise model_config.ModelSetupError(
                "invalid_key_format",
                "The API key contains characters that cannot be sent safely.",
            )
        return incoming
    if not preset.is_custom and tenant_id:
        saved_voice = voice_model_config.stored_key_for_provider(
            tenant_id,
            body.provider_id,
        )
        if saved_voice:
            return saved_voice
    if model_config.same_saved_destination(existing, preset):
        return model_config.stored_key(existing)
    return ""


@router.post("/catalog")
def model_catalog_endpoint(request: Request, body: ModelCatalogBody) -> Any:
    """Owner-only bounded model list for built-in, voice and "Other" destinations.

    Writes nothing. The response carries only sanitized model ids and a state;
    the submitted custom URL, the key and the ciphertext never appear in it.
    """
    actor, tenant_id = _owner(request)
    if not _rate_ok(actor.user_id, "catalog"):
        raise HTTPException(429, "too many catalog reads; try again in a minute")
    if model_config.env_source() == "operator":
        return _refuse(
            model_config.ModelSetupError(
                "operator_managed",
                "This install's AI model is managed by the server operator.",
            )
        )
    existing = model_config.load_saved_config()
    alias = _VOICE_CATALOG_ALIAS.get(body.provider_id)
    catalog_provider_id = alias[0] if alias else body.provider_id
    voice_role = alias[1] if alias else ""
    try:
        preset = model_config.resolve_selection_preset(
            catalog_provider_id,
            body.base_url,
        )
        api_key = _catalog_key(existing, preset, body, tenant_id=tenant_id)
    except model_config.ModelSetupError as exc:
        return _refuse(exc)
    try:
        listed = model_catalog.fetch_catalog(
            preset.protocol,
            preset.base_url,
            api_key,
            timeout=model_config.PROBE_TIMEOUT_SECONDS,
            api_version=preset.api_version,
            catalog=preset.catalog,
        )
    except model_catalog.CatalogError as exc:
        state = _catalog_state(exc.code)
        return {
            "ok": False,
            "state": state,
            "models": [],
            "message": _STATE_MESSAGES.get(state, ""),
        }
    models: list[str] = []
    seen: set[str] = set()
    scan_limit = MAX_CATALOG_MODELS * 5 if voice_role else MAX_CATALOG_MODELS
    for name in listed:
        if len(models) >= scan_limit:
            break
        if not isinstance(name, str) or name in seen:
            continue
        if not model_config.MODEL_PATTERN.fullmatch(name):
            continue
        seen.add(name)
        models.append(name)
    if voice_role:
        models = _prioritize_voice_models(models, voice_role)
    return {
        "ok": True,
        "state": model_config.STATE_VERIFIED,
        "models": models,
        "message": _STATE_MESSAGES.get(model_config.STATE_VERIFIED, ""),
    }


class VoiceNoteSaveBody(BaseModel):
    """The voice-note form: server-defined preset ids, models, optional keys."""

    model_config = ConfigDict(extra="forbid")

    role: str = voice_model_config.ROLE_VOICE_NOTE
    voice_note_enabled: bool = True
    stt_provider_id: str
    stt_model: str = ""
    stt_api_key: str | None = None
    tts_provider_id: str
    tts_model: str = ""
    tts_voice: str | None = None
    tts_api_key: str | None = None
    llm_mode: str = voice_model_config.LLM_MODE_CHAT
    llm_provider_id: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None


class VoiceCallSaveBody(BaseModel):
    """The call form: architecture, flags and the configured legs."""

    model_config = ConfigDict(extra="forbid")

    role: str = voice_model_config.ROLE_VOICE_CALL
    architecture: str = voice_model_config.ARCHITECTURE_CASCADE
    whatsapp_call_enabled: bool = False
    voice_call_enabled: bool = False
    realtime_provider_id: str | None = None
    realtime_model: str | None = None
    realtime_voice: str | None = None
    realtime_api_key: str | None = None
    llm_mode: str | None = None
    llm_provider_id: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    stt_provider_id: str | None = None
    stt_model: str | None = None
    stt_api_key: str | None = None
    tts_provider_id: str | None = None
    tts_model: str | None = None
    tts_voice: str | None = None
    tts_api_key: str | None = None


def _voice_owner(request: Request) -> StaffAccess:
    """The owner of this tenant; never a body-supplied tenant or user id."""
    actor = resolve_staff_access(request)
    if actor.role != "owner":
        raise HTTPException(403, "owner access required")
    return actor


def _voice_refuse(exc: voice_model_config.VoiceConfigError) -> JSONResponse:
    return JSONResponse(
        {
            "detail": {
                "code": exc.code,
                "message": exc.message,
                "retryable": exc.code == "storage_unavailable",
            }
        },
        status_code=409 if exc.code == "storage_unavailable" else 422,
    )


@router.get("/voice/status")
def voice_status(request: Request) -> Any:
    """Owner-only: saved voice roles plus the honest call-transport blocker."""
    actor = _voice_owner(request)
    try:
        return voice_model_config.status_snapshot(actor.tenant_id)
    except voice_model_config.VoiceStoreError:
        raise HTTPException(503, "voice configuration store unavailable") from None


@router.post("/voice/save")
def save_voice_config(request: Request, body: dict[str, Any]) -> Any:
    """Owner-only: validate, encrypt, persist and return the status snapshot.

    The body is parsed per role with ``extra="forbid"`` so a URL, tenant id or
    unknown field is refused before any read, write or outbound request.
    """
    actor = _voice_owner(request)
    if not _rate_ok(actor.user_id, "voice_save"):
        raise HTTPException(429, "too many voice saves; try again in a minute")
    role = str(body.get("role") or "").strip()
    if role not in voice_model_config.ROLES:
        return JSONResponse(
            {
                "detail": {
                    "code": "invalid_role",
                    "message": "Choose the voice note or voice call role.",
                    "retryable": False,
                }
            },
            status_code=422,
        )
    try:
        parsed: BaseModel = (
            VoiceNoteSaveBody.model_validate(body)
            if role == voice_model_config.ROLE_VOICE_NOTE
            else VoiceCallSaveBody.model_validate(body)
        )
    except ValidationError:
        # Never echo the submitted body (it can carry an API key).
        return JSONResponse(
            {
                "detail": {
                    "code": "invalid_request",
                    "message": "Check the form values and try again.",
                    "retryable": False,
                }
            },
            status_code=422,
        )
    payload = parsed.model_dump(exclude_unset=True)
    existing = voice_model_config.load_row(actor.tenant_id, role)
    try:
        values = voice_model_config.prepare_values(
            role, payload, existing, tenant_id=actor.tenant_id
        )
        voice_model_config.save_config(
            actor.tenant_id, role, values, actor_id=actor.user_id
        )
    except voice_model_config.VoiceConfigError as exc:
        return _voice_refuse(exc)
    except voice_model_config.VoiceStoreError:
        raise HTTPException(503, "voice configuration store unavailable") from None
    voice_model_config.invalidate_cache()
    try:
        return voice_model_config.status_snapshot(actor.tenant_id)
    except voice_model_config.VoiceStoreError:
        raise HTTPException(503, "voice configuration store unavailable") from None


__all__ = ["reset_rate_limits", "router"]

"""One effective LLM configuration for the whole app, plus its readiness probe.

Before this module the runtime read ``LLM_*`` environment variables in three
places (the provider adapter, the first-run probe and the operator docs) with no
single answer to "what model is actually in use?". This module is that single
answer:

``src.providers.registry`` resolves the LLM adapter through
:func:`effective_llm_env`, and ``src.install_checks`` probes through
:func:`effective_config`. Nothing else may invent its own precedence.

Precedence (deterministic, documented in ``docs/setup/model-setup.md``):

1. **operator** — an explicitly operator-managed ``LLM_*`` environment. The
   in-app form never overrides it; it is trusted deployment configuration.
2. **saved** — the destination an owner saved from the first-run form, held in
   ``public.tenant_model_config`` with only Fernet ciphertext
   (``src.model_credentials``).
3. **bundled** — the Compose default (the local ``ollama`` service). It is the
   fallback, not an operator promise, so a local model that is down does not
   make the form useless: the form can still save another destination, and
   "Skip for now" still reaches the WhatsApp setup step.
4. **none** — nothing configured; the runtime degrades to
   ``ProviderNotConfigured`` exactly as before.

Only a positively identified Ollama endpoint gets the missing-tag alias
(``llama3.2`` → ``llama3.2:latest``). Every other endpoint keeps exact matching,
and an explicitly tagged model is never rewritten.

The probe is a bounded catalog read with protocol-native auth (Bearer for
OpenAI-compatible, ``x-api-key``/``anthropic-version`` for Anthropic Messages).
It proves the endpoint answered and lists the model; it does **not** run
inference, and a missing catalog is its own state. No request body, response
body, URL, key or upstream text is ever returned or logged by this module.
Redirects are refused so a UI-provisioned credential cannot be forwarded to
another host.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlsplit

from src import model_credentials
from src.control_plane import db
from src.model_binding import (
    SAVED_BINDING_CHANGED,
    SAVED_BINDING_UNPINNED,
    SAVED_BINDING_VALID,
    parse_stored_provider_id,
    saved_binding_state,
    stored_provider_id as encode_stored_provider_id,
)
from src.model_catalog import MAX_BODY_BYTES
from src.model_profiles import (
    DEFAULT_PROTOCOL,
    ModelSetupError,
    ProfileConfigError,
    ProviderPreset,
    advanced_profiles,
    advanced_profiles_enabled,
    allow_private_custom_urls,
    anthropic_preset,
    custom_presets,
    validate_custom_base_url,
)

#: The endpoint gets one short attempt; a page load must not hang on it.
PROBE_TIMEOUT_SECONDS = 2.5
#: Owner-side readiness reuses the last answer inside this window.
PROBE_CACHE_TTL_SECONDS = 10.0
#: How long a process trusts the saved-row read before asking Postgres again.
CONFIG_CACHE_TTL_SECONDS = 15.0
#: Default LLM adapter; advanced profiles may select ``anthropic_messages``.
ADAPTER = DEFAULT_PROTOCOL

#: The Compose `api` defaults; `docker-compose.yml` interpolates the same values.
BUNDLED_BASE_URL = "http://ollama:11434/v1"
BUNDLED_API_KEY = "ollama"
BUNDLED_MODEL = "llama3.2"

#: ``LLM_CONFIG_ORIGIN`` is the explicit operator marker (``operator``/``bundled``).
ORIGIN_ENV = "LLM_CONFIG_ORIGIN"

MODEL_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
KEY_PATTERN = re.compile(r"^[\x21-\x7e]{8,512}$")

STATE_VERIFIED = "verified"
STATE_NOT_CONFIGURED = "not_configured"
STATE_UNREACHABLE = "unreachable"
STATE_LOADING = "loading"
STATE_INVALID_KEY = "invalid_key"
STATE_MODEL_MISSING = "model_missing"
STATE_CATALOG_UNSUPPORTED = "catalog_unsupported"
STATE_SAVED_PROFILE_UNAVAILABLE = "saved_profile_unavailable"
STATE_DESTINATION_CHANGED = "destination_changed"
STATE_DESTINATION_UNPINNED = "destination_unpinned"

REASON_NO_ENDPOINT = "no endpoint configured"
REASON_UNREACHABLE = "endpoint unreachable"
REASON_NOT_LISTED = "model not listed"
REASON_INVALID_KEY = "invalid key"
REASON_LOADING = "model endpoint loading"
REASON_CREDENTIALS = "endpoint credentials missing"
REASON_CATALOG_UNSUPPORTED = "model catalog not published"
REASON_SAVED_PROFILE_UNAVAILABLE = "saved model profile is unavailable"
REASON_DESTINATION_CHANGED = "saved destination changed; reselect and verify"
REASON_DESTINATION_UNPINNED = "saved custom destination is not pinned; reselect and verify"


#: Built-in fixed destinations, always available (never gated by a rollout
#: flag). The browser may only name one of these ids (or the ``custom_*``
#: templates); a fixed preset can never receive a browser-supplied URL.
PRESETS: dict[str, ProviderPreset] = {
    "openai": ProviderPreset(
        id="openai",
        label="OpenAI",
        base_url="https://api.openai.com/v1",
        requires_key=True,
        default_model="gpt-4o-mini",
        protocol="openai_compat",
        catalog="openai_models",
        is_fixed=True,
    ),
    "anthropic": anthropic_preset(),
    "gemini": ProviderPreset(
        id="gemini",
        label="Google Gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        requires_key=True,
        default_model="gemini-2.5-flash",
        protocol="openai_compat",
        catalog="openai_models",
        is_fixed=True,
    ),
    "opencode_go": ProviderPreset(
        id="opencode_go",
        label="OpenCode Go",
        base_url="https://opencode.ai/zen/go/v1",
        requires_key=True,
        default_model="kimi-k2.5",
        protocol="openai_compat",
        catalog="openai_models",
        is_fixed=True,
    ),
    "kimi_coding": ProviderPreset(
        id="kimi_coding",
        label="Kimi (Code Plan)",
        base_url="https://api.moonshot.ai/coding/v1",
        requires_key=True,
        default_model="kimi-for-coding",
        protocol="openai_compat",
        catalog="openai_models",
        is_fixed=True,
    ),
    "kimi_api": ProviderPreset(
        id="kimi_api",
        label="Kimi (Moonshot API)",
        base_url="https://api.moonshot.ai/v1",
        requires_key=True,
        default_model="kimi-k2-turbo-preview",
        protocol="openai_compat",
        catalog="openai_models",
        is_fixed=True,
    ),
    "minimax": ProviderPreset(
        id="minimax",
        label="MiniMax",
        base_url="https://api.minimax.io/v1",
        requires_key=True,
        default_model="MiniMax-M2.5",
        protocol="openai_compat",
        catalog="openai_models",
        is_fixed=True,
    ),
    "qwen": ProviderPreset(
        id="qwen",
        label="Qwen",
        base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        requires_key=True,
        default_model="qwen-plus",
        protocol="openai_compat",
        catalog="openai_models",
        is_fixed=True,
    ),
    "deepseek": ProviderPreset(
        id="deepseek",
        label="DeepSeek",
        base_url="https://api.deepseek.com/v1",
        requires_key=True,
        default_model="deepseek-chat",
        protocol="openai_compat",
        catalog="openai_models",
        is_fixed=True,
    ),
    "bundled_ollama": ProviderPreset(
        id="bundled_ollama",
        label="Local model (bundled Ollama)",
        base_url=BUNDLED_BASE_URL,
        requires_key=False,
        is_bundled=True,
        default_model=BUNDLED_MODEL,
        is_fixed=True,
    ),
}


@dataclass(frozen=True)
class SavedConfig:
    """The saved row, ciphertext only. Never log or return ``api_key_ciphertext``."""

    tenant_id: str
    provider_id: str
    model: str
    api_key_ciphertext: str | None
    verified_at: str | None = None
    updated_at: str | None = None
    #: Normalized owner-supplied URL for ``custom_*`` rows; ``None`` otherwise.
    custom_base_url: str | None = None
    #: Protocol recorded with the custom destination (the preset stays authoritative).
    custom_protocol: str | None = None


@dataclass(frozen=True)
class EffectiveConfig:
    """What the runtime will actually use, and why."""

    source: str
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    provider: str = ADAPTER
    provider_id: str | None = None
    tenant_id: str | None = None
    verified_at: str | None = None
    api_version: str = ""
    catalog: str = ""
    store_degraded: bool = False

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)


@dataclass(frozen=True)
class Readiness:
    """Non-secret answer for one endpoint. ``reason`` is a fixed sentence."""

    state: str
    provider: str = ADAPTER
    configured_model: str = ""
    resolved_model: str | None = None
    reason: str | None = None
    checked: str = "models_catalog"


class ModelStoreError(RuntimeError):
    """The saved-config store is unavailable. Safe for a log/HTTP boundary."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _env(environ: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def _clean(value: object) -> str:
    return str(value or "").strip()


def is_ollama_target(base_url: str) -> bool:
    """True only for a positively identified Ollama endpoint.

    The bundled Compose target (``http://ollama:11434/v1``), a host whose name
    is ``ollama``/``*.ollama`` and the default Ollama port 11434 count. No other
    endpoint is treated as Ollama, so its model names keep exact matching.
    """
    text = _clean(base_url)
    if not text:
        return False
    try:
        parts = urlsplit(text)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if not host:
        return False
    if host == "ollama" or host.startswith("ollama.") or host.endswith(".ollama"):
        return True
    try:
        port = parts.port
    except ValueError:
        return False
    return port == 11434


def is_bundled_target(base_url: str) -> bool:
    """True only for the Compose ``api`` default target (the bundled service).

    This is narrower than :func:`is_ollama_target`: a remote Ollama host is an
    operator-managed endpoint and must not be overridden by the in-app form.
    """
    text = _clean(base_url)
    if not text:
        return False
    try:
        parts = urlsplit(text)
    except ValueError:
        return False
    if (parts.scheme or "").lower() not in ("http", "https"):
        return False
    if (parts.hostname or "").lower() != "ollama":
        return False
    try:
        port = parts.port
    except ValueError:
        return False
    if port not in (None, 11434):
        return False
    return (parts.path or "").rstrip("/") in ("", "/v1")


def model_matches(requested: str, listed: list[str], *, ollama: bool) -> str | None:
    """Return the listed id that satisfies ``requested``, or ``None``.

    A missing tag is normalised to ``:latest`` only for Ollama and only when the
    caller did not ask for a tag. An explicit tag and every non-Ollama endpoint
    require an exact match.
    """
    wanted = _clean(requested)
    if not wanted:
        return listed[0] if listed else None
    if wanted in listed:
        return wanted
    last_segment = wanted.rsplit("/", 1)[-1]
    if ollama and ":" not in last_segment:
        alias = f"{wanted}:latest"
        if alias in listed:
            return alias
    return None


def env_origin(environ: Mapping[str, str] | None = None) -> str:
    """Explicit operator marker, or empty when not declared."""
    raw = _clean(_env(environ).get(ORIGIN_ENV)).lower()
    return raw if raw in ("operator", "bundled") else ""


def env_source(environ: Mapping[str, str] | None = None) -> str:
    """Classify the environment itself: ``operator``, ``bundled`` or ``none``.

    Marking is deliberately conservative. Without ``LLM_CONFIG_ORIGIN`` only the
    Compose default target (``http://ollama:11434/v1``) is the bundled fallback;
    any other endpoint, including a remote Ollama host, is operator-managed.
    A model or key difference on the bundled target stays "bundled", so the
    in-app form can still be used there (an operator who wants to pin it sets
    ``LLM_CONFIG_ORIGIN=operator``).
    """
    source = _env(environ)
    origin = env_origin(source)
    if origin:
        return origin
    base_url = _clean(source.get("LLM_BASE_URL"))
    if not base_url:
        partial = _clean(source.get("LLM_API_KEY")) or _clean(source.get("LLM_MODEL"))
        return "operator" if partial else "none"
    if not is_bundled_target(base_url):
        return "operator"
    return "bundled"


def bundled_available(environ: Mapping[str, str] | None = None) -> bool:
    """The bundled preset is offered when this process actually points at it."""
    source = _env(environ)
    if env_source(source) == "bundled":
        return True
    return is_bundled_target(_clean(source.get("MODEL_BUNDLED_BASE_URL")))


def _profile_map(environ: Mapping[str, str] | None = None) -> dict[str, ProviderPreset]:
    """Built-in presets plus the owner-custom templates; operator list gated."""
    merged = dict(PRESETS)
    merged.update(custom_presets())
    if not advanced_profiles_enabled(environ):
        return merged
    try:
        merged.update(advanced_profiles(environ))
    except ProfileConfigError:
        # A malformed operator list is refused as a whole; the built-ins (and
        # the official Anthropic preset) never depend on that list.
        pass
    return merged


def _resolved_custom_preset(
    preset: ProviderPreset,
    base_url: str | None,
    environ: Mapping[str, str] | None = None,
) -> ProviderPreset | None:
    """Rebuild a custom template with its validated destination, or ``None``.

    The saved/given URL is re-validated on every read: a row that no longer
    satisfies the guard (for example a private host after the server flag is
    turned off) fails closed instead of being used.
    """
    if not preset.is_custom:
        return preset
    raw = _clean(base_url)
    if not raw:
        return None
    try:
        normalized = validate_custom_base_url(
            raw,
            allow_private=allow_private_custom_urls(environ),
            protocol=preset.protocol,
        )
    except ModelSetupError:
        return None
    return replace(preset, base_url=normalized)


def get_profile(
    provider_id: str, environ: Mapping[str, str] | None = None
) -> ProviderPreset | None:
    """Look up one server-defined profile by its bounded id."""
    return _profile_map(environ).get(_clean(provider_id))


def saved_destination_state(
    saved: SavedConfig, environ: Mapping[str, str] | None = None
) -> tuple[str, ProviderPreset | None]:
    """Classify a saved row against the current server-defined profile.

    The returned state is ``valid``, ``unpinned``, ``changed`` or ``missing``.
    A custom row must carry the current pin and a URL that still passes the
    SSRF guard; plain custom rows are not approved retroactively. Fixed
    built-ins keep accepting their legacy plain id.
    """
    profile_id, _pin = parse_stored_provider_id(saved.provider_id)
    preset = get_profile(profile_id, environ)
    if preset is None:
        return "missing", None
    preset = _resolved_custom_preset(preset, saved.custom_base_url, environ)
    if preset is None:
        return "missing", None
    if preset.is_custom and saved.custom_protocol and saved.custom_protocol != preset.protocol:
        # The stored protocol disagrees with the server template: a tampered or
        # stale row must not be used, and the owner has to save it again.
        return "missing", None
    return saved_binding_state(saved.provider_id, preset), preset


def same_saved_destination(
    saved: SavedConfig | None,
    preset: ProviderPreset,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """True only when a saved credential belongs to this exact destination.

    A custom destination requires the same profile id *and* the same normalized
    custom base URL, so switching ``custom_openai`` ↔ ``custom_anthropic`` or
    editing the URL can never reuse the previous ciphertext.
    """
    if saved is None:
        return False
    state, existing = saved_destination_state(saved, environ)
    if state != SAVED_BINDING_VALID or existing is None:
        return False
    if existing.id != preset.id or existing.protocol != preset.protocol:
        return False
    if preset.is_custom or existing.is_custom:
        return _clean(existing.base_url).rstrip("/") == _clean(preset.base_url).rstrip("/")
    return True


def provider_id_for_save(preset: ProviderPreset) -> str:
    """The pinned storage id for a custom profile; plain for fixed built-ins."""
    return encode_stored_provider_id(preset)


def presets(environ: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """Public preset list for the owner form. No URL, no key, no secret."""
    out: list[dict[str, Any]] = []
    for preset in _profile_map(environ).values():
        if preset.is_bundled and not bundled_available(environ):
            continue
        out.append(preset.public())
    return out


# ---------------------------------------------------------------------------
# Saved row (ciphertext only) with a short process cache
# ---------------------------------------------------------------------------

_LOCK = threading.Lock()
_config_cache: tuple[float, str | None, SavedConfig | None] | None = None
_config_cache_failed_at: float | None = None


def invalidate_config_cache() -> None:
    """Forget the saved-row cache: after a save and in tests."""
    global _config_cache, _config_cache_failed_at
    with _LOCK:
        _config_cache = None
        _config_cache_failed_at = None


def _json_line(text: str) -> dict[str, Any]:
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            value = json.loads(line)
            return value if isinstance(value, dict) else {}
    return {}


def _read_install_row() -> tuple[str | None, SavedConfig | None]:
    """One query: the install tenant and its saved model row (ciphertext only)."""
    sql = """
        select coalesce(json_build_object(
                 'tenant_id', i.tenant_id::text,
                 'provider_id', c.provider_id,
                 'model', c.model,
                 'key_ciphertext', c.api_key_ciphertext,
                 'custom_base_url', c.custom_base_url,
                 'custom_protocol', c.custom_protocol,
                 'verified_at', to_char(c.verified_at at time zone 'UTC',
                                        'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
                 'updated_at', to_char(c.updated_at at time zone 'UTC',
                                       'YYYY-MM-DD"T"HH24:MI:SS"Z"')
               )::text, '{}')
          from public.install_claim i
          left join public.tenant_model_config c on c.tenant_id = i.tenant_id
         order by i.id
         limit 1
    """
    row = _json_line(db.psql_service(sql))
    tenant_id = _clean(row.get("tenant_id")) or None
    if not tenant_id or not _clean(row.get("provider_id")):
        return tenant_id, None
    saved = SavedConfig(
        tenant_id=tenant_id,
        provider_id=_clean(row.get("provider_id")),
        model=_clean(row.get("model")),
        api_key_ciphertext=(_clean(row.get("key_ciphertext")) or None),
        verified_at=(_clean(row.get("verified_at")) or None),
        updated_at=(_clean(row.get("updated_at")) or None),
        custom_base_url=(_clean(row.get("custom_base_url")) or None),
        custom_protocol=(_clean(row.get("custom_protocol")) or None),
    )
    return tenant_id, saved


def load_saved_config(*, refresh: bool = False, environ: Mapping[str, str] | None = None) -> SavedConfig | None:
    """Return the saved row for the install tenant, or ``None``.

    ``environ`` supplied means an injected configuration (tests, alternate
    resolver): the database is never consulted. A store failure serves the
    last-known-good row when one exists, so a selected provider is not silently
    replaced by another during an outage. With no cached row the existing
    environment/bundled fallback applies and :func:`store_degraded` reports it.
    """
    global _config_cache, _config_cache_failed_at
    if environ is not None:
        return None
    now = time.monotonic()
    with _LOCK:
        cached = _config_cache
        if (
            not refresh
            and cached is not None
            and now - cached[0] < CONFIG_CACHE_TTL_SECONDS
        ):
            return cached[2]
        if (
            not refresh
            and cached is None
            and _config_cache_failed_at is not None
            and now - _config_cache_failed_at < CONFIG_CACHE_TTL_SECONDS
        ):
            return None
    try:
        tenant_id, saved = _read_install_row()
    except Exception:  # noqa: BLE001 - a store outage must not break every turn
        with _LOCK:
            _config_cache_failed_at = now
            cached = _config_cache
        return cached[2] if cached is not None else None
    with _LOCK:
        _config_cache = (now, tenant_id, saved)
        _config_cache_failed_at = None
    return saved


def store_degraded() -> bool:
    """True when the last saved-row read failed; callers surface it explicitly."""
    with _LOCK:
        return _config_cache_failed_at is not None


def install_tenant_id(*, refresh: bool = False) -> str | None:
    """The install's tenant id from Postgres. ``None`` when unclaimed/unavailable."""
    load_saved_config(refresh=refresh)
    with _LOCK:
        cached = _config_cache
        return cached[1] if cached else None


def save_config(
    tenant_id: str,
    provider_id: str,
    model: str,
    ciphertext: str | None,
    *,
    actor_id: str,
    custom_base_url: str | None = None,
    custom_protocol: str | None = None,
) -> None:
    """Upsert the verified destination. The caller has already probed it.

    Every value is bound as a ``%s`` parameter; a custom URL is stored so the
    runtime can rebuild the destination, and the pinned ``provider_id`` keeps
    the credential bound to exactly that URL.
    """
    sql = """
        insert into public.tenant_model_config
            (tenant_id, provider_id, model, api_key_ciphertext, verified_at,
             updated_by, updated_at, custom_base_url, custom_protocol)
        values (%s::uuid, %s, %s, %s, now(), %s::uuid, now(), %s, %s)
        on conflict (tenant_id) do update set
            provider_id = excluded.provider_id,
            model = excluded.model,
            api_key_ciphertext = excluded.api_key_ciphertext,
            verified_at = excluded.verified_at,
            updated_by = excluded.updated_by,
            updated_at = now(),
            custom_base_url = excluded.custom_base_url,
            custom_protocol = excluded.custom_protocol
    """
    params = (
        tenant_id,
        provider_id,
        model,
        ciphertext,
        actor_id,
        custom_base_url,
        custom_protocol,
    )
    try:
        db.execute_service(sql, params)
    except Exception as exc:  # noqa: BLE001 - typed boundary below
        raise ModelStoreError("model configuration store unavailable") from exc
    invalidate_config_cache()


def stored_key(saved: SavedConfig | None) -> str:
    """Decrypt the saved key for an owner-only call; ``""`` when absent.

    The cipher comes from the server process environment, never from an
    injected LLM mapping (which only carries transport settings).
    """
    if saved is None or not saved.api_key_ciphertext:
        return ""
    try:
        return model_credentials.decrypt_secret(saved.api_key_ciphertext)
    except model_credentials.CredentialStorageError:
        return ""


# ---------------------------------------------------------------------------
# Effective configuration
# ---------------------------------------------------------------------------


def effective_config(
    environ: Mapping[str, str] | None = None,
    *,
    use_saved: bool = True,
) -> EffectiveConfig:
    """Resolve operator → saved → bundled → none, exactly once for every caller."""
    source_env = _env(environ)
    source = env_source(source_env)
    if source == "operator":
        degraded = store_degraded()
        return EffectiveConfig(
            source="operator",
            base_url=_clean(source_env.get("LLM_BASE_URL")),
            api_key=_clean(source_env.get("LLM_API_KEY")),
            model=_clean(source_env.get("LLM_MODEL")),
            provider=_clean(source_env.get("LLM_PROVIDER")) or ADAPTER,
            store_degraded=degraded,
        )
    if use_saved:
        saved = load_saved_config(environ=environ)
        degraded = store_degraded()
        if saved is not None:
            profile_id, _pin = parse_stored_provider_id(saved.provider_id)
            state, preset = saved_destination_state(saved, environ)
        else:
            profile_id, state, preset = "", "", None
        if saved is not None and preset is None:
            # A saved selection is authoritative. A removed/unknown profile is
            # an explicit unavailable state, never a silent fallback.
            return EffectiveConfig(
                source="saved_unavailable",
                model=saved.model,
                provider_id=profile_id,
                tenant_id=saved.tenant_id,
                verified_at=saved.verified_at,
                store_degraded=degraded,
            )
        if saved is not None and state in (
            SAVED_BINDING_UNPINNED,
            SAVED_BINDING_CHANGED,
        ):
            # Fail closed before any credential, catalog request or prompt can
            # reach the new destination. The owner must Save to rebind.
            source_state = (
                STATE_DESTINATION_UNPINNED
                if state == SAVED_BINDING_UNPINNED
                else STATE_DESTINATION_CHANGED
            )
            return EffectiveConfig(
                source=source_state,
                model=saved.model,
                provider=preset.protocol,
                provider_id=preset.id,
                tenant_id=saved.tenant_id,
                verified_at=saved.verified_at,
                api_version=preset.api_version,
                catalog=preset.catalog,
                store_degraded=degraded,
            )
        if saved is not None and state != SAVED_BINDING_VALID:
            return EffectiveConfig(
                source="saved_unavailable",
                model=saved.model,
                provider_id=profile_id,
                tenant_id=saved.tenant_id,
                verified_at=saved.verified_at,
                store_degraded=degraded,
            )
        if saved is not None and preset is not None:
            return EffectiveConfig(
                source="saved",
                base_url=preset.base_url,
                api_key=stored_key(saved) or ("" if preset.requires_key else BUNDLED_API_KEY),
                model=saved.model,
                provider=preset.protocol,
                provider_id=preset.id,
                tenant_id=saved.tenant_id,
                verified_at=saved.verified_at,
                api_version=preset.api_version,
                catalog=preset.catalog,
                store_degraded=degraded,
            )
    if source == "bundled":
        degraded = store_degraded()
        return EffectiveConfig(
            source="bundled",
            base_url=_clean(source_env.get("LLM_BASE_URL")) or BUNDLED_BASE_URL,
            api_key=_clean(source_env.get("LLM_API_KEY")) or BUNDLED_API_KEY,
            model=_clean(source_env.get("LLM_MODEL")) or BUNDLED_MODEL,
            provider_id="bundled_ollama",
            store_degraded=degraded,
        )
    return EffectiveConfig(source="none", store_degraded=store_degraded())


def effective_llm_env(environ: Mapping[str, str] | None = None) -> Mapping[str, str]:
    """Environment view for the provider adapter.

    Operator, bundled and unconfigured installs get their environment back
    unchanged, so no existing behaviour moves. Only a saved destination is
    overlaid, and only when this call owns the process environment (an injected
    ``environ`` is never silently replaced).
    """
    config = effective_config(environ)
    source_env = _env(environ)
    if config.source == "saved_unavailable":
        return {"LLM_PROVIDER": "__saved_profile_unavailable__"}
    if config.source in (STATE_DESTINATION_UNPINNED, STATE_DESTINATION_CHANGED):
        # Force a typed ProviderNotConfigured instead of allowing the source
        # environment (often the bundled default) to serve a different provider.
        return {"LLM_PROVIDER": "__saved_destination_unavailable__"}
    if config.source != "saved":
        return source_env
    overlay = dict(source_env)
    overlay["LLM_BASE_URL"] = config.base_url
    overlay["LLM_API_KEY"] = config.api_key
    overlay["LLM_MODEL"] = config.model
    overlay["LLM_PROVIDER"] = config.provider
    if config.api_version:
        overlay["ANTHROPIC_VERSION"] = config.api_version
    return overlay


# ---------------------------------------------------------------------------
# Public facade wrappers
# ---------------------------------------------------------------------------
#
# Probe/readiness and owner-selection logic live in smaller modules. Keeping
# these thin wrappers preserves the module path and monkeypatch seams used by
# callers and tests.


def probe(
    base_url: str,
    api_key: str,
    model: str,
    *,
    timeout: float = PROBE_TIMEOUT_SECONDS,
    protocol: str = ADAPTER,
    catalog: str = "",
    api_version: str = "",
) -> Readiness:
    from src.model_readiness import probe as _probe

    return _probe(
        base_url,
        api_key,
        model,
        timeout=timeout,
        protocol=protocol,
        catalog=catalog,
        api_version=api_version,
    )


def reset_probe_cache() -> None:
    from src.model_readiness import reset_probe_cache as _reset

    _reset()


def readiness(config: EffectiveConfig, *, refresh: bool = False) -> Readiness:
    from src.model_readiness import readiness as _readiness

    return _readiness(config, refresh=refresh)


def readiness_json(
    config: EffectiveConfig, result: Readiness, saved: SavedConfig | None = None
) -> dict[str, Any]:
    from src.model_readiness import readiness_json as _readiness_json

    return _readiness_json(config, result, saved)


def validate_selection(
    provider_id: str,
    model: str,
    api_key: str | None,
    *,
    allow_missing_key: bool = False,
    base_url: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> tuple[ProviderPreset, str, str | None]:
    from src.model_selection import validate_selection as _validate

    return _validate(
        provider_id,
        model,
        api_key,
        allow_missing_key=allow_missing_key,
        base_url=base_url,
        environ=environ,
    )


def resolve_selection_preset(
    provider_id: str,
    base_url: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> ProviderPreset:
    """Resolve a destination for a read-only catalog fetch (no model yet)."""
    from src.model_selection import resolve_preset as _resolve

    return _resolve(provider_id, base_url, environ=environ)


def resolution_for(
    preset: ProviderPreset,
    model: str,
    api_key: str | None,
    *,
    existing_key: str = "",
) -> EffectiveConfig:
    from src.model_selection import resolution_for as _resolution

    return _resolution(preset, model, api_key, existing_key=existing_key)


__all__ = [
    "ADAPTER",
    "BUNDLED_API_KEY",
    "BUNDLED_BASE_URL",
    "BUNDLED_MODEL",
    "CONFIG_CACHE_TTL_SECONDS",
    "EffectiveConfig",
    "MAX_BODY_BYTES",
    "ModelSetupError",
    "ModelStoreError",
    "PROBE_CACHE_TTL_SECONDS",
    "PROBE_TIMEOUT_SECONDS",
    "PRESETS",
    "ProfileConfigError",
    "ProviderPreset",
    "Readiness",
    "REASON_CATALOG_UNSUPPORTED",
    "REASON_DESTINATION_CHANGED",
    "REASON_DESTINATION_UNPINNED",
    "REASON_SAVED_PROFILE_UNAVAILABLE",
    "SavedConfig",
    "STATE_CATALOG_UNSUPPORTED",
    "STATE_DESTINATION_CHANGED",
    "STATE_DESTINATION_UNPINNED",
    "STATE_SAVED_PROFILE_UNAVAILABLE",
    "bundled_available",
    "effective_config",
    "effective_llm_env",
    "env_source",
    "get_profile",
    "install_tenant_id",
    "invalidate_config_cache",
    "is_bundled_target",
    "is_ollama_target",
    "load_saved_config",
    "model_matches",
    "presets",
    "provider_id_for_save",
    "probe",
    "readiness",
    "readiness_json",
    "reset_probe_cache",
    "resolution_for",
    "resolve_selection_preset",
    "same_saved_destination",
    "save_config",
    "saved_destination_state",
    "store_degraded",
    "stored_key",
    "validate_selection",
]

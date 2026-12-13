"""Readiness/probe helpers for one effective model configuration.

This module keeps the probe, its per-destination cache and the owner-readable
payload out of the already-large ``src.model_config`` facade. The facade
re-exports the same public names, and tests may continue to patch
``model_config.probe``: ``readiness`` resolves that name dynamically from the
facade so a monkeypatch still wins.
"""

from __future__ import annotations

import hashlib
import threading
import time
from typing import TYPE_CHECKING, Any

from src import model_credentials
from src.model_catalog import (
    CODE_CATALOG_UNSUPPORTED,
    CODE_INVALID_KEY,
    CODE_LOADING,
    CatalogError,
    fetch_catalog,
)
from src.model_profiles import ANTHROPIC_CATALOG, ANTHROPIC_PROTOCOL, OPENAI_CATALOG, profile_config_error

if TYPE_CHECKING:
    from src.model_config import EffectiveConfig, Readiness, SavedConfig

_probe_cache: dict[str, tuple[float, "Readiness"]] = {}
_probe_lock = threading.Lock()


def probe(
    base_url: str,
    api_key: str,
    model: str,
    *,
    timeout: float = 2.5,
    protocol: str = "openai_compat",
    catalog: str = "",
    api_version: str = "",
) -> "Readiness":
    """One catalog read. Distinguishes unconfigured, unreachable, loading,
    invalid key, missing model, no catalog and verified. Never raises on a bad
    endpoint and never probes a profile that publishes no catalog."""
    from src import model_config as mc

    if not base_url.strip():
        return mc.Readiness(
            state=mc.STATE_NOT_CONFIGURED, reason=mc.REASON_NO_ENDPOINT, checked="none"
        )
    selected = protocol if protocol in (mc.ADAPTER, ANTHROPIC_PROTOCOL) else mc.ADAPTER
    selected_catalog = catalog or (
        ANTHROPIC_CATALOG if selected == ANTHROPIC_PROTOCOL else OPENAI_CATALOG
    )
    if selected_catalog == "none":
        return mc.Readiness(
            state=mc.STATE_CATALOG_UNSUPPORTED,
            provider=selected,
            configured_model=model.strip(),
            reason=mc.REASON_CATALOG_UNSUPPORTED,
            checked="none",
        )
    try:
        listed = fetch_catalog(
            selected,
            base_url.strip(),
            api_key.strip(),
            timeout=timeout,
            api_version=api_version.strip(),
            catalog=selected_catalog,
        )
    except CatalogError as exc:
        state = {
            CODE_INVALID_KEY: mc.STATE_INVALID_KEY,
            CODE_LOADING: mc.STATE_LOADING,
            CODE_CATALOG_UNSUPPORTED: mc.STATE_CATALOG_UNSUPPORTED,
        }.get(exc.code, mc.STATE_UNREACHABLE)
        return mc.Readiness(
            state=state,
            provider=selected,
            configured_model=model.strip(),
            reason=exc.message,
            checked="none" if state == mc.STATE_CATALOG_UNSUPPORTED else "models_catalog",
        )
    ollama = selected == mc.ADAPTER and mc.is_ollama_target(base_url)
    resolved = mc.model_matches(model, listed, ollama=ollama)
    if resolved is None:
        return mc.Readiness(
            state=mc.STATE_MODEL_MISSING,
            provider=selected,
            configured_model=model.strip(),
            reason=mc.REASON_NOT_LISTED,
        )
    return mc.Readiness(
        state=mc.STATE_VERIFIED,
        provider=selected,
        configured_model=model.strip(),
        resolved_model=resolved,
    )


def reset_probe_cache() -> None:
    with _probe_lock:
        _probe_cache.clear()


def _fingerprint(config: "EffectiveConfig") -> str:
    digest = (
        hashlib.sha256(config.api_key.encode("utf-8")).hexdigest()[:16]
        if config.api_key
        else ""
    )
    return "|".join(
        (
            config.source,
            config.provider,
            config.base_url,
            config.model,
            config.catalog,
            config.api_version,
            digest,
        )
    )


def readiness(config: "EffectiveConfig", *, refresh: bool = False) -> "Readiness":
    """Cached readiness for one exact configuration; rotates with the key."""
    from src import model_config as mc

    blocked = {
        mc.STATE_DESTINATION_CHANGED: mc.REASON_DESTINATION_CHANGED,
        mc.STATE_DESTINATION_UNPINNED: mc.REASON_DESTINATION_UNPINNED,
    }
    if config.source in blocked:
        return mc.Readiness(
            state=config.source,
            provider=config.provider,
            configured_model=config.model,
            reason=blocked[config.source],
            checked="none",
        )
    if config.source == "saved_unavailable":
        return mc.Readiness(
            state=mc.STATE_SAVED_PROFILE_UNAVAILABLE,
            provider=config.provider,
            configured_model=config.model,
            reason=mc.REASON_SAVED_PROFILE_UNAVAILABLE,
            checked="none",
        )
    if not config.base_url:
        return mc.Readiness(
            state=mc.STATE_NOT_CONFIGURED, reason=mc.REASON_NO_ENDPOINT, checked="none"
        )
    if not config.api_key:
        return mc.Readiness(
            state=mc.STATE_NOT_CONFIGURED, reason=mc.REASON_CREDENTIALS, checked="none"
        )
    key = _fingerprint(config)
    now = time.monotonic()
    with _probe_lock:
        cached = _probe_cache.get(key)
        if not refresh and cached is not None and now - cached[0] < mc.PROBE_CACHE_TTL_SECONDS:
            return cached[1]
    result = mc.probe(
        config.base_url,
        config.api_key,
        config.model,
        protocol=config.provider,
        catalog=config.catalog,
        api_version=config.api_version,
    )
    with _probe_lock:
        _probe_cache[key] = (now, result)
        if len(_probe_cache) > 64:
            for stale in sorted(_probe_cache, key=lambda k: _probe_cache[k][0])[:32]:
                _probe_cache.pop(stale, None)
    return result


def readiness_json(
    config: "EffectiveConfig", result: "Readiness", saved: "SavedConfig | None" = None
) -> dict[str, Any]:
    """The owner payload: no URL, no key, no ciphertext, no upstream text."""
    from src import model_config as mc

    preset = mc.get_profile(config.provider_id or "")
    blocked = config.source in (
        mc.STATE_DESTINATION_CHANGED,
        mc.STATE_DESTINATION_UNPINNED,
    )
    api_version = config.api_version
    if not api_version and config.provider == ANTHROPIC_PROTOCOL:
        from src.providers.anthropic_messages import DEFAULT_API_VERSION

        api_version = DEFAULT_API_VERSION
    key_hint = ""
    if config.source == "saved" and preset is not None and preset.requires_key:
        plain = mc.stored_key(saved)
        key_hint = model_credentials.key_hint(plain) if plain else ""
    return {
        "ok": True,
        "source": config.source,
        "state": result.state,
        "provider_id": (
            config.provider_id
            if config.source in (
                "saved",
                "saved_unavailable",
                mc.STATE_DESTINATION_CHANGED,
                mc.STATE_DESTINATION_UNPINNED,
                "bundled",
            )
            else None
        ),
        "provider_label": (
            "Saved destination needs reselection"
            if blocked
            else preset.label
            if preset is not None
            else (
                "Saved model profile unavailable"
                if config.source == "saved_unavailable"
                else "Operator-configured endpoint"
                if config.source == "operator"
                else ""
            )
        ),
        "adapter": config.provider,
        "protocol": config.provider,
        "api_version": api_version or None,
        "catalog": config.catalog or None,
        "configured_model": result.configured_model or config.model,
        "model": result.resolved_model or result.configured_model or config.model,
        "reason": result.reason,
        "checked": result.checked,
        "key_saved": bool(config.source == "saved" and saved and saved.api_key_ciphertext),
        "key_hint": key_hint,
        "verified_at": config.verified_at if config.source == "saved" else None,
        "operator_managed": config.source == "operator",
        "store_degraded": config.store_degraded,
        "profiles_error": profile_config_error(),
        "presets": mc.presets(),
        "storage": model_credentials.storage_key_source(),
    }


__all__ = ["probe", "readiness", "readiness_json", "reset_probe_cache"]

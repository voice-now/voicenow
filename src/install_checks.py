"""First-run readiness probe for the public ``/api/install/state`` route.

The install strip must not claim the model is ready merely because an adapter
can be constructed: :func:`model_check` asks the configured OpenAI-compatible
endpoint for its ``/models`` list and reports what actually answered. The
configured endpoint may be remote, so the copy says "Model endpoint", never
"local model".

This is the **public** probe, so it only reads the operator/bundled environment
and never the owner-saved configuration: an unauthenticated page load must not
become a way to drive an outbound request with form-supplied credentials. The
authenticated owner route (``/api/model/status``) uses the same private resolver
and probe with caches scoped to the exact saved destination.

The result is non-secret by construction: the URL and the key never appear in
the payload. A short in-process cache keeps a burst of page loads from hammering
the endpoint; :func:`reset_model_check_cache` clears it for tests.

An Ollama endpoint lists ``llama3.2`` as ``llama3.2:latest``. For a positively
identified Ollama target only, a missing tag is normalised to ``:latest``; an
explicit tag and every other endpoint keep exact matching. A catalog answer
proves the endpoint answered and lists the model — it is not an inference test.
"""

from __future__ import annotations

import os
import time
from collections.abc import Mapping
from typing import NotRequired, TypedDict

from src import model_config

#: The endpoint gets one short attempt; a page load must not hang on it.
PROBE_TIMEOUT_SECONDS = model_config.PROBE_TIMEOUT_SECONDS
#: A page load cannot hit the endpoint more than once per this window.
CACHE_TTL_SECONDS = 10.0

_REASON_NO_ENDPOINT = model_config.REASON_NO_ENDPOINT
_REASON_UNREACHABLE = model_config.REASON_UNREACHABLE
_REASON_NOT_LISTED = model_config.REASON_NOT_LISTED
_REASON_INVALID_KEY = model_config.REASON_INVALID_KEY
_REASON_LOADING = model_config.REASON_LOADING
_REASON_CATALOG_UNSUPPORTED = model_config.REASON_CATALOG_UNSUPPORTED

_STATE_REASONS = {
    model_config.STATE_UNREACHABLE: _REASON_UNREACHABLE,
    model_config.STATE_LOADING: _REASON_LOADING,
    model_config.STATE_INVALID_KEY: _REASON_INVALID_KEY,
    model_config.STATE_MODEL_MISSING: _REASON_NOT_LISTED,
    model_config.STATE_NOT_CONFIGURED: _REASON_NO_ENDPOINT,
    model_config.STATE_CATALOG_UNSUPPORTED: _REASON_CATALOG_UNSUPPORTED,
}


class ModelCheck(TypedDict):
    """Non-secret answer for the "Model endpoint" row of the first-run strip.

    ``model`` is present only when configured, ``reason`` only when not.
    """

    configured: bool
    provider: str | None
    model: NotRequired[str]
    reason: NotRequired[str]


# (monotonic timestamp, env fingerprint, result) of the last probe.
_cache: tuple[float, tuple[str, str, str, str, str, str], ModelCheck] | None = None


def reset_model_check_cache() -> None:
    """Forget the cached probe result (tests; also after an env change)."""
    global _cache
    _cache = None


def model_check(environ: Mapping[str, str] | None = None) -> ModelCheck:
    """Probe the operator/bundled endpoint; never raise and never leak secrets."""
    global _cache
    env = os.environ if environ is None else environ
    provider = (env.get("LLM_PROVIDER") or "").strip() or None
    # The same resolver the runtime uses, restricted to the operator/bundled
    # environment: the public probe never reads the owner-saved row.
    config = model_config.effective_config(env, use_saved=False)
    base_url = config.base_url
    api_key = config.api_key
    model = config.model
    protocol = config.provider
    catalog = config.catalog
    api_version = config.api_version or (env.get("ANTHROPIC_VERSION") or "").strip()

    if not base_url:
        return {"configured": False, "provider": provider, "reason": _REASON_NO_ENDPOINT}

    # The cached probe is keyed on the exact configuration, so changing any of
    # these values cannot reuse another endpoint's answer.
    fingerprint = (base_url, api_key, model, protocol, catalog, api_version)
    cached = _cache
    if (
        cached is not None
        and cached[1] == fingerprint
        and time.monotonic() - cached[0] < CACHE_TTL_SECONDS
    ):
        return cached[2]

    result = _probe_view(base_url, api_key, model, provider, protocol, catalog, api_version)
    _cache = (time.monotonic(), fingerprint, result)
    return result


def _probe_view(
    base_url: str,
    api_key: str,
    model: str,
    provider: str | None,
    protocol: str,
    catalog: str,
    api_version: str,
) -> ModelCheck:
    """Map the shared probe onto the public strip's historical shape."""
    label = provider or model_config.ADAPTER
    readiness = model_config.probe(
        base_url,
        api_key,
        model,
        timeout=PROBE_TIMEOUT_SECONDS,
        protocol=protocol,
        catalog=catalog,
        api_version=api_version,
    )
    if readiness.state == model_config.STATE_VERIFIED:
        return {
            "configured": True,
            "provider": label,
            "model": readiness.configured_model
            or readiness.resolved_model
            or model,
        }
    return {
        "configured": False,
        "provider": label,
        "reason": _STATE_REASONS.get(readiness.state, _REASON_UNREACHABLE),
    }


__all__ = [
    "CACHE_TTL_SECONDS",
    "ModelCheck",
    "PROBE_TIMEOUT_SECONDS",
    "model_check",
    "reset_model_check_cache",
]

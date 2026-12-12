"""First-run readiness probes for ``/api/install/state``.

The install strip must not claim the model is ready merely because an adapter
can be constructed: :func:`model_check` asks the configured OpenAI-compatible
endpoint for its ``/models`` list and reports what actually answered. The
configured endpoint may be remote, so the copy says "Model endpoint", never
"local model".

The result is non-secret by construction: the URL and the key stay inside this
module and never appear in the payload. A short in-process cache keeps a burst
of page loads from hammering the endpoint; :func:`reset_model_check_cache`
clears it for tests.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
from collections.abc import Mapping
from typing import NotRequired, TypedDict

#: The endpoint gets one short attempt; a page load must not hang on it.
PROBE_TIMEOUT_SECONDS = 2.5
#: A page load cannot hit the endpoint more than once per this window.
CACHE_TTL_SECONDS = 10.0
#: The only LLM adapter today, used when ``LLM_PROVIDER`` is unset.
_DEFAULT_PROVIDER = "openai_compat"
#: Defensive cap: a hostile or broken endpoint cannot return an unbounded body.
_MAX_BODY_BYTES = 1 << 20

_ENV_BASE_URL = "LLM_BASE_URL"
_ENV_API_KEY = "LLM_API_KEY"
_ENV_MODEL = "LLM_MODEL"
_ENV_PROVIDER = "LLM_PROVIDER"

_REASON_NO_ENDPOINT = "no endpoint configured"
_REASON_UNREACHABLE = "endpoint unreachable"
_REASON_NOT_LISTED = "model not listed"


class ModelCheck(TypedDict):
    """Non-secret answer for the "Model endpoint" row of the first-run strip.

    ``model`` is present only when configured, ``reason`` only when not.
    """

    configured: bool
    provider: str | None
    model: NotRequired[str]
    reason: NotRequired[str]


# (monotonic timestamp, env fingerprint, result) of the last probe.
_cache: tuple[float, tuple[str, str, str, str], ModelCheck] | None = None


def reset_model_check_cache() -> None:
    """Forget the cached probe result (tests; also after an env change)."""
    global _cache
    _cache = None


def model_check(environ: Mapping[str, str] | None = None) -> ModelCheck:
    """Probe the configured LLM endpoint; never raise and never leak secrets."""
    global _cache
    env = os.environ if environ is None else environ
    base_url = (env.get(_ENV_BASE_URL) or "").strip()
    api_key = (env.get(_ENV_API_KEY) or "").strip()
    model = (env.get(_ENV_MODEL) or "").strip()
    provider = (env.get(_ENV_PROVIDER) or "").strip() or None

    if not base_url:
        return {"configured": False, "provider": provider, "reason": _REASON_NO_ENDPOINT}

    fingerprint = (base_url, api_key, model, provider or "")
    cached = _cache
    if (
        cached is not None
        and cached[1] == fingerprint
        and time.monotonic() - cached[0] < CACHE_TTL_SECONDS
    ):
        return cached[2]

    result = _probe(base_url, api_key, model, provider)
    _cache = (time.monotonic(), fingerprint, result)
    return result


def _probe(base_url: str, api_key: str, model: str, provider: str | None) -> ModelCheck:
    """One attempt against ``GET {base}/models``; every failure is a typed answer."""
    label = provider or _DEFAULT_PROVIDER
    try:
        listed = _list_models(base_url, api_key)
    except Exception:  # noqa: BLE001 - the row says "not configured" instead of a 500
        return {"configured": False, "provider": label, "reason": _REASON_UNREACHABLE}

    if not listed or (model and model not in listed):
        return {"configured": False, "provider": label, "reason": _REASON_NOT_LISTED}
    return {"configured": True, "provider": label, "model": model or listed[0]}


def _list_models(base_url: str, api_key: str) -> list[str]:
    """Return the model ids the endpoint lists; raise when it cannot be read."""
    request = urllib.request.Request(base_url.rstrip("/") + "/models", method="GET")
    request.add_header("Accept", "application/json")
    if api_key:
        request.add_header("Authorization", f"Bearer {api_key}")
    with urllib.request.urlopen(request, timeout=PROBE_TIMEOUT_SECONDS) as response:  # noqa: S310 - operator-configured endpoint
        body = response.read(_MAX_BODY_BYTES)
    return _model_ids(json.loads(body))


def _model_ids(payload: object) -> list[str]:
    """Read the OpenAI-compatible ``{"data": [{"id": ...}]}`` shape, or a bare list."""
    entries = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(entries, list):
        raise ValueError("model list missing")
    ids: list[str] = []
    for entry in entries:
        if isinstance(entry, str):
            ids.append(entry)
        elif isinstance(entry, dict) and isinstance(entry.get("id"), str):
            ids.append(entry["id"])
    return ids

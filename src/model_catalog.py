"""Bounded model-catalog reads with protocol-native auth.

Part of ``src/model_config``'s readiness probe, kept separate so the resolver
does not grow. No request body is sent. Redirects are refused, the response is
capped and no URL, key or upstream text is returned.

Protocol auth is native:

* ``openai_compat``: ``GET {base}/models`` with ``Authorization: Bearer``.
* ``anthropic_messages``: ``GET {base}/v1/models`` (or ``/models`` when the base
  already ends in ``/v1``) with ``x-api-key`` and ``anthropic-version``.

A profile with no catalog is a distinct result (``catalog_unsupported``), not
an inference proof. A 404/405 catalog response means the endpoint does not
publish a list; it is not reported as an unreachable endpoint.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Mapping
from urllib.parse import urlsplit

#: Defensive cap: a broken or hostile endpoint cannot return an unbounded body.
MAX_BODY_BYTES = 1 << 20

CODE_INVALID_KEY = "invalid_key"
CODE_LOADING = "loading"
CODE_UNREACHABLE = "unreachable"
CODE_CATALOG_UNSUPPORTED = "catalog_unsupported"

_ANTHROPIC = "anthropic_messages"
_OPENAI = "openai_compat"


class CatalogError(RuntimeError):
    """A bounded catalog refusal; contains no upstream body or endpoint."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: a saved credential must not be forwarded to a new host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, D401
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


_opener = urllib.request.build_opener(_NoRedirect)


def _default_anthropic_version() -> str:
    from src.providers.anthropic_messages import DEFAULT_API_VERSION

    return DEFAULT_API_VERSION


def _catalog_url(protocol: str, base_url: str) -> str:
    base = base_url.rstrip("/")
    if protocol == _ANTHROPIC:
        parts = urlsplit(base)
        path = parts.path.rstrip("/")
        if not path:
            return f"{base}/v1/models"
        if path == "/v1":
            return f"{base}/models"
        raise CatalogError(CODE_UNREACHABLE, "model catalog endpoint is not supported")
    return f"{base}/models"


def _validate_catalog_url(url: str) -> None:
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        raise CatalogError(CODE_UNREACHABLE, "endpoint unreachable") from None
    if (
        parts.scheme not in ("http", "https")
        or not host
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
    ):
        raise CatalogError(CODE_UNREACHABLE, "endpoint unreachable")


def _model_ids(payload: object) -> list[str]:
    entries = payload.get("data") if isinstance(payload, Mapping) else payload
    if not isinstance(entries, list):
        raise ValueError("model list missing")
    ids: list[str] = []
    for entry in entries:
        if isinstance(entry, str):
            ids.append(entry)
        elif isinstance(entry, Mapping) and isinstance(entry.get("id"), str):
            ids.append(entry["id"])
    return ids


def fetch_catalog(
    protocol: str,
    base_url: str,
    api_key: str,
    *,
    timeout: float,
    api_version: str = "",
    catalog: str = "",
) -> list[str]:
    """Return the endpoint's model ids; raises :class:`CatalogError` on refusal.

    ``catalog="none"`` is refused without a request so the caller can report a
    distinct non-catalog state.
    """
    if catalog == "none":
        raise CatalogError(CODE_CATALOG_UNSUPPORTED, "model catalog not published")
    try:
        url = _catalog_url(protocol, base_url)
    except ValueError:
        raise CatalogError(CODE_UNREACHABLE, "endpoint unreachable") from None
    _validate_catalog_url(url)
    request = urllib.request.Request(url, method="GET")
    request.add_header("Accept", "application/json")
    if protocol == _ANTHROPIC:
        if api_key:
            request.add_header("x-api-key", api_key)
        request.add_header("anthropic-version", api_version or _default_anthropic_version())
    elif api_key:
        request.add_header("Authorization", f"Bearer {api_key}")
    try:
        with _opener.open(request, timeout=timeout) as response:  # noqa: S310 - server-defined profile
            body = response.read(MAX_BODY_BYTES + 1)
    except urllib.error.HTTPError as exc:
        code = int(exc.code or 0)
        if code in (401, 403):
            raise CatalogError(CODE_INVALID_KEY, "invalid key") from None
        if code in (404, 405):
            raise CatalogError(CODE_CATALOG_UNSUPPORTED, "model catalog not published") from None
        if code in (408, 425, 429, 503):
            raise CatalogError(CODE_LOADING, "model endpoint loading") from None
        raise CatalogError(CODE_UNREACHABLE, "endpoint unreachable") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise CatalogError(CODE_UNREACHABLE, "endpoint unreachable") from None
    if len(body) > MAX_BODY_BYTES:
        raise CatalogError(CODE_UNREACHABLE, "endpoint unreachable")
    try:
        return _model_ids(json.loads(body))
    except (ValueError, TypeError, UnicodeDecodeError):
        raise CatalogError(CODE_UNREACHABLE, "endpoint unreachable") from None


__all__ = [
    "CODE_CATALOG_UNSUPPORTED",
    "CODE_INVALID_KEY",
    "CODE_LOADING",
    "CODE_UNREACHABLE",
    "MAX_BODY_BYTES",
    "CatalogError",
    "fetch_catalog",
]

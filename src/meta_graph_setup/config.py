"""Graph version/base resolution and secret redaction.

One responsibility per module; see :mod:`src.meta_graph_setup`.
"""
from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urlsplit

from .constants import (
    ACCESS_TOKEN_MIN_LENGTH,
    ACCESS_TOKEN_PREFIX,
    GRAPH_BASE_DEFAULT,
    GRAPH_DEFAULT_VERSION,
    _VERSION_PATTERN,
)

def graph_version() -> str:
    """Graph API version from config, locked to ``vNN.N`` so env cannot inject a URL."""
    value = (os.environ.get("META_GRAPH_VERSION") or GRAPH_DEFAULT_VERSION).strip()
    return value if _VERSION_PATTERN.fullmatch(value) else GRAPH_DEFAULT_VERSION


def graph_base_url() -> str:
    """Graph API base URL from config, defaulting to Meta's public endpoint.

    ``META_GRAPH_BASE_URL`` exists for proxies and for the local stub server the
    tests run against; it must be an absolute http(s) URL.
    """
    value = (os.environ.get("META_GRAPH_BASE_URL") or GRAPH_BASE_DEFAULT).strip().rstrip("/")
    parsed = urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return GRAPH_BASE_DEFAULT
    return value


def redact_secrets(text: str, token: str = "") -> str:
    """Remove anything secret-shaped from a string before it is stored or shown."""
    value = str(text or "")
    if token:
        value = value.replace(token, "[redacted]")
    value = re.sub(r"(?i)(appsecret_proof|access_token)=[^&\s\"']+", r"\1=[redacted]", value)
    value = re.sub(r"(?i)bearer\s+[A-Za-z0-9._\-]+", "Bearer [redacted]", value)
    return value


def token_shape(value: Any) -> str:
    """Classify a pasted credential by shape alone, never by value.

    Returns ``"access_token"`` when the value looks like a Meta user or
    System User token (starts with ``EAA`` and is longer than 100 characters)
    and ``"invalid_token_format"`` otherwise. Pure, so the decision is
    unit-testable; the returned text never contains the value itself.
    """
    text = str(value or "").strip()
    if text.startswith(ACCESS_TOKEN_PREFIX) and len(text) > ACCESS_TOKEN_MIN_LENGTH:
        return "access_token"
    return "invalid_token_format"

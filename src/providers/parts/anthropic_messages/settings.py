"""Adapter settings: env, endpoint validation, version pin and timeouts.

Part of :mod:`src.providers.anthropic_messages`; imported by the facade.
"""
from __future__ import annotations

import ipaddress
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from src.providers.base import ProviderNotConfigured

ADAPTER_NAME = "anthropic_messages"

#: Current version in the Claude API versioning reference (2026-10-21).
DEFAULT_API_VERSION = "2026-10-21"
#: Defensive cap: a broken or hostile endpoint cannot return an unbounded body.
MAX_BODY_BYTES = 1 << 20
#: Per-read stream budget. ``LLMRequest.timeout_s`` can narrow it per request.
DEFAULT_READ_TIMEOUT_S = 8.0
DEFAULT_CONNECT_TIMEOUT_S = 5.0
#: Hard ceiling on a single read/request budget, even if the operator raises it.
MAX_TIMEOUT_S = 120.0

_VERSION_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LOOPBACK_HOSTS = frozenset({"localhost"})


def _clean(value: object) -> str:
    return str(value or "").strip()


def _env_float(source: Mapping[str, str], name: str, default: float) -> float:
    try:
        return float(source.get(name, default))
    except (TypeError, ValueError):
        return default


def _bounded_timeout(value: float) -> float:
    return min(max(float(value), 0.1), MAX_TIMEOUT_S)


def _is_bounded_loopback(host: str) -> bool:
    text = host.strip().lower()
    if text in _LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(text).is_loopback
    except ValueError:
        return False


def _is_unsafe_ip(host: str) -> bool:
    """Reject unspecified, link-local, multicast and metadata-style IPs."""
    try:
        address = ipaddress.ip_address(host.strip())
    except ValueError:
        return False
    if address.is_loopback:
        return False
    return (
        address.is_unspecified
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
    )


def _validate_base_url(value: str) -> None:
    """Validate the server-side endpoint; never echo the value in the error."""
    try:
        parts = urlsplit(value)
        hostname = parts.hostname
    except ValueError:
        raise ValueError("Anthropic base URL is invalid") from None
    if parts.scheme not in ("http", "https"):
        raise ValueError("Anthropic base URL must use HTTPS (or HTTP only for a loopback fixture)")
    if not hostname:
        raise ValueError("Anthropic base URL must include a host")
    if parts.username or parts.password:
        raise ValueError("Anthropic base URL must not include userinfo")
    if parts.query or parts.fragment:
        raise ValueError("Anthropic base URL must not include a query or fragment")
    try:
        port = parts.port
    except ValueError:
        raise ValueError("Anthropic base URL has an invalid port") from None
    if port == 0:
        raise ValueError("Anthropic base URL has an invalid port")
    if _is_unsafe_ip(hostname):
        raise ValueError("Anthropic base URL points at an unsafe address")
    if parts.scheme == "http" and not _is_bounded_loopback(hostname):
        raise ValueError("Anthropic base URL must use HTTPS outside a loopback fixture")
    path = parts.path.rstrip("/")
    if path not in ("", "/v1"):
        raise ValueError("Anthropic base URL path must be empty or /v1")


@dataclass(frozen=True, slots=True)
class AnthropicMessagesConfig:
    """Transport configuration. Read from the existing ``LLM_*`` environment."""

    base_url: str
    api_key: str
    model: str
    api_version: str = DEFAULT_API_VERSION
    read_timeout_s: float = DEFAULT_READ_TIMEOUT_S
    connect_timeout_s: float = DEFAULT_CONNECT_TIMEOUT_S

    def __post_init__(self) -> None:
        base_url = _clean(self.base_url)
        api_key = _clean(self.api_key)
        model = _clean(self.model)
        api_version = _clean(self.api_version)
        if not base_url:
            raise ValueError("Anthropic base URL is required")
        _validate_base_url(base_url)
        if not api_key:
            raise ValueError("Anthropic API key is required")
        if "\r" in api_key or "\n" in api_key:
            raise ValueError("Anthropic API key contains invalid header characters")
        if not model:
            raise ValueError("Anthropic model is required")
        if not _VERSION_RE.fullmatch(api_version):
            raise ValueError("ANTHROPIC_VERSION must be a YYYY-MM-DD value")
        if not (self.read_timeout_s > 0) or not (self.connect_timeout_s > 0):
            raise ValueError("Anthropic timeouts must be positive")
        object.__setattr__(self, "base_url", base_url)
        object.__setattr__(self, "api_key", api_key)
        object.__setattr__(self, "model", model)
        object.__setattr__(self, "api_version", api_version)
        object.__setattr__(self, "read_timeout_s", _bounded_timeout(self.read_timeout_s))
        object.__setattr__(
            self, "connect_timeout_s", min(_bounded_timeout(self.connect_timeout_s), 30.0)
        )

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> AnthropicMessagesConfig:
        """Build from the existing ``LLM_*`` variables; typed when incomplete.

        The adapter deliberately has no default model id: the version/model
        references do not justify guessing one, and a guessed id would be a
        silent compatibility claim.
        """
        source = os.environ if environ is None else environ
        base_url = _clean(source.get("LLM_BASE_URL"))
        api_key = _clean(source.get("LLM_API_KEY"))
        model = _clean(source.get("LLM_MODEL"))
        if not base_url:
            raise ProviderNotConfigured("LLM_BASE_URL required for Anthropic Messages")
        if not api_key:
            raise ProviderNotConfigured("LLM_API_KEY required for Anthropic Messages")
        if not model:
            raise ProviderNotConfigured("LLM_MODEL required for Anthropic Messages")
        version = _clean(source.get("ANTHROPIC_VERSION")) or DEFAULT_API_VERSION
        try:
            return cls(
                base_url=base_url,
                api_key=api_key,
                model=model,
                api_version=version,
                read_timeout_s=_env_float(source, "LLM_READ_TIMEOUT_S", DEFAULT_READ_TIMEOUT_S),
            )
        except ValueError as exc:
            raise ProviderNotConfigured(str(exc)) from None

    def messages_url(self) -> str:
        """Fixed Messages endpoint; the base URL cannot choose an arbitrary path."""
        parts = urlsplit(self.base_url)
        path = parts.path.rstrip("/")
        endpoint = f"{path}/messages" if path else "/v1/messages"
        return urlunsplit((parts.scheme, parts.netloc, endpoint, "", ""))

    def headers(self, *, stream: bool = False) -> dict[str, str]:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": self.api_version,
            "content-type": "application/json",
            "accept": "text/event-stream" if stream else "application/json",
        }

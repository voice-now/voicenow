"""Server-defined model profiles, custom destinations and the SSRF guard.

The browser can only name a profile **id**, a bounded model and an optional
write-only key. A profile owns its protocol, base URL, catalog style and trust
flags; none of those are browser inputs. Built-in provider presets live in
:mod:`src.model_config` and are always available; the ``custom_openai`` /
``custom_anthropic`` templates here are owner-configurable destinations, so
their URL is the one browser value that is validated instead of trusted.

``MODEL_ADVANCED_PROFILES`` only gates the operator-supplied ``MODEL_PROFILES``
list (default off), never the built-in presets.

Operator profiles are registered as a JSON list in ``MODEL_PROFILES``::

    [
      {"id": "local_vllm", "label": "Local vLLM",
       "protocol": "openai_compat",
       "base_url": "http://vllm:8000/v1",
       "catalog": "openai_models",
       "requires_key": false,
       "allow_private_network": true}
    ]

Invalid, duplicate, reserved or unsafe profiles make the whole operator list
invalid. Callers refuse the list instead of silently skipping entries.

Custom ids are limited to 23 characters because a saved custom row stores a
destination pin in the existing 40-character ``provider_id`` column as
``<profile-id>@<16-hex-pin>``. Fixed built-ins keep their plain ids.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

ADVANCED_FLAG_ENV = "MODEL_ADVANCED_PROFILES"
OPERATOR_PROFILES_ENV = "MODEL_PROFILES"
#: Only explicit server configuration may allow a private/loopback custom URL.
ALLOW_PRIVATE_CUSTOM_URLS_ENV = "MODEL_ALLOW_PRIVATE_CUSTOM_URLS"

DEFAULT_PROTOCOL = "openai_compat"
ANTHROPIC_PROTOCOL = "anthropic_messages"
OPENAI_CATALOG = "openai_models"
ANTHROPIC_CATALOG = "anthropic_models"
NO_CATALOG = "none"

# A custom saved destination is stored as ``<profile-id>@<16-hex-pin>`` in the
# existing 40-char provider_id column. Fixed built-ins keep their plain ids.
MAX_PROFILE_ID_LENGTH = 23
#: Browser-supplied custom base URL bound; anything longer is refused.
MAX_CUSTOM_BASE_URL_LENGTH = 256
#: Owner-safe refusal for every invalid custom destination.
CUSTOM_BASE_URL_MESSAGE = "Enter a valid public HTTPS base URL."

#: The two owner-configurable destinations rendered by the "Other" form.
CUSTOM_PRESET_IDS = ("custom_openai", "custom_anthropic")

_PROTOCOLS = frozenset({DEFAULT_PROTOCOL, ANTHROPIC_PROTOCOL})
_CATALOGS = frozenset({OPENAI_CATALOG, ANTHROPIC_CATALOG, NO_CATALOG})
_RESERVED_IDS = frozenset(
    {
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
        *CUSTOM_PRESET_IDS,
    }
)
_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,22}$")
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_VERSION_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ENDPOINT_SUFFIXES = ("/models", "/chat/completions", "/messages", "/v1/messages")
_METADATA_HOSTS = frozenset(
    {
        "metadata",
        "metadata.google.internal",
        "instance-data",
        "169.254.169.254",
        "fd00:ec2::254",
    }
)
_PROFILE_KEYS = frozenset(
    {
        "id",
        "label",
        "protocol",
        "base_url",
        "catalog",
        "requires_key",
        "default_model",
        "is_local",
        "allow_private_network",
        "api_version",
    }
)


class ProfileConfigError(ValueError):
    """A server profile configuration is refused. Safe for a log/HTTP boundary."""


class ModelSetupError(RuntimeError):
    """A validation refusal with a bounded, owner-safe code and sentence.

    Defined here so the custom-destination SSRF guard can raise it without a
    circular import; :mod:`src.model_config` re-exports the same class.
    """

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True, slots=True)
class ProviderPreset:
    """A server-defined destination. Never a browser URL."""

    id: str
    label: str
    base_url: str
    requires_key: bool
    is_bundled: bool = False
    default_model: str = ""
    protocol: str = DEFAULT_PROTOCOL
    catalog: str = OPENAI_CATALOG
    is_local: bool = False
    allow_private_network: bool = False
    api_version: str = ""
    is_fixed: bool = False
    is_custom: bool = False

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "requires_key": self.requires_key,
            "is_bundled": self.is_bundled,
            "is_custom": self.is_custom,
            "default_model": self.default_model,
            "protocol": self.protocol,
            "catalog": self.catalog,
        }


def advanced_profiles_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Default-off rollout flag; only an explicit truthy value enables it."""
    source = os.environ if environ is None else environ
    return str(source.get(ADVANCED_FLAG_ENV, "")).strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def allow_private_custom_urls(environ: Mapping[str, str] | None = None) -> bool:
    """True only when the server explicitly opts into private custom URLs."""
    source = os.environ if environ is None else environ
    return str(source.get(ALLOW_PRIVATE_CUSTOM_URLS_ENV, "")).strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def anthropic_preset() -> ProviderPreset:
    """Official Anthropic Messages destination (same values as the built-in)."""
    return ProviderPreset(
        id="anthropic",
        label="Claude (Anthropic)",
        base_url="https://api.anthropic.com",
        requires_key=True,
        default_model="claude-sonnet-4-5",
        protocol=ANTHROPIC_PROTOCOL,
        catalog=ANTHROPIC_CATALOG,
        api_version="2023-06-01",
        is_fixed=True,
    )


def custom_presets() -> dict[str, ProviderPreset]:
    """The owner-configurable "Other" destinations. No server base URL."""
    return {
        "custom_openai": ProviderPreset(
            id="custom_openai",
            label="Other (OpenAI-compatible)",
            base_url="",
            requires_key=True,
            default_model="",
            protocol=DEFAULT_PROTOCOL,
            catalog=OPENAI_CATALOG,
            is_custom=True,
        ),
        "custom_anthropic": ProviderPreset(
            id="custom_anthropic",
            label="Other (Anthropic-compatible)",
            base_url="",
            requires_key=True,
            default_model="",
            protocol=ANTHROPIC_PROTOCOL,
            catalog=ANTHROPIC_CATALOG,
            api_version="2023-06-01",
            is_custom=True,
        ),
    }


def _bool(value: object, field: str, default: bool) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ProfileConfigError(f"{field} must be a boolean")
    return value


def _clean_text(value: object, field: str, *, max_length: int) -> str:
    if not isinstance(value, str):
        raise ProfileConfigError(f"{field} must be a string")
    text = value.strip()
    if not text or len(text) > max_length:
        raise ProfileConfigError(f"{field} is empty or too long")
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        raise ProfileConfigError(f"{field} contains control characters")
    return text


def _validate_profile_id(value: object) -> str:
    text = _clean_text(value, "profile id", max_length=MAX_PROFILE_ID_LENGTH)
    if not _ID_RE.fullmatch(text):
        raise ProfileConfigError(
            f"profile id must be 1-{MAX_PROFILE_ID_LENGTH} lowercase letters, digits, _ or -"
        )
    if text in _RESERVED_IDS:
        raise ProfileConfigError("profile id is reserved")
    return text


def _is_private_host(host: str) -> bool:
    text = host.strip().lower().rstrip(".")
    if text == "localhost" or text.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        # Docker/service DNS names are internal even without a dot.
        return "." not in text or text.endswith(".docker.internal")
    return address.is_private or address.is_loopback


def _is_metadata_host(host: str) -> bool:
    text = host.strip().lower().rstrip(".")
    if (
        text in _METADATA_HOSTS
        or text.startswith("metadata.")
        or text.endswith(".metadata.google.internal")
    ):
        return True
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return False
    return (
        address.is_unspecified
        or address.is_link_local
        or address.is_multicast
    )


def _validate_base_url(
    value: object, *, protocol: str, allow_private_network: bool
) -> str:
    text = _clean_text(value, "base_url", max_length=512)
    if any(char.isspace() for char in text):
        raise ProfileConfigError("base_url contains whitespace")
    if "\\" in text:
        raise ProfileConfigError("base_url contains an unsupported path separator")
    try:
        parts = urlsplit(text)
        host = parts.hostname
    except ValueError:
        raise ProfileConfigError("base_url is invalid") from None
    if parts.scheme not in ("http", "https"):
        raise ProfileConfigError("base_url must use http or https")
    if not host:
        raise ProfileConfigError("base_url must include a host")
    if "%" in host:
        raise ProfileConfigError("base_url host is not supported")
    if parts.username or parts.password:
        raise ProfileConfigError("base_url must not include userinfo")
    if parts.query or parts.fragment:
        raise ProfileConfigError("base_url must not include a query or fragment")
    try:
        port = parts.port
    except ValueError:
        raise ProfileConfigError("base_url has an invalid port") from None
    if port == 0:
        raise ProfileConfigError("base_url has an invalid port")
    if _is_metadata_host(host):
        raise ProfileConfigError("base_url points at a metadata or unsafe address")
    private = _is_private_host(host)
    if private and not allow_private_network:
        raise ProfileConfigError("private/loopback base_url requires allow_private_network")
    if not private and parts.scheme != "https":
        raise ProfileConfigError("public base_url must use https")
    path = parts.path.rstrip("/")
    segments = path.split("/") if path else []
    if any(segment in ("", ".", "..") for segment in segments[1:]):
        raise ProfileConfigError("base_url path is not supported")
    if path.lower().endswith(_ENDPOINT_SUFFIXES):
        raise ProfileConfigError("base_url must be a base path, not an endpoint")
    if protocol == ANTHROPIC_PROTOCOL and path not in ("", "/v1"):
        raise ProfileConfigError("Anthropic base_url path must be empty or /v1")
    normalized = text.rstrip("/")
    return normalized


def _invalid_custom_base_url() -> ModelSetupError:
    return ModelSetupError("invalid_base_url", CUSTOM_BASE_URL_MESSAGE)


def _is_globally_routable(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Every resolved address must be a public unicast destination."""
    return not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def _resolve_public_host(host: str, port: int) -> None:
    """Refuse a hostname that resolves to any non-public address.

    An IP literal is classified in place; a name is resolved once with the
    standard resolver. A resolution failure is a refusal, never a fallback to
    the unvalidated host.
    """
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not _is_globally_routable(literal):
            raise _invalid_custom_base_url()
        return
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError, UnicodeError, ValueError):
        raise _invalid_custom_base_url() from None
    if not infos:
        raise _invalid_custom_base_url()
    for info in infos:
        address_text = str(info[4][0]).split("%", 1)[0]
        try:
            address = ipaddress.ip_address(address_text)
        except ValueError:
            raise _invalid_custom_base_url() from None
        if not _is_globally_routable(address):
            raise _invalid_custom_base_url()


def validate_custom_base_url(
    base_url: str,
    *,
    allow_private: bool = False,
    protocol: str = DEFAULT_PROTOCOL,
) -> str:
    """Validate and normalize an owner-supplied custom endpoint.

    Production uses HTTPS only and every resolved address must be globally
    routable; ``allow_private=True`` exists for isolated local fixtures and is
    reachable in production only through the explicit server environment flag
    ``MODEL_ALLOW_PRIVATE_CUSTOM_URLS=1`` (:func:`allow_private_custom_urls`).
    Metadata/link-local targets, userinfo, query strings, fragments, whitespace
    and paths that end at an endpoint (``/messages``, ``/chat/completions``,
    ``/models``) are always refused. Raises :class:`ModelSetupError` with the
    code ``invalid_base_url`` and never echoes the submitted value.
    """
    if not isinstance(base_url, str):
        raise _invalid_custom_base_url()
    text = base_url.strip()
    if not text or len(text) > MAX_CUSTOM_BASE_URL_LENGTH:
        raise _invalid_custom_base_url()
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        raise _invalid_custom_base_url()
    if any(char.isspace() for char in text) or "\\" in text:
        raise _invalid_custom_base_url()
    if "@" in text or "?" in text or "#" in text:
        raise _invalid_custom_base_url()
    try:
        parts = urlsplit(text)
        host = parts.hostname
    except ValueError:
        raise _invalid_custom_base_url() from None
    scheme = (parts.scheme or "").lower()
    allowed_schemes = ("http", "https") if allow_private else ("https",)
    if scheme not in allowed_schemes:
        raise _invalid_custom_base_url()
    if not host:
        raise _invalid_custom_base_url()
    if "%" in host:
        raise _invalid_custom_base_url()
    if parts.username or parts.password:
        raise _invalid_custom_base_url()
    if parts.query or parts.fragment:
        raise _invalid_custom_base_url()
    try:
        port = parts.port
    except ValueError:
        raise _invalid_custom_base_url() from None
    if port == 0:
        raise _invalid_custom_base_url()
    if _is_metadata_host(host):
        raise _invalid_custom_base_url()
    if not allow_private:
        if _is_private_host(host):
            raise _invalid_custom_base_url()
        _resolve_public_host(host, port or 443)
    path = parts.path.rstrip("/")
    segments = path.split("/") if path else []
    if any(segment in ("", ".", "..") for segment in segments[1:]):
        raise _invalid_custom_base_url()
    if path.lower().endswith(_ENDPOINT_SUFFIXES):
        raise _invalid_custom_base_url()
    if protocol == ANTHROPIC_PROTOCOL and path not in ("", "/v1"):
        raise _invalid_custom_base_url()
    host_text = host.lower()
    if ":" in host_text:
        host_text = f"[{host_text}]"
    default_port = 443 if scheme == "https" else 80
    if port is not None and port != default_port:
        host_text = f"{host_text}:{port}"
    return f"{scheme}://{host_text}{path}"


def parse_operator_profiles(raw: str | None) -> dict[str, ProviderPreset]:
    """Parse ``MODEL_PROFILES``; any bad entry refuses the whole list."""
    if raw is None or not str(raw).strip():
        return {}
    try:
        payload = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        raise ProfileConfigError("MODEL_PROFILES is not valid JSON") from None
    if not isinstance(payload, list):
        raise ProfileConfigError("MODEL_PROFILES must be a JSON list")

    profiles: dict[str, ProviderPreset] = {}
    for item in payload:
        if not isinstance(item, Mapping):
            raise ProfileConfigError("each MODEL_PROFILES entry must be an object")
        unknown = set(item) - _PROFILE_KEYS
        if unknown:
            raise ProfileConfigError("MODEL_PROFILES entry has an unknown field")
        profile_id = _validate_profile_id(item.get("id"))
        if profile_id in profiles:
            raise ProfileConfigError("duplicate MODEL_PROFILES id")
        label = _clean_text(item.get("label"), "label", max_length=80)
        protocol = item.get("protocol")
        if not isinstance(protocol, str):
            raise ProfileConfigError("protocol must be a string")
        if protocol not in _PROTOCOLS:
            raise ProfileConfigError("protocol is not supported")
        allow_private = _bool(item.get("allow_private_network"), "allow_private_network", False)
        base_url = _validate_base_url(
            item.get("base_url"),
            protocol=str(protocol),
            allow_private_network=allow_private,
        )
        default_catalog = (
            ANTHROPIC_CATALOG if protocol == ANTHROPIC_PROTOCOL else OPENAI_CATALOG
        )
        catalog = item.get("catalog") or default_catalog
        if not isinstance(catalog, str):
            raise ProfileConfigError("catalog must be a string")
        if catalog not in _CATALOGS:
            raise ProfileConfigError("catalog is not supported")
        if protocol == ANTHROPIC_PROTOCOL and catalog == OPENAI_CATALOG:
            raise ProfileConfigError("Anthropic profile cannot use the OpenAI catalog")
        if protocol == DEFAULT_PROTOCOL and catalog == ANTHROPIC_CATALOG:
            raise ProfileConfigError("OpenAI profile cannot use the Anthropic catalog")
        default_model = item.get("default_model") or ""
        if not isinstance(default_model, str):
            raise ProfileConfigError("default_model must be a string")
        default_model = default_model.strip()
        if default_model and not _MODEL_RE.fullmatch(default_model):
            raise ProfileConfigError("default_model is not a valid model id")
        api_version = item.get("api_version") or ""
        if not isinstance(api_version, str):
            raise ProfileConfigError("api_version must be a string")
        api_version = api_version.strip()
        if api_version and not _VERSION_RE.fullmatch(api_version):
            raise ProfileConfigError("api_version must be YYYY-MM-DD")
        if protocol == DEFAULT_PROTOCOL and api_version:
            raise ProfileConfigError("api_version is only valid for Anthropic profiles")
        profiles[profile_id] = ProviderPreset(
            id=profile_id,
            label=label,
            base_url=base_url,
            requires_key=_bool(item.get("requires_key"), "requires_key", True),
            default_model=default_model,
            protocol=str(protocol),
            catalog=str(catalog),
            is_local=_bool(item.get("is_local"), "is_local", False),
            allow_private_network=allow_private,
            api_version=api_version,
        )
    return profiles


def advanced_profiles(environ: Mapping[str, str] | None = None) -> dict[str, ProviderPreset]:
    """Valid operator-supplied profiles, only when the rollout flag is on.

    Built-in presets (including the official Anthropic destination) are not
    gated; this function returns only the operator's ``MODEL_PROFILES`` list.
    """
    if not advanced_profiles_enabled(environ):
        return {}
    source = os.environ if environ is None else environ
    return parse_operator_profiles(source.get(OPERATOR_PROFILES_ENV))


def profile_config_error(environ: Mapping[str, str] | None = None) -> str | None:
    """Fixed, non-secret description of an invalid operator profile list."""
    if not advanced_profiles_enabled(environ):
        return None
    try:
        advanced_profiles(environ)
    except ProfileConfigError as exc:
        return str(exc)
    return None


__all__ = [
    "ADVANCED_FLAG_ENV",
    "ALLOW_PRIVATE_CUSTOM_URLS_ENV",
    "ANTHROPIC_CATALOG",
    "ANTHROPIC_PROTOCOL",
    "CUSTOM_BASE_URL_MESSAGE",
    "CUSTOM_PRESET_IDS",
    "DEFAULT_PROTOCOL",
    "MAX_CUSTOM_BASE_URL_LENGTH",
    "MAX_PROFILE_ID_LENGTH",
    "ModelSetupError",
    "OPENAI_CATALOG",
    "OPERATOR_PROFILES_ENV",
    "ProfileConfigError",
    "ProviderPreset",
    "advanced_profiles",
    "advanced_profiles_enabled",
    "allow_private_custom_urls",
    "anthropic_preset",
    "custom_presets",
    "parse_operator_profiles",
    "profile_config_error",
    "validate_custom_base_url",
]

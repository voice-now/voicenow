"""Stable destination pins for owner-saved custom model profiles.

No schema change: a custom saved profile is stored in the existing
``provider_id`` text column as ``<profile-id>@<16-hex-pin>``. The pin is a
truncated SHA-256 over normalized protocol + canonical origin/path + catalog +
API version + key requirement. Reusing a profile id for another destination
therefore cannot silently reuse the old credential or redirect traffic.

Fixed built-ins (``bundled_ollama``, ``openai``, official ``anthropic``) keep
their plain ids for compatibility: the operator cannot remap those ids.
Previously saved custom rows without a pin are deliberately not accepted
retroactively; the owner must Save again under the new binding.
"""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlsplit

from src.model_profiles import MAX_PROFILE_ID_LENGTH, ProviderPreset

BINDING_SEPARATOR = "@"
BINDING_HASH_LENGTH = 16
BINDING_MAX_LENGTH = 40
_BINDING_RE = re.compile(
    rf"^([a-z][a-z0-9_-]{{0,{MAX_PROFILE_ID_LENGTH - 1}}})@([0-9a-f]{{{BINDING_HASH_LENGTH}}})$"
)

SAVED_BINDING_VALID = "valid"
SAVED_BINDING_UNPINNED = "unpinned"
SAVED_BINDING_CHANGED = "changed"


def _canonical_base_url(base_url: str) -> str:
    """Normalize a validated profile base URL without changing path semantics."""
    parts = urlsplit(base_url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    if ":" in host:
        host = f"[{host}]"
    if port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        host = f"{host}:{port}"
    path = parts.path.rstrip("/")
    return f"{scheme}://{host}{path}"


def destination_identity(preset: ProviderPreset) -> str:
    """Stable, non-secret identity of everything that can redirect a credential."""
    return "|".join(
        (
            preset.protocol,
            _canonical_base_url(preset.base_url),
            preset.catalog,
            preset.api_version,
            "keyed" if preset.requires_key else "keyless",
        )
    )


def destination_fingerprint(preset: ProviderPreset) -> str:
    digest = hashlib.sha256(destination_identity(preset).encode("utf-8")).hexdigest()
    return digest[:BINDING_HASH_LENGTH]


def stored_provider_id(preset: ProviderPreset) -> str:
    """The value saved in ``tenant_model_config.provider_id``."""
    if preset.is_fixed:
        return preset.id
    value = f"{preset.id}{BINDING_SEPARATOR}{destination_fingerprint(preset)}"
    if len(value) > BINDING_MAX_LENGTH:
        # Parser bounds the id; keep this a hard invariant at the storage edge.
        raise ValueError("destination binding exceeds provider_id length")
    return value


def parse_stored_provider_id(value: str) -> tuple[str, str | None]:
    """Return ``(profile_id, pin)``; malformed composites keep their full text."""
    text = (value or "").strip()
    match = _BINDING_RE.fullmatch(text)
    if match is None:
        return text, None
    return match.group(1), match.group(2)


def saved_binding_state(provider_id: str, preset: ProviderPreset) -> str:
    """Classify a saved provider id against the current server profile.

    Fixed built-ins accept their plain legacy id. A custom id must carry the
    current pin; a plain custom id is ``unpinned`` and a stale pin is
    ``changed``. Neither is approved just because the profile id still exists.
    """
    profile_id, pin = parse_stored_provider_id(provider_id)
    if profile_id != preset.id:
        return SAVED_BINDING_CHANGED
    if preset.is_fixed:
        return SAVED_BINDING_VALID
    if pin is None:
        return SAVED_BINDING_UNPINNED
    if pin != destination_fingerprint(preset):
        return SAVED_BINDING_CHANGED
    return SAVED_BINDING_VALID


__all__ = [
    "BINDING_HASH_LENGTH",
    "BINDING_MAX_LENGTH",
    "BINDING_SEPARATOR",
    "SAVED_BINDING_CHANGED",
    "SAVED_BINDING_UNPINNED",
    "SAVED_BINDING_VALID",
    "destination_fingerprint",
    "destination_identity",
    "parse_stored_provider_id",
    "saved_binding_state",
    "stored_provider_id",
]

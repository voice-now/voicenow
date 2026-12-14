"""Hub-forwarded Meta webhooks next to the direct BYO Meta app.

A deployment has two ways to receive Meta WhatsApp events, and both are
authenticated with HMAC-SHA256 over the exact raw request body:

* **Direct** — ``X-Hub-Signature-256: sha256=<hex>`` keyed by the Meta App
  secret (``META_APP_SECRET`` or the secret saved by the setup wizard). This is
  the original mode and stays byte-for-byte enforced.
* **Hub-forwarded** — ``X-VoiceNow-Hub-Signature: t=<unix_ts>,v1=<hex>`` keyed
  by ``META_HUB_SHARED_SECRET`` and signed over ``<t>.<raw_body>``. A request
  whose timestamp is more than ``REPLAY_WINDOW_SECONDS`` away from the server
  clock is rejected, so a captured delivery cannot be replayed later.

Hub mode only exists when **both** ``META_HUB_URL`` and
``META_HUB_SHARED_SECRET`` are configured. With either missing, every
hub-authenticated request is refused (fail closed); the direct mode is never
affected by those variables. Secrets are never logged or returned.

Two more values travel between a workspace and the Hub, and both keep the raw
shared secret off the wire:

* **Handoff** — ``vnh1.<payload>.<signature>``, a compact base64url token whose
  JSON claims (``workspace_id``, ``workspace_origin``, ``mode``, ``nonce``,
  ``iat``, ``exp``) are signed with HMAC-SHA256 over ``vnh1.<payload>``. It is
  placed in ``GET /connect?handoff=...`` and is valid for a few minutes.
* **Credential envelope** — a Fernet token keyed by a digest of the shared
  secret (``sha256(b"voicenow-hub-bind:v1:" + secret)``), so the Hub can hand a
  provider access token to this server without ever storing it in clear text.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

from cryptography.fernet import Fernet, InvalidToken

DIRECT_SIGNATURE_HEADER = "X-Hub-Signature-256"
HUB_SIGNATURE_HEADER = "X-VoiceNow-Hub-Signature"

# A captured hub delivery is only accepted while its timestamp is this close to
# the server clock. Meta retries use the forwarder's own clock, not ours.
REPLAY_WINDOW_SECONDS = 300

# The handoff link is a browser bounce to the external Hub; keep it single-use
# by wall clock rather than by a stored row. The Hub refuses anything longer
# than ``HANDOFF_MAX_TTL_SECONDS`` (its default tolerance is 900 s).
HANDOFF_TTL_SECONDS = 600
HANDOFF_MAX_TTL_SECONDS = 900

HANDOFF_PREFIX = "vnh1"
HANDOFF_MODES = ("standard", "coexistence")

# A workspace id is either the tenant UUID (lowercase) or an operator-chosen
# slug; both are lowercase ASCII with single dashes.
WORKSPACE_ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\Z")

_HUB_SECRET_MIN_CHARS = 16
_HUB_SECRET_MAX_CHARS = 512
_SHA256_HEX = re.compile(r"[0-9a-fA-F]{64}")
_NONCE_PATTERN = re.compile(r"[A-Za-z0-9_-]{16,128}\Z")

# Fernet key derivation shared with the Hub's credential envelope. The version
# suffix lets a future rotation pick another derivation without reusing a key.
HUB_CREDENTIALS_KEY = "v1"
_HUB_CREDENTIALS_CONTEXT = b"voicenow-hub-bind:v1:"

_TOKEN_PART_LIMIT = 2048
_TOKEN_LIMIT = 6144


class HandoffTokenError(ValueError):
    """A ``vnh1`` handoff token failed verification.

    ``code`` is one of ``invalid_format``, ``invalid_signature``, ``expired``,
    ``ttl_too_long``, ``not_yet_valid`` or ``invalid_claims`` and is safe to log
    or map to an HTTP status; it never contains any part of the token.
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class HubCredentialsError(ValueError):
    """The Hub's encrypted credential envelope could not be opened."""


def hub_base_url() -> str:
    """Validated ``META_HUB_URL`` without a trailing slash, or ``""``.

    Only an absolute http(s) origin plus an optional path is accepted: the
    value is handed to a browser as a redirect target, so credentials, a query
    string and a fragment would all be unsafe.
    """
    raw = os.environ.get("META_HUB_URL", "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return ""
    if parts.username or parts.password or parts.query or parts.fragment:
        return ""
    return raw.rstrip("/")


def hub_connect_url() -> str:
    """``META_HUB_URL`` + ``/connect`` (the Hub's 1-Click connect screen)."""
    base = hub_base_url()
    if not base:
        return ""
    return base if base.endswith("/connect") else f"{base}/connect"


def hub_secret() -> str:
    """The shared hub secret, or ``""`` when absent/too weak to be a secret."""
    raw = os.environ.get("META_HUB_SHARED_SECRET", "").strip()
    if len(raw) < _HUB_SECRET_MIN_CHARS or len(raw) > _HUB_SECRET_MAX_CHARS:
        return ""
    if any(char.isspace() for char in raw):
        return ""
    return raw


def hub_configured() -> bool:
    """True when hub-forwarded mode is enabled by configuration."""
    return bool(hub_base_url() and hub_secret())


# ---------------------------------------------------------------------------
# Direct (existing) Meta signature
# ---------------------------------------------------------------------------


def direct_signature(secret: str, body: bytes) -> str:
    """``sha256=<hex>`` exactly as Meta sends it in ``X-Hub-Signature-256``."""
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def verify_direct_signature(body: bytes, header: str | None, secret: str) -> bool:
    """Constant-time check of a Meta ``X-Hub-Signature-256`` header."""
    if not secret:
        return False
    value = str(header or "")
    if len(value) != 71 or not value.startswith("sha256="):
        return False
    expected = direct_signature(secret, body)
    return hmac.compare_digest(value.encode("utf-8"), expected.encode("utf-8"))


# ---------------------------------------------------------------------------
# Hub-forwarded signature (timestamp + HMAC over "<t>.<raw_body>")
# ---------------------------------------------------------------------------


def hub_signature(secret: str, body: bytes, *, timestamp: int | None = None) -> str:
    """Build the ``t=<unix_ts>,v1=<hex>`` header the Hub must send.

    Exposed so the forwarder (and the tests) can sign without re-implementing
    the canonical string. The signature always covers the body bytes as sent.
    """
    stamp = int(time.time() if timestamp is None else timestamp)
    digest = hmac.new(secret.encode("utf-8"), f"{stamp}.".encode("ascii") + body, hashlib.sha256)
    return f"t={stamp},v1={digest.hexdigest()}"


def parse_hub_signature(header: str | None) -> tuple[int, str] | None:
    """Parse ``t=<unix>,v1=<hex>``; ``None`` for anything malformed.

    Exactly two fields are accepted. Extra fields are rejected rather than
    ignored so a future key rotation cannot silently change the meaning.
    """
    text = str(header or "").strip()
    if not text or len(text) > 256:
        return None
    fields: dict[str, str] = {}
    for part in text.split(","):
        key, separator, value = part.strip().partition("=")
        if not separator or key in fields:
            return None
        fields[key] = value.strip()
    if set(fields) != {"t", "v1"}:
        return None
    stamp, digest = fields["t"], fields["v1"]
    if not stamp.isdigit() or len(stamp) > 12:
        return None
    if not _SHA256_HEX.fullmatch(digest):
        return None
    return int(stamp), digest.lower()


def verify_hub_signature(
    body: bytes,
    header: str | None,
    secret: str,
    *,
    now: int | None = None,
    window: int = REPLAY_WINDOW_SECONDS,
) -> bool:
    """Verify a hub-forwarded delivery, including its replay window."""
    if not secret:
        return False
    parsed = parse_hub_signature(header)
    if parsed is None:
        return False
    stamp, digest = parsed
    current = int(time.time() if now is None else now)
    if stamp <= 0 or abs(current - stamp) > int(window):
        return False
    expected = hmac.new(
        secret.encode("utf-8"), f"{stamp}.".encode("ascii") + body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected.encode("utf-8"), digest.encode("utf-8"))


# ---------------------------------------------------------------------------
# Workspace identity used by the handoff link
# ---------------------------------------------------------------------------


def workspace_origin(value: str | None) -> str:
    """Canonical ``scheme://host[:port]`` for a workspace URL, or ``""``.

    Accepts a full URL (a path, query or fragment is dropped) so an operator can
    put a settings deep-link in ``META_HUB_WORKSPACE_ORIGIN`` by mistake and
    still get a usable origin. User-info is refused: an origin is handed to the
    Hub as the workspace identity, never as a credential container.
    """
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return ""
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.netloc:
        return ""
    if parts.username or parts.password:
        return ""
    host = (parts.hostname or "").strip()
    if not host:
        return ""
    try:
        port = parts.port
    except ValueError:
        return ""
    if port is not None and port != (443 if scheme == "https" else 80):
        return f"{scheme}://{host.lower()}:{port}"
    return f"{scheme}://{host.lower()}"


def normalize_workspace_id(value: Any) -> str:
    """Lowercase workspace id/slug, validated against the Hub's pattern.

    Raises ``ValueError`` for anything the Hub would refuse, so a tenant UUID
    and an operator slug share one code path.
    """
    text = str(value or "").strip().lower()
    if not WORKSPACE_ID_PATTERN.fullmatch(text):
        raise ValueError("workspace_id is invalid")
    return text


def _origin_is_valid(value: Any) -> bool:
    """True for an exact browser origin (no path, query, fragment, user-info)."""
    if not isinstance(value, str) or not value or len(value) > 512:
        return False
    try:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return False
        if parts.username or parts.password or parts.query or parts.fragment:
            return False
        if parts.path not in ("", "/"):
            return False
        parts.port
    except ValueError:
        return False
    return True


# ---------------------------------------------------------------------------
# Short-lived ``vnh1`` handoff token to the external Hub's connect screen
# ---------------------------------------------------------------------------


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(value: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise HandoffTokenError("invalid_format")
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (ValueError, TypeError) as exc:
        raise HandoffTokenError("invalid_format") from exc


def _handoff_claims(
    *,
    workspace_id: str,
    origin: str,
    mode: str,
    nonce: str | None,
    expires_at: int | None,
    ttl: int,
    now: int | None,
) -> dict[str, Any]:
    workspace = normalize_workspace_id(workspace_id)
    canonical_origin = workspace_origin(origin)
    if not _origin_is_valid(canonical_origin) or canonical_origin != origin:
        raise ValueError("workspace_origin is not a canonical origin")
    if mode not in HANDOFF_MODES:
        raise ValueError("mode is invalid")
    issued_at = int(time.time() if now is None else now)
    token_nonce = nonce if nonce is not None else secrets.token_urlsafe(18)
    if not isinstance(token_nonce, str) or not _NONCE_PATTERN.fullmatch(token_nonce):
        raise ValueError("nonce is invalid")
    expires = int(expires_at) if expires_at is not None else issued_at + int(ttl)
    lifetime = expires - issued_at
    if lifetime < 60 or lifetime > HANDOFF_MAX_TTL_SECONDS:
        raise ValueError("handoff lifetime is out of range")
    return {
        "workspace_id": workspace,
        "workspace_origin": canonical_origin,
        "mode": mode,
        "nonce": token_nonce,
        "iat": issued_at,
        "exp": expires,
    }


def handoff_token(
    secret: str,
    *,
    workspace_id: str,
    workspace_origin: str,
    mode: str = "standard",
    expires_at: int | None = None,
    ttl: int = HANDOFF_TTL_SECONDS,
    nonce: str | None = None,
    now: int | None = None,
) -> str:
    """Mint a ``vnh1.<payload>.<signature>`` token the Hub verifies.

    The payload is canonical JSON (sorted keys, no spaces) in unpadded
    base64url; the signature is HMAC-SHA256 over ``vnh1.<payload>``, also
    unpadded base64url. ``expires_at`` wins over ``ttl`` when both are given;
    the lifetime is capped at ``HANDOFF_MAX_TTL_SECONDS`` because the Hub
    refuses anything longer.
    """
    key = str(secret or "")
    if not key:
        raise ValueError("handoff secret is required")
    claims = _handoff_claims(
        workspace_id=workspace_id,
        origin=workspace_origin,
        mode=mode,
        nonce=nonce,
        expires_at=expires_at,
        ttl=ttl,
        now=now,
    )
    payload = _b64url_encode(json.dumps(claims, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    signature = _b64url_encode(
        hmac.new(
            key.encode("utf-8"),
            f"{HANDOFF_PREFIX}.{payload}".encode("ascii"),
            hashlib.sha256,
        ).digest()
    )
    return f"{HANDOFF_PREFIX}.{payload}.{signature}"


def _split_handoff_token(token: Any) -> tuple[str, str, str]:
    if not isinstance(token, str) or not token or len(token) > _TOKEN_LIMIT:
        raise HandoffTokenError("invalid_format")
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != HANDOFF_PREFIX:
        raise HandoffTokenError("invalid_format")
    payload, signature = parts[1], parts[2]
    if not payload or not signature:
        raise HandoffTokenError("invalid_format")
    if len(payload) > _TOKEN_PART_LIMIT or len(signature) > _TOKEN_PART_LIMIT:
        raise HandoffTokenError("invalid_format")
    return parts[0], payload, signature


def _handoff_claims_from_payload(payload: str) -> dict[str, Any]:
    try:
        claims = json.loads(_b64url_decode(payload))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HandoffTokenError("invalid_format") from exc
    if not isinstance(claims, dict):
        raise HandoffTokenError("invalid_format")
    exp = claims.get("exp")
    if not isinstance(exp, int) or isinstance(exp, bool):
        raise HandoffTokenError("invalid_format")
    return claims


def verify_handoff_token(
    token: str,
    secret: str,
    *,
    now: int | None = None,
    max_ttl: int = HANDOFF_MAX_TTL_SECONDS,
    skew: int = 60,
) -> dict[str, Any]:
    """Verify a ``vnh1`` token exactly like the external Hub does.

    Checks the prefix and part limits, the HMAC in constant time, the expiry,
    the maximum lifetime and that ``iat`` is not in the future. Returns the
    validated claims and raises :class:`HandoffTokenError` otherwise.
    """
    key = str(secret or "")
    if not key:
        raise HandoffTokenError("invalid_signature")
    prefix, payload, encoded_signature = _split_handoff_token(token)
    claims = _handoff_claims_from_payload(payload)
    expected = hmac.new(
        key.encode("utf-8"), f"{prefix}.{payload}".encode("ascii"), hashlib.sha256
    ).digest()
    if not hmac.compare_digest(_b64url_decode(encoded_signature), expected):
        raise HandoffTokenError("invalid_signature")
    current = int(time.time() if now is None else now)
    exp = int(claims["exp"])
    if exp <= current:
        raise HandoffTokenError("expired")
    if max_ttl and exp - current > int(max_ttl):
        raise HandoffTokenError("ttl_too_long")
    issued_at = claims.get("iat")
    if not isinstance(issued_at, int) or isinstance(issued_at, bool):
        raise HandoffTokenError("invalid_claims")
    if issued_at > current + int(skew):
        raise HandoffTokenError("not_yet_valid")
    try:
        workspace = normalize_workspace_id(claims.get("workspace_id"))
    except ValueError:
        raise HandoffTokenError("invalid_claims") from None
    mode = claims.get("mode")
    if not isinstance(mode, str) or mode not in HANDOFF_MODES:
        raise HandoffTokenError("invalid_claims")
    origin = claims.get("workspace_origin")
    if not _origin_is_valid(origin):
        raise HandoffTokenError("invalid_claims")
    nonce = claims.get("nonce")
    if not isinstance(nonce, str) or not _NONCE_PATTERN.fullmatch(nonce):
        raise HandoffTokenError("invalid_claims")
    return {
        "workspace_id": workspace,
        "workspace_origin": origin,
        "mode": mode,
        "nonce": nonce,
        "iat": issued_at,
        "exp": exp,
    }


def handoff_url(
    *,
    workspace_id: str,
    workspace_origin: str,
    mode: str = "standard",
    expires_at: int | None = None,
    ttl: int = HANDOFF_TTL_SECONDS,
    nonce: str | None = None,
    secret: str | None = None,
    now: int | None = None,
) -> str:
    """``META_HUB_URL/connect?handoff=vnh1...``, or ``""`` when hub mode is off.

    Nothing secret is placed in the URL: the token carries the workspace, its
    origin, the mode, a nonce and the expiry window, plus the HMAC. Invalid
    claims raise ``ValueError`` so a misconfigured origin fails loudly instead
    of producing a link the Hub will reject with no diagnostic.
    """
    connect = hub_connect_url()
    key = hub_secret() if secret is None else str(secret or "")
    if not connect or not key:
        return ""
    token = handoff_token(
        key,
        workspace_id=workspace_id,
        workspace_origin=workspace_origin,
        mode=mode,
        expires_at=expires_at,
        ttl=ttl,
        nonce=nonce,
        now=now,
    )
    return f"{connect}?{urlencode({'handoff': token})}"


# ---------------------------------------------------------------------------
# Encrypted credentials delivered by the Hub (hub-bind)
# ---------------------------------------------------------------------------


def hub_credentials_cipher(secret: str | None = None) -> Fernet:
    """Fernet cipher derived from the shared hub secret.

    The Hub derives the same key with
    ``sha256(b"voicenow-hub-bind:v1:" + secret)`` and unpadded base64url
    encoding, so no second secret has to be distributed.
    """
    key = hub_secret() if secret is None else str(secret or "")
    if not key:
        raise HubCredentialsError("hub secret is not configured")
    digest = hashlib.sha256(_HUB_CREDENTIALS_CONTEXT + key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def decrypt_hub_credentials(ciphertext: str, secret: str | None = None) -> dict[str, Any]:
    """Decrypt the Hub's ``credentials`` envelope into its JSON document.

    The document carries ``access_token``, ``token_expires_at``, ``channel``
    and ``asset_id``. Any failure (wrong secret, corrupted token, non-object
    payload) raises :class:`HubCredentialsError`; the ciphertext and the
    plaintext never appear in the exception.
    """
    if not isinstance(ciphertext, str) or not ciphertext:
        raise HubCredentialsError("hub credentials are missing")
    cipher = hub_credentials_cipher(secret)
    try:
        raw = cipher.decrypt(ciphertext.encode("ascii"))
    except (InvalidToken, ValueError, TypeError):
        raise HubCredentialsError("hub credentials are invalid") from None
    try:
        document = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HubCredentialsError("hub credentials are invalid") from None
    if not isinstance(document, dict):
        raise HubCredentialsError("hub credentials are invalid")
    return document


__all__ = [
    "DIRECT_SIGNATURE_HEADER",
    "HANDOFF_MAX_TTL_SECONDS",
    "HANDOFF_MODES",
    "HANDOFF_PREFIX",
    "HANDOFF_TTL_SECONDS",
    "HUB_CREDENTIALS_KEY",
    "HUB_SIGNATURE_HEADER",
    "HandoffTokenError",
    "HubCredentialsError",
    "REPLAY_WINDOW_SECONDS",
    "WORKSPACE_ID_PATTERN",
    "decrypt_hub_credentials",
    "direct_signature",
    "handoff_token",
    "handoff_url",
    "hub_base_url",
    "hub_configured",
    "hub_connect_url",
    "hub_credentials_cipher",
    "hub_secret",
    "hub_signature",
    "normalize_workspace_id",
    "parse_hub_signature",
    "verify_direct_signature",
    "verify_handoff_token",
    "verify_hub_signature",
    "workspace_origin",
]

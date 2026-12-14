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
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
from urllib.parse import urlencode, urlsplit

DIRECT_SIGNATURE_HEADER = "X-Hub-Signature-256"
HUB_SIGNATURE_HEADER = "X-VoiceNow-Hub-Signature"

# A captured hub delivery is only accepted while its timestamp is this close to
# the server clock. Meta retries use the forwarder's own clock, not ours.
REPLAY_WINDOW_SECONDS = 300

# The handoff link is a browser bounce to the external Hub; keep it single-use
# by wall clock rather than by a stored row.
HANDOFF_TTL_SECONDS = 600

_HUB_SECRET_MIN_CHARS = 16
_HUB_SECRET_MAX_CHARS = 512
_SHA256_HEX = re.compile(r"[0-9a-fA-F]{64}")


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
# Short-lived handoff link to the external Hub's connect screen
# ---------------------------------------------------------------------------


def handoff_signature(
    secret: str,
    *,
    tenant_id: str,
    owner_id: str,
    expires_at: int,
    return_to: str = "",
) -> str:
    """HMAC over the canonical handoff string (see :func:`handoff_url`)."""
    message = "\n".join(
        ["v1", str(tenant_id), str(owner_id), str(int(expires_at)), str(return_to or "")]
    )
    return hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()


def handoff_url(
    *,
    tenant_id: str,
    owner_id: str,
    expires_at: int,
    return_to: str = "",
    secret: str | None = None,
) -> str:
    """Signed ``META_HUB_URL/connect`` URL, or ``""`` when hub mode is off.

    The Hub verifies ``sig`` over::

        v1\\n<tenant_id>\\n<owner_id>\\n<expires_at>\\n<return_to>

    and refuses the link after ``expires_at``. Nothing secret is placed in the
    URL: only the tenant, the expiry, the optional return origin and the MAC.
    """
    base = hub_connect_url()
    key = hub_secret() if secret is None else str(secret)
    if not base or not key:
        return ""
    params = {
        "tenant_id": str(tenant_id),
        "expires_at": str(int(expires_at)),
        "sig": handoff_signature(
            key,
            tenant_id=tenant_id,
            owner_id=owner_id,
            expires_at=expires_at,
            return_to=return_to,
        ),
    }
    if return_to:
        params["return_to"] = str(return_to)
    return f"{base}?{urlencode(sorted(params.items()))}"


__all__ = [
    "DIRECT_SIGNATURE_HEADER",
    "HANDOFF_TTL_SECONDS",
    "HUB_SIGNATURE_HEADER",
    "REPLAY_WINDOW_SECONDS",
    "direct_signature",
    "handoff_signature",
    "handoff_url",
    "hub_base_url",
    "hub_configured",
    "hub_connect_url",
    "hub_secret",
    "hub_signature",
    "parse_hub_signature",
    "verify_direct_signature",
    "verify_hub_signature",
]

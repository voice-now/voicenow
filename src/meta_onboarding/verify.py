"""Validate what the person pasted, and prove the install is reachable (D4, D5).

Two jobs, kept apart so each is testable without the other:

* **Shape first.** An App ID is all digits, the App secret is 32 hex characters
  and a Meta access token starts with ``EA`` followed by an uppercase letter
  (such as ``EAA`` or ``EAG``) and is longer than 100 characters. A wrong shape
  is refused before anything is stored or sent to Meta, with a sentence that
  says which field it is and what shape it expects.
* **Reachability.** A webhook only makes sense when Meta can reach this
  install. The probe calls our own handshake with a random challenge and
  compares the answer, which proves the public URL works and the verify token
  matches, without registering anything.

``debug_token`` is the documented way to learn whether a token expires. It is
the one Meta call that needs the token as a query parameter, so the URL is
never logged and the value never appears in a response or an error.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import httpx

from src.meta_graph_setup import (
    GraphError,
    GraphProblem,
    MetaGraphClient,
    graph_base_url,
    graph_version,
    is_valid_access_token,
    problem_for_payload,
    redact_secrets,
)


def _silence_http_client_logs() -> None:
    """Keep debug_token/handshake query strings out of INFO-level HTTP logs."""

    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


_silence_http_client_logs()

APP_SECRET_PATTERN = re.compile(r"[0-9a-fA-F]{32}")
APP_ID_PATTERN = re.compile(r"[0-9]{1,32}")
EXPIRY_WARNING_SECONDS = 7 * 24 * 3600
HANDSHAKE_TIMEOUT = httpx.Timeout(5.0, connect=3.0)

MESSAGES = {
    "app_id": (
        "The App ID must be all digits. Copy it from Meta app dashboard, "
        "App settings, Basic, then paste it again."
    ),
    "app_secret": (
        "The App secret must be 32 hexadecimal characters. On the same page press Show, "
        "copy the secret, then paste it again."
    ),
    "token": (
        "This is not a WhatsApp access token. A token starts with EA (such as EAA or EAG), "
        "is over 100 characters (about 200), and uses only letters, digits, _ or -. "
        "A 32-character value is an app secret or a verify token."
    ),
}


class InvalidCredential(ValueError):
    """One pasted value has the wrong shape. Carries the field and the sentence."""

    def __init__(self, field_name: str, message: str | None = None) -> None:
        super().__init__(field_name)
        self.field = field_name
        self.message = message or MESSAGES.get(field_name, "This value has the wrong shape.")

    def public(self) -> dict[str, str]:
        return {"field": self.field, "message": self.message}


@dataclass(frozen=True)
class Credentials:
    app_id: str
    app_secret: str
    token: str


def validate_credentials(app_id: Any, app_secret: Any, token: Any) -> Credentials:
    """Check shape in field order and return the trimmed values.

    Raises :class:`InvalidCredential` for the first field that fails, so the
    form can focus it and show the matching sentence.
    """
    app = str(app_id or "").strip()
    secret = str(app_secret or "").strip()
    access = str(token or "").strip()

    if not APP_ID_PATTERN.fullmatch(app):
        raise InvalidCredential("app_id")
    if not APP_SECRET_PATTERN.fullmatch(secret):
        raise InvalidCredential("app_secret")
    if not is_valid_access_token(access):
        raise InvalidCredential("token")
    return Credentials(app_id=app, app_secret=secret, token=access)


@dataclass(frozen=True)
class TokenInfo:
    is_valid: bool
    expires_at: datetime | None = None
    scopes: tuple[str, ...] = ()
    token_type: str = ""

    @property
    def never_expires(self) -> bool:
        """System User tokens return ``expires_at=0``, which is not an expiry."""
        return self.expires_at is None

    def expiry(self) -> dict[str, Any]:
        return expiry_status(self.expires_at)

    def public(self) -> dict[str, Any]:
        return {
            "valid": self.is_valid,
            "expires_at": _iso(self.expires_at),
            "scopes": list(self.scopes),
            "type": self.token_type,
            **self.expiry(),
        }


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def expiry_status(expires_at: datetime | None, *, now: datetime | None = None) -> dict[str, Any]:
    """Classify a token expiry for the yellow D4 warning.

    ``expires_at is None`` means the token does not expire (Meta returns 0 for
    a System User token), which is the healthy permanent case.
    """
    if expires_at is None:
        return {"state": "ok", "never_expires": True, "hours_remaining": None}
    moment = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    seconds = (moment - current).total_seconds()
    if seconds <= 0:
        return {"state": "expired", "never_expires": False, "hours_remaining": 0}
    hours = int(seconds // 3600)
    if seconds < EXPIRY_WARNING_SECONDS:
        return {"state": "expiring", "never_expires": False, "hours_remaining": hours}
    return {"state": "ok", "never_expires": False, "hours_remaining": hours}


def _debug_payload(
    app_id: str,
    app_secret: str,
    token: str,
    *,
    transport: httpx.BaseTransport | None,
    base_url: str | None,
    version: str | None,
    timeout: httpx.Timeout | None,
) -> dict[str, Any]:
    base = (base_url or graph_base_url()).rstrip("/")
    url = f"{base}/{version or graph_version()}/debug_token"
    headers = {
        "Authorization": f"Bearer {app_id}|{app_secret}",
        "Accept": "application/json",
    }
    # The token is a query parameter because that is Meta's documented shape for
    # debug_token. This URL is never logged, stored or returned.
    _silence_http_client_logs()
    with httpx.Client(timeout=timeout or HANDSHAKE_TIMEOUT, transport=transport) as client:
        response = client.get(url, params={"input_token": token}, headers=headers)
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if response.status_code >= 400:
        raise GraphError(
            problem_for_payload(
                payload, http_status=response.status_code, redact=redact_secrets
            )
        )
    return payload if isinstance(payload, dict) else {}


def debug_token(
    app_id: str,
    app_secret: str,
    token: str,
    *,
    transport: httpx.BaseTransport | None = None,
    base_url: str | None = None,
    version: str | None = None,
    timeout: httpx.Timeout | None = None,
) -> TokenInfo:
    """Ask Meta whether this token is valid and when it expires."""
    payload = _debug_payload(
        app_id,
        app_secret,
        token,
        transport=transport,
        base_url=base_url,
        version=version,
        timeout=timeout,
    )
    data = payload.get("data")
    if not isinstance(data, dict):
        raise GraphError(
            GraphProblem(
                kind="unexpected_response",
                message="Meta did not return token details.",
                next_step="Check the App ID and App secret, then try again.",
            )
        )
    raw_expiry = data.get("expires_at")
    try:
        stamp = int(raw_expiry) if raw_expiry not in (None, "") else 0
    except (TypeError, ValueError):
        stamp = 0
    expires = (
        datetime.fromtimestamp(stamp, tz=timezone.utc) if stamp and stamp > 0 else None
    )
    scopes = data.get("scopes")
    return TokenInfo(
        is_valid=bool(data.get("is_valid")),
        expires_at=expires,
        scopes=tuple(str(item) for item in scopes) if isinstance(scopes, list) else (),
        token_type=str(data.get("type") or ""),
    )


def me_profile(client: MetaGraphClient) -> dict[str, Any]:
    """``GET /me`` with the pasted token: proves the value works before storing it."""
    payload = client.request("GET", "me", params={"fields": "id,name"})
    return {"id": str(payload.get("id") or ""), "name": str(payload.get("name") or "")}


# ---------------------------------------------------------------------------
# Public URL
# ---------------------------------------------------------------------------


def public_base_url() -> str:
    raw = (
        os.environ.get("PUBLIC_BASE_URL")
        or os.environ.get("APP_BASE_URL")
        or os.environ.get("NEXT_PUBLIC_APP_URL")
        or ""
    ).strip()
    return raw.rstrip("/")


def is_local_url(url: str) -> bool:
    """True for an address Meta can never reach, so D5 shows the open-access step."""
    if not url.strip():
        return True
    parsed = urlsplit(url if "://" in url else f"https://{url}")
    host = (parsed.hostname or "").lower()
    if host in ("", "localhost", "0.0.0.0", "::1", "127.0.0.1"):
        return True
    if host.startswith("127.") or host.endswith(".local") or host.endswith(".localhost"):
        return True
    return False


def looks_public(url: str) -> bool:
    """Public means an https origin Meta can fetch; a tunnel gives exactly that."""
    if is_local_url(url):
        return False
    return urlsplit(url).scheme == "https" and bool(urlsplit(url).hostname)


@dataclass
class PublicUrlStatus:
    ok: bool
    url: str = ""
    callback_url: str = ""
    reason: str = ""
    status_code: int | None = None

    def public(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "url": self.url,
            "callback_url": self.callback_url,
            "reason": self.reason,
            "status_code": self.status_code,
        }


def probe_handshake(
    base_url: str,
    verify_token: str,
    *,
    transport: httpx.BaseTransport | None = None,
    timeout: httpx.Timeout | None = None,
) -> PublicUrlStatus:
    """Call our own ``/api/meta/webhook`` handshake and compare the challenge.

    A 200 that echoes the random challenge proves three things at once: the
    origin is reachable from outside, the route is live, and the verify token
    matches what Meta will send. Anything else is a plain reason, not a toast.
    """
    from src.meta_onboarding.webhook import callback_url

    base = str(base_url or "").rstrip("/")
    callback = callback_url(base) if base else ""
    if not base:
        return PublicUrlStatus(
            ok=False,
            reason="empty",
            callback_url=callback,
        )
    if is_local_url(base):
        return PublicUrlStatus(ok=False, url=base, callback_url=callback, reason="local")
    if not looks_public(base):
        return PublicUrlStatus(ok=False, url=base, callback_url=callback, reason="not_https")
    nonce = secrets.token_hex(16)
    try:
        with httpx.Client(timeout=timeout or HANDSHAKE_TIMEOUT, transport=transport) as client:
            response = client.get(
                callback,
                params={
                    "hub.mode": "subscribe",
                    "hub.verify_token": verify_token,
                    "hub.challenge": nonce,
                },
            )
    except httpx.HTTPError:
        return PublicUrlStatus(ok=False, url=base, callback_url=callback, reason="unreachable")
    if response.status_code != 200:
        return PublicUrlStatus(
            ok=False,
            url=base,
            callback_url=callback,
            reason="rejected",
            status_code=response.status_code,
        )
    if response.text.strip() != nonce:
        return PublicUrlStatus(
            ok=False,
            url=base,
            callback_url=callback,
            reason="wrong_answer",
            status_code=response.status_code,
        )
    return PublicUrlStatus(ok=True, url=base, callback_url=callback, status_code=200)


def access_token_scopes_ok(scopes: tuple[str, ...] | list[str]) -> list[str]:
    """Which of the two permissions Meta did not grant, in plain names."""
    granted = {str(item) for item in scopes}
    return [
        name
        for name in ("whatsapp_business_management", "whatsapp_business_messaging")
        if name not in granted
    ]


def public_report(status: PublicUrlStatus, base_url: str) -> dict[str, Any]:
    """The D5 screen: say plainly why registration is blocked and what opens it."""
    if status.ok:
        return {**status.public(), "blocked": False, "reason": ""}
    reason = status.reason or "unreachable"
    return {
        **status.public(),
        "blocked": True,
        "reason": reason,
        "base_url": base_url,
        "options": ["cloudflared", "tailscale_funnel"],
    }


__all__ = [
    "APP_ID_PATTERN",
    "APP_SECRET_PATTERN",
    "Credentials",
    "EXPIRY_WARNING_SECONDS",
    "InvalidCredential",
    "MESSAGES",
    "PublicUrlStatus",
    "TokenInfo",
    "access_token_scopes_ok",
    "debug_token",
    "expiry_status",
    "is_local_url",
    "looks_public",
    "me_profile",
    "probe_handshake",
    "public_base_url",
    "public_report",
    "validate_credentials",
]

"""In-app WhatsApp Cloud API setup checks against Meta Graph API.

A self-hoster saves their own Meta app (WABA ID, Phone Number ID, encrypted
System User token) in the wizard. Three things are still needed before events
flow, and until now they could only be done by hand or through Meta's MCP
server:

* subscribe **this** app to the WABA (``POST /{waba_id}/subscribed_apps``);
* confirm the number is actually usable (``GET /{phone_number_id}``);
* know the callback URL and the tenant verify token to paste into Meta.

Everything here runs on the backend with the tenant's stored token. The token
only ever travels in the ``Authorization`` header of a request to Meta: it is
never put in a URL, a log line, an exception message or a response body.
``appsecret_proof`` and raw request headers are treated the same way by
:func:`redact_secrets`, which scrubs any string that is about to be surfaced.

Graph failures are mapped to an actionable :class:`GraphProblem` (expired
token, rejected parameter, missing permission); transport failures raise the
typed :class:`~src.providers.base.ProviderUnavailable`.
"""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import re
import socket
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx

from src.providers.base import ProviderUnavailable

log = logging.getLogger(__name__)

GRAPH_BASE_DEFAULT = "https://graph.facebook.com"
# Default version follows `.env.example`; an operator can pin another one with
# META_GRAPH_VERSION (validated below so env input cannot inject a URL).
GRAPH_DEFAULT_VERSION = "v21.0"
GRAPH_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
# Bounded retry, 5xx responses only: a rejected request (4xx) is never retried.
RETRY_ATTEMPTS = 3
RETRY_BACKOFF_S = 0.2
MAX_ERROR_MESSAGE_CHARS = 300

# The permission a WABA-level subscription and account read needs.
WEBHOOK_PERMISSION = "whatsapp_business_management"

# Graph error codes with a distinct remedy (see docs/setup/whatsapp-manual.md).
TOKEN_CODES = frozenset({190})
PARAMETER_CODES = frozenset({100})
PERMISSION_CODES = frozenset({200, 10})
# Meta's two throttling codes. They are retryable, unlike a rejected parameter.
RATE_LIMIT_CODES = frozenset({4, 613})

# A Meta user/system-user token starts with ``EAA`` and is far longer than the
# 32-character app secret or webhook verify token a self-hoster sometimes
# pastes instead. The shape is checked before spending a Graph round trip and
# the value itself is never echoed.
ACCESS_TOKEN_PREFIX = "EAA"
ACCESS_TOKEN_MIN_LENGTH = 100
INVALID_TOKEN_FORMAT_MESSAGE = (
    "This is not a WhatsApp access token. An access token starts with `EAA` and is "
    "about 200 characters; a 32-character value is an app secret or a verify token."
)
# Graph code 190 covers both expired tokens and a value Meta cannot parse at all.
_TOKEN_FORMAT_MARKERS = ("cannot parse access token", "invalid token format")
# Errors that mean "this host has no route for the address family we tried".
_ADDRESS_FAMILY_ERRNOS = frozenset({errno.ENETUNREACH})

_VERSION_PATTERN = re.compile(r"v[0-9]{1,3}\.[0-9]{1,2}")
_ID_PATTERN = re.compile(r"[0-9]{1,32}")

_NEXT_STEP_TOKEN = (
    "In Business Settings → System users, generate a new "
    "System User token with whatsapp_business_management and "
    "whatsapp_business_messaging, then save it again in the wizard."
)
_NEXT_STEP_INVALID_TOKEN = (
    "Paste the token from Meta app dashboard → Use cases → Connect with customers "
    "through WhatsApp → Step 1. Try it out → Generate access token (valid ~24 h, fine "
    "for a test). For a permanent token use Business Settings → System users → your "
    "user → Generate token with whatsapp_business_messaging and "
    "whatsapp_business_management."
)
_NEXT_STEP_PARAMETER = (
    "Compare the App ID, WABA ID and Phone Number ID with Meta Business Suite and "
    "WhatsApp Manager, then save the corrected value in the wizard."
)
_NEXT_STEP_PERMISSION = (
    "Grant {permission} to the System User in Meta Business Settings, generate a new "
    "token, and save it again in the wizard."
)
_NEXT_STEP_NETWORK = (
    "Check that this server can reach graph.facebook.com over HTTPS (egress firewall "
    "or proxy), then re-check."
)
_NEXT_STEP_RATE_LIMIT = (
    "Meta is throttling this app. Wait a few minutes, then press the same button again. "
    "Sending fewer requests at once avoids the limit."
)
_NEXT_STEP_UNEXPECTED = (
    "Re-check once. If Meta keeps answering differently from its documented payload, "
    "pin the Graph version with META_GRAPH_VERSION and report the response."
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


@dataclass(frozen=True, slots=True)
class GraphProblem:
    """One mapped Meta Graph failure, ready to show next to the failing step."""

    kind: str
    message: str
    next_step: str
    graph_code: int | None = None
    http_status: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "message": self.message,
            "next_step": self.next_step,
            "graph_code": self.graph_code,
            "http_status": self.http_status,
        }


class GraphError(RuntimeError):
    """A Graph API response Meta rejected, carrying the mapped problem."""

    def __init__(self, problem: GraphProblem) -> None:
        super().__init__(problem.kind)
        self.problem = problem


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _clean(text: Any, *, limit: int = MAX_ERROR_MESSAGE_CHARS) -> str:
    value = " ".join(str(text or "").split())
    return value[:limit]


def _provider_problem(detail: str = "") -> GraphProblem:
    return GraphProblem(
        kind="provider_unavailable",
        message="Meta Graph API could not be reached."
        + (f" {_clean(detail)}" if detail else ""),
        next_step=_NEXT_STEP_NETWORK,
    )


def _invalid_token_problem(
    *,
    graph_code: int | None = None,
    http_status: int | None = None,
) -> GraphProblem:
    return GraphProblem(
        kind="invalid_token_format",
        message=INVALID_TOKEN_FORMAT_MESSAGE,
        next_step=_NEXT_STEP_INVALID_TOKEN,
        graph_code=graph_code,
        http_status=http_status,
    )


def problem_for_payload(
    payload: Any,
    *,
    http_status: int | None = None,
    permission: str = WEBHOOK_PERMISSION,
    redact: Callable[[str], str] = redact_secrets,
) -> GraphProblem:
    """Map Meta's ``{"error": {...}}`` envelope to an actionable problem."""
    error = payload.get("error") if isinstance(payload, dict) else None
    error = error if isinstance(error, dict) else {}
    code = _as_int(error.get("code"))
    graph_message = redact(_clean(error.get("message")))
    if code in TOKEN_CODES:
        # 190 is both "expired" and "not a token at all"; only the second one is
        # fixable by pasting a different value instead of regenerating a token.
        if any(marker in graph_message.lower() for marker in _TOKEN_FORMAT_MARKERS):
            return _invalid_token_problem(graph_code=code, http_status=http_status)
        return GraphProblem(
            kind="token_expired",
            # Item contract: say what happened and what replaces the token.
            message="Your access token expired or is invalid: generate a new system-user token.",
            next_step=_NEXT_STEP_TOKEN,
            graph_code=code,
            http_status=http_status,
        )
    if code in PARAMETER_CODES:
        return GraphProblem(
            kind="invalid_parameter",
            message="Meta rejected a parameter: "
            + (graph_message or f"no Graph message (HTTP {http_status})."),
            next_step=_NEXT_STEP_PARAMETER,
            graph_code=code,
            http_status=http_status,
        )
    if code in PERMISSION_CODES:
        return GraphProblem(
            kind="missing_permission",
            message=f"The access token is missing the {permission} permission.",
            next_step=_NEXT_STEP_PERMISSION.format(permission=permission),
            graph_code=code,
            http_status=http_status,
        )
    if code in RATE_LIMIT_CODES:
        return GraphProblem(
            kind="rate_limited",
            message=(
                "Meta is rate limiting this app"
                + (f": {graph_message}" if graph_message else ".")
            ),
            next_step=_NEXT_STEP_RATE_LIMIT,
            graph_code=code,
            http_status=http_status,
        )
    return GraphProblem(
        kind="graph_error",
        message=(
            (f"Meta Graph API rejected the request: {graph_message}" if graph_message else "")
            or f"Meta Graph API rejected the request (HTTP {http_status})."
        ),
        next_step=_NEXT_STEP_UNEXPECTED,
        graph_code=code,
        http_status=http_status,
    )


def _unexpected(payload_status: int | None) -> GraphProblem:
    return GraphProblem(
        kind="unexpected_response",
        message=f"Meta Graph API returned an unexpected payload (HTTP {payload_status}).",
        next_step=_NEXT_STEP_UNEXPECTED,
        http_status=payload_status,
    )


def is_address_family_error(exc: BaseException) -> bool:
    """True when an exception chain says the address family had no route.

    On a host without an IPv6 route, ``graph.facebook.com`` resolves to AAAA
    first and the connect fails with ``ENETUNREACH`` (or a ``gaierror``) before
    Meta ever sees the request. httpx wraps that OSError in ``ConnectError``, so
    the whole ``__cause__``/``__context__`` chain is inspected.
    """
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, socket.gaierror):
            return True
        if isinstance(current, OSError) and current.errno in _ADDRESS_FAMILY_ERRNOS:
            return True
        current = current.__cause__ or current.__context__
    return False


class force_ipv4_resolution:
    """Temporarily make ``socket.getaddrinfo`` resolve IPv4 addresses only.

    Used for the single IPv4 retry (and every later call in the same report)
    after an address-family transport error. The previous resolver is restored
    in ``__exit__``'s ``finally``, so an exception during the retry cannot leak
    the patch into the rest of the process.
    """

    def __init__(self) -> None:
        self._previous: Callable[..., Any] | None = None

    def __enter__(self) -> force_ipv4_resolution:
        self._previous = socket.getaddrinfo
        previous = self._previous

        def ipv4_getaddrinfo(
            host: str,
            port: Any,
            family: int = 0,
            type: int = 0,  # noqa: A002 - mirrors socket.getaddrinfo's signature
            proto: int = 0,
            flags: int = 0,
        ) -> list[tuple[Any, ...]]:
            # Ignore the caller's family: this context exists to force IPv4.
            return previous(host, port, socket.AF_INET, type, proto, flags)

        socket.getaddrinfo = ipv4_getaddrinfo  # type: ignore[assignment]
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        try:
            return False
        finally:
            if self._previous is not None:
                socket.getaddrinfo = self._previous  # type: ignore[assignment]
                self._previous = None


class MetaGraphClient:
    """Minimal Graph API client for setup checks (token in a header only)."""

    def __init__(
        self,
        token: str,
        *,
        version: str | None = None,
        base_url: str | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: httpx.Timeout | None = None,
        attempts: int = RETRY_ATTEMPTS,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._token = str(token or "")
        self._version = version or graph_version()
        self._base = (base_url or graph_base_url()).rstrip("/")
        self._transport = transport
        self._timeout = timeout or GRAPH_TIMEOUT
        self._attempts = max(1, int(attempts))
        self._sleep = sleep or time.sleep
        # Set once an address-family transport error forces IPv4: the retried
        # request and every later request in this report use the forced resolver.
        self._ipv4_forced = False
        self._ipv4_retry_used = False
        self._ipv4_failure = ""

    @property
    def version(self) -> str:
        return self._version

    @property
    def ipv4_retry_used(self) -> bool:
        """True once a request had to be retried with IPv4 forced."""
        return self._ipv4_retry_used

    @property
    def ipv4_failure(self) -> str:
        """Redacted detail of the forced-IPv4 retry that failed, if any."""
        return self._ipv4_failure

    def redact(self, text: str) -> str:
        return redact_secrets(text, self._token)

    def _url(self, path: str) -> str:
        return f"{self._base}/{self._version}/{(path or '').lstrip('/')}"

    def _send(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None,
        headers: dict[str, str],
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """One HTTP attempt, with the resolver forced to IPv4 once required."""
        manager: Any = force_ipv4_resolution() if self._ipv4_forced else contextlib.nullcontext()
        with manager:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                return client.request(
                    method, url, params=params, headers=headers, json=json_body
                )

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
        permission: str = WEBHOOK_PERMISSION,
    ) -> dict[str, Any]:
        """Run one Graph call; raise :class:`GraphError` or ``ProviderUnavailable``."""
        # Cheap shape check before any round trip: an app secret or verify token
        # can never work, and Meta's "Cannot parse access token" answer would
        # otherwise be misread as an expired token.
        if token_shape(self._token) != "access_token":
            raise GraphError(_invalid_token_problem())
        url = self._url(path)
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
        for attempt in range(1, self._attempts + 1):
            try:
                response = self._send(method, url, params=params, headers=headers, json_body=json_body)
            except httpx.HTTPError as exc:
                if self._ipv4_forced or not is_address_family_error(exc):
                    # No retry on other transport errors: only 5xx responses are
                    # retried, plus the single IPv4 fallback below.
                    raise ProviderUnavailable("Meta Graph API unreachable") from exc
                # IPv6-first hosts die with ENETUNREACH before Meta sees the
                # request. Retry this same request once over IPv4 and keep IPv4
                # for the remaining calls in this report.
                self._ipv4_forced = True
                self._ipv4_retry_used = True
                try:
                    response = self._send(method, url, params=params, headers=headers, json_body=json_body)
                except httpx.HTTPError as retry_exc:
                    self._ipv4_failure = self.redact(_clean(retry_exc))
                    raise ProviderUnavailable(
                        "Meta Graph API unreachable over IPv4"
                    ) from retry_exc
            status = response.status_code
            log.debug("meta graph %s %s -> %s", method, path, status)
            if status >= 500:
                if attempt < self._attempts:
                    self._sleep(RETRY_BACKOFF_S * attempt)
                    continue
                raise GraphError(_provider_problem(f"(HTTP {status})"))
            try:
                payload = response.json()
            except ValueError:
                payload = None
            if status >= 400:
                raise GraphError(
                    problem_for_payload(
                        payload,
                        http_status=status,
                        permission=permission,
                        redact=self.redact,
                    )
                )
            if not isinstance(payload, dict):
                raise GraphError(_unexpected(status))
            return payload
        raise GraphError(_provider_problem())  # pragma: no cover - loop always returns or raises


def _graph_id(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not _ID_PATTERN.fullmatch(text):
        raise ValueError(f"invalid {field}")
    return text


def _step(
    state: str,
    ok: bool,
    *,
    detail: str = "",
    next_step: str | None = None,
    error: GraphProblem | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "state": state,
        "ok": ok,
        "detail": detail,
        "next_step": next_step,
        "error": error.as_dict() if error else None,
        **extra,
    }


def _failed(problem: GraphProblem, **extra: Any) -> dict[str, Any]:
    return _step(
        "failed",
        False,
        detail=problem.message,
        next_step=problem.next_step,
        error=problem,
        **extra,
    )


def _skipped(blocker: GraphProblem, **extra: Any) -> dict[str, Any]:
    return _step(
        "skipped",
        False,
        detail=f"Not checked: {blocker.message}",
        next_step=blocker.next_step,
        error=blocker,
        **extra,
    )


def _blocking(step: dict[str, Any]) -> GraphProblem | None:
    """A failure that makes every later Graph call pointless."""
    error = step.get("error")
    if isinstance(error, dict) and error.get("kind") in (
        "token_expired",
        "invalid_token_format",
        "provider_unavailable",
    ):
        return GraphProblem(
            kind=str(error["kind"]),
            message=str(error.get("message") or ""),
            next_step=str(error.get("next_step") or ""),
            graph_code=_as_int(error.get("graph_code")),
            http_status=_as_int(error.get("http_status")),
        )
    return None


def _subscribed_apps(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Normalize both documented ``subscribed_apps`` payload shapes."""
    data = payload.get("data")
    apps: list[dict[str, str]] = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        nested = item.get("whatsapp_business_api_data")
        source = nested if isinstance(nested, dict) else item
        app_id = str(source.get("id") or "").strip()
        if not app_id:
            continue
        apps.append({"id": app_id, "name": str(source.get("name") or "").strip()})
    return apps


def _check_subscription(
    client: MetaGraphClient,
    waba_id: str,
    app_id: str | None,
    *,
    subscribe: bool,
) -> dict[str, Any]:
    try:
        if subscribe:
            client.request(
                "POST", f"{waba_id}/subscribed_apps", permission=WEBHOOK_PERMISSION
            )
        payload = client.request(
            "GET", f"{waba_id}/subscribed_apps", permission=WEBHOOK_PERMISSION
        )
    except GraphError as exc:
        return _failed(exc.problem, subscribed=None, apps=[])
    except ProviderUnavailable as exc:
        return _failed(_provider_problem(str(exc)), subscribed=None, apps=[])

    apps = _subscribed_apps(payload)
    app_ids = [item["id"] for item in apps]
    listed = bool(app_id and app_id in app_ids) if app_id else bool(apps)
    if listed:
        return _step(
            "ok",
            True,
            detail=f"Meta lists app {app_id or app_ids[0]} as subscribed to this WABA.",
            subscribed=True,
            apps=apps,
        )
    if apps:
        return _step(
            "attention",
            False,
            detail=(
                "Meta lists another app as subscribed to this WABA, not "
                f"{(app_id or 'this app')}."
            ),
            next_step=(
                "Save the App ID whose System User token you are using, then re-check. "
                "A different Meta app cannot receive this WABA's events."
            ),
            subscribed=False,
            apps=apps,
        )
    if subscribe:
        return _step(
            "attention",
            False,
            detail="Meta accepted the subscribe call but still lists no subscribed app.",
            next_step="Wait a few seconds and re-check; if it stays empty, confirm the System User still has whatsapp_business_management.",
            subscribed=False,
            apps=[],
        )
    return _step(
        "attention",
        False,
        detail="No app is subscribed to this WABA, so Meta sends no events.",
        next_step="Run Verify connection to subscribe this app, then re-check.",
        subscribed=False,
        apps=[],
    )


def _check_numbers(
    client: MetaGraphClient,
    waba_id: str,
    phone_number_id: str,
    blocker: GraphProblem | None,
) -> dict[str, Any]:
    if blocker is not None:
        return _skipped(blocker, items=[], bound_phone_listed=None)
    try:
        payload = client.request(
            "GET",
            f"{waba_id}/phone_numbers",
            params={
                "fields": "display_phone_number,verified_name,quality_rating,status",
            },
            permission=WEBHOOK_PERMISSION,
        )
    except GraphError as exc:
        return _failed(exc.problem, items=[], bound_phone_listed=None)
    except ProviderUnavailable as exc:
        return _failed(_provider_problem(str(exc)), items=[], bound_phone_listed=None)

    data = payload.get("data")
    if not isinstance(data, list):
        problem = _unexpected(200)
        return _failed(problem, items=[], bound_phone_listed=None)
    items = [
        {
            "id": str(item.get("id") or ""),
            "display_phone_number": item.get("display_phone_number"),
            "verified_name": item.get("verified_name"),
            "quality_rating": item.get("quality_rating"),
            "status": item.get("status"),
        }
        for item in data
        if isinstance(item, dict)
    ]
    listed = any(item["id"] == phone_number_id for item in items)
    if not items:
        return _step(
            "attention",
            False,
            detail="Meta returned no phone numbers for this WABA.",
            next_step=(
                "Add the number to this WhatsApp Business Account in Meta WhatsApp "
                "Manager, then re-check."
            ),
            items=[],
            bound_phone_listed=False,
        )
    if not listed:
        return _step(
            "attention",
            False,
            detail=f"Phone Number ID {phone_number_id} is not part of this WABA.",
            next_step=_NEXT_STEP_PARAMETER,
            items=items,
            bound_phone_listed=False,
        )
    return _step(
        "ok",
        True,
        detail=f"Meta returned {len(items)} phone number(s) for this WABA.",
        items=items,
        bound_phone_listed=True,
    )


def _check_phone(
    client: MetaGraphClient,
    phone_number_id: str,
    numbers: dict[str, Any],
    blocker: GraphProblem | None,
) -> dict[str, Any]:
    extra: dict[str, Any] = {
        "display_phone_number": None,
        "verified_name": None,
        "quality_rating": None,
        "status": None,
        "code_verification_status": None,
        "listed": None,
    }
    if blocker is not None:
        return _skipped(blocker, **extra)
    try:
        payload = client.request(
            "GET",
            phone_number_id,
            params={
                "fields": (
                    "display_phone_number,verified_name,quality_rating,"
                    "code_verification_status"
                )
            },
            permission=WEBHOOK_PERMISSION,
        )
    except GraphError as exc:
        return _failed(exc.problem, **extra)
    except ProviderUnavailable as exc:
        return _failed(_provider_problem(str(exc)), **extra)

    display = payload.get("display_phone_number")
    if not display:
        return _failed(_unexpected(200), **extra)
    listed_item = next(
        (
            item
            for item in numbers.get("items") or []
            if item.get("id") == phone_number_id
        ),
        None,
    )
    detail = {
        "display_phone_number": display,
        "verified_name": payload.get("verified_name"),
        "quality_rating": payload.get("quality_rating"),
        "status": listed_item.get("status") if listed_item else None,
        "code_verification_status": payload.get("code_verification_status"),
        "listed": listed_item is not None,
    }
    status = detail["status"]
    quality = detail["quality_rating"] or "unknown"
    if status is not None and status != "CONNECTED":
        return _step(
            "attention",
            False,
            detail=f"Number {display} is not usable yet (status {status}, quality {quality}).",
            next_step=(
                "Finish the number's verification in Meta WhatsApp Manager; it must show "
                "CONNECTED before messages can flow."
            ),
            **detail,
        )
    return _step(
        "ok",
        True,
        detail=(
            f"Number {display} is usable"
            f" ({'status ' + status if status else 'status not reported'}, quality {quality})."
        ),
        **detail,
    )


def _checked_at(now: datetime | None) -> str:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _network_step(client: MetaGraphClient) -> dict[str, Any]:
    """Report the resolver path so the panel can say "IPv4 retry used"."""
    if client.ipv4_retry_used and client.ipv4_failure:
        problem = _provider_problem(client.ipv4_failure)
        return _step(
            "failed",
            False,
            detail=(
                "Meta Graph API was unreachable over IPv6, and the forced IPv4 retry "
                "failed too."
            ),
            next_step=problem.next_step,
            error=problem,
            ipv4_retry=True,
        )
    if client.ipv4_retry_used:
        return _step(
            "ok",
            True,
            detail=(
                "IPv4 retry used: graph.facebook.com was unreachable over IPv6, so the "
                "retried request and the rest of this check used IPv4."
            ),
            ipv4_retry=True,
        )
    return _step(
        "ok",
        True,
        detail="No IPv4 fallback was needed.",
        ipv4_retry=False,
    )


def verify_setup(
    *,
    waba_id: str,
    phone_number_id: str,
    token: str,
    app_id: str | None = None,
    subscribe: bool = True,
    version: str | None = None,
    base_url: str | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run the setup checks and return one structured, secret-free report.

    ``subscribe=True`` (the Verify connection action) also calls
    ``POST /{waba_id}/subscribed_apps``; ``subscribe=False`` (the read-only
    ``graph-status`` poll) only reads. Both are idempotent: re-running them
    returns the same report apart from ``checked_at``.
    """
    waba = _graph_id(waba_id, "waba_id")
    phone = _graph_id(phone_number_id, "phone_number_id")
    client = MetaGraphClient(
        token,
        version=version,
        base_url=base_url,
        transport=transport,
        sleep=sleep,
    )
    subscription = _check_subscription(client, waba, app_id, subscribe=subscribe)
    blocker = _blocking(subscription)
    numbers = _check_numbers(client, waba, phone, blocker)
    phone_number = _check_phone(client, phone, numbers, blocker)
    network = _network_step(client)
    steps = {
        "network": network,
        "subscription": subscription,
        "phone_numbers": numbers,
        "phone_number": phone_number,
    }
    return {
        # `ok` covers the Graph checks only; webhook readiness is added by the route.
        "ok": all(step["ok"] for step in steps.values()),
        "checked_at": _checked_at(now),
        "graph_version": client.version,
        **steps,
    }


__all__ = [
    "ACCESS_TOKEN_MIN_LENGTH",
    "ACCESS_TOKEN_PREFIX",
    "GRAPH_BASE_DEFAULT",
    "GRAPH_DEFAULT_VERSION",
    "GraphError",
    "GraphProblem",
    "INVALID_TOKEN_FORMAT_MESSAGE",
    "MetaGraphClient",
    "PARAMETER_CODES",
    "PERMISSION_CODES",
    "RETRY_ATTEMPTS",
    "TOKEN_CODES",
    "WEBHOOK_PERMISSION",
    "force_ipv4_resolution",
    "graph_base_url",
    "graph_version",
    "is_address_family_error",
    "problem_for_payload",
    "redact_secrets",
    "token_shape",
    "verify_setup",
]

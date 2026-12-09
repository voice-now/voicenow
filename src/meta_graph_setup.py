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

import logging
import os
import re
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

_VERSION_PATTERN = re.compile(r"v[0-9]{1,3}\.[0-9]{1,2}")
_ID_PATTERN = re.compile(r"[0-9]{1,32}")

_NEXT_STEP_TOKEN = (
    "In Meta Business Suite open Settings > Users > System users, generate a new "
    "System User token with whatsapp_business_management and "
    "whatsapp_business_messaging, then save it again in the wizard."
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

    @property
    def version(self) -> str:
        return self._version

    def redact(self, text: str) -> str:
        return redact_secrets(text, self._token)

    def _url(self, path: str) -> str:
        return f"{self._base}/{self._version}/{(path or '').lstrip('/')}"

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        permission: str = WEBHOOK_PERMISSION,
    ) -> dict[str, Any]:
        """Run one Graph call; raise :class:`GraphError` or ``ProviderUnavailable``."""
        url = self._url(path)
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
        for attempt in range(1, self._attempts + 1):
            try:
                with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                    response = client.request(method, url, params=params, headers=headers)
            except httpx.HTTPError as exc:
                # No retry on transport errors: only 5xx responses are retried.
                raise ProviderUnavailable("Meta Graph API unreachable") from exc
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
    if isinstance(error, dict) and error.get("kind") in ("token_expired", "provider_unavailable"):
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
    steps = {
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
    "GRAPH_BASE_DEFAULT",
    "GRAPH_DEFAULT_VERSION",
    "GraphError",
    "GraphProblem",
    "MetaGraphClient",
    "PARAMETER_CODES",
    "PERMISSION_CODES",
    "RETRY_ATTEMPTS",
    "TOKEN_CODES",
    "WEBHOOK_PERMISSION",
    "graph_base_url",
    "graph_version",
    "problem_for_payload",
    "redact_secrets",
    "verify_setup",
]

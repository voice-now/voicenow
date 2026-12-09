"""The retrying Graph HTTP client (token only in the Authorization header).

One responsibility per module; see :mod:`src.meta_graph_setup`.
"""
from __future__ import annotations

import contextlib
import socket
import time
from typing import Any, Callable

import httpx

from src.providers.base import ProviderUnavailable

from .config import graph_base_url, graph_version, redact_secrets, token_shape
from .constants import (
    GRAPH_TIMEOUT,
    RETRY_ATTEMPTS,
    RETRY_BACKOFF_S,
    WEBHOOK_PERMISSION,
    _ADDRESS_FAMILY_ERRNOS,
    log,
)
from .problems import (
    GraphError,
    _clean,
    _invalid_token_problem,
    _provider_problem,
    _unexpected,
    problem_for_payload,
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

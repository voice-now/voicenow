"""In-app Graph API setup checks (subscribe, numbers, verify + graph-status).

Every Graph call in these tests goes through ``httpx.MockTransport`` (or, for
the end-to-end proof, a local stub HTTP server that stands in for Meta). No
test reaches graph.facebook.com and no test uses a real access token.
"""

from __future__ import annotations

import errno
import json
import logging
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import meta_graph_setup
from src.providers.base import ProviderUnavailable

TENANT_ID = "11111111-1111-1111-1111-111111111111"
APP_ID = "123456789012345"
WABA_ID = "222222222222222"
PHONE_ID = "333333333333333"
# Realistic *shape* (starts with EA, longer than 100 chars) without looking
# like a live Graph token to a secret scanner. It is never printed or logged.
ACCESS_TOKEN = "EAA" + "test-only-not-a-real-token-" * 6
VERIFY_TOKEN = "tenant-verify-token-value"
GRAPH_VERSION = "v21.0"

SCOPE = f"/{GRAPH_VERSION}"


# -- stub Graph -------------------------------------------------------------


class StubGraph:
    """Callable ``httpx.MockTransport`` handler that records what was requested."""

    def __init__(self, handler):
        self._handler = handler
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._handler(request)

    @property
    def calls(self) -> list[tuple[str, str]]:
        return [(request.method, request.url.path) for request in self.requests]

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def graph_error(code: int, message: str = "graph said no") -> dict:
    return {
        "error": {
            "message": message,
            "type": "OAuthException" if code == 190 else "GraphMethodException",
            "code": code,
            "fbtrace_id": "stub-trace",
        }
    }


def ok_payload(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if request.method == "POST" and path == f"{SCOPE}/{WABA_ID}/subscribed_apps":
        return httpx.Response(200, json={"success": True})
    if request.method == "GET" and path == f"{SCOPE}/{WABA_ID}/subscribed_apps":
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "whatsapp_business_api_data": {
                            "id": APP_ID,
                            "name": "Voice Now Demo",
                            "link": "https://example.test/app",
                        }
                    }
                ]
            },
        )
    if path == f"{SCOPE}/{WABA_ID}/phone_numbers":
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": PHONE_ID,
                        "display_phone_number": "+62 812 0000 1111",
                        "verified_name": "Voice Now Demo",
                        "quality_rating": "GREEN",
                        "status": "CONNECTED",
                    },
                    {
                        "id": "444444444444444",
                        "display_phone_number": "+62 812 0000 2222",
                        "verified_name": "Voice Now Demo 2",
                        "quality_rating": "YELLOW",
                        "status": "CONNECTED",
                    },
                ]
            },
        )
    if path == f"{SCOPE}/{PHONE_ID}":
        return httpx.Response(
            200,
            json={
                "display_phone_number": "+62 812 0000 1111",
                "verified_name": "Voice Now Demo",
                "quality_rating": "GREEN",
                "code_verification_status": "VERIFIED",
            },
        )
    return httpx.Response(404, json=graph_error(100, f"no stub for {request.method} {path}"))


def report_from(handler=ok_payload, **overrides):
    stub = StubGraph(handler)
    kwargs = {
        "waba_id": WABA_ID,
        "phone_number_id": PHONE_ID,
        "token": ACCESS_TOKEN,
        "app_id": APP_ID,
        "transport": stub.transport(),
        "sleep": lambda seconds: None,
    }
    kwargs.update(overrides)
    return meta_graph_setup.verify_setup(**kwargs), stub


# -- happy path -------------------------------------------------------------


def test_verify_subscribes_and_reports_every_step():
    report, stub = report_from()

    assert stub.calls == [
        ("POST", f"{SCOPE}/{WABA_ID}/subscribed_apps"),
        ("GET", f"{SCOPE}/{WABA_ID}/subscribed_apps"),
        ("GET", f"{SCOPE}/{WABA_ID}/phone_numbers"),
        ("GET", f"{SCOPE}/{PHONE_ID}"),
    ]
    assert report["ok"] is True
    assert report["graph_version"] == GRAPH_VERSION
    subscription = report["subscription"]
    assert subscription["state"] == "ok"
    assert subscription["subscribed"] is True
    assert subscription["apps"] == [{"id": APP_ID, "name": "Voice Now Demo"}]

    numbers = report["phone_numbers"]
    assert numbers["ok"] is True
    assert numbers["bound_phone_listed"] is True
    assert numbers["items"][0] == {
        "id": PHONE_ID,
        "display_phone_number": "+62 812 0000 1111",
        "verified_name": "Voice Now Demo",
        "quality_rating": "GREEN",
        "status": "CONNECTED",
    }

    phone = report["phone_number"]
    assert phone["ok"] is True
    assert phone["status"] == "CONNECTED"
    assert phone["quality_rating"] == "GREEN"
    assert phone["code_verification_status"] == "VERIFIED"
    assert phone["listed"] is True


def test_phone_detail_requests_the_documented_fields():
    _, stub = report_from()
    phone_request = next(
        request for request in stub.requests if request.url.path == f"{SCOPE}/{PHONE_ID}"
    )
    assert phone_request.url.params["fields"] == (
        "display_phone_number,verified_name,quality_rating,code_verification_status"
    )
    numbers_request = next(
        request
        for request in stub.requests
        if request.url.path == f"{SCOPE}/{WABA_ID}/phone_numbers"
    )
    assert numbers_request.url.params["fields"] == (
        "display_phone_number,verified_name,quality_rating,status"
    )


def test_graph_token_travels_only_in_the_authorization_header():
    report, stub = report_from()
    for request in stub.requests:
        assert ACCESS_TOKEN not in str(request.url)
        assert "access_token" not in request.url.params
        assert request.headers["Authorization"] == f"Bearer {ACCESS_TOKEN}"
    assert ACCESS_TOKEN not in json.dumps(report)


# -- error mapping ----------------------------------------------------------


def test_graph_code_190_maps_to_expired_token():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json=graph_error(190, "Error validating access token: Session has expired"))

    report, stub = report_from(handler)
    subscription = report["subscription"]
    assert subscription["state"] == "failed"
    assert subscription["error"]["kind"] == "token_expired"
    assert subscription["error"]["graph_code"] == 190
    assert "access token expired" in subscription["error"]["message"]
    assert "generate a new system-user token" in subscription["error"]["message"]
    assert "System users" in subscription["next_step"]
    # One failed call is enough to know every later call would fail too.
    assert len(stub.requests) == 1
    assert report["phone_numbers"]["state"] == "skipped"
    assert report["phone_number"]["state"] == "skipped"
    assert report["ok"] is False


def test_graph_code_190_cannot_parse_is_a_format_problem_not_an_expired_token():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json=graph_error(190, "Cannot parse access token"))

    report, stub = report_from(handler)
    problem = report["subscription"]["error"]

    assert problem["kind"] == "invalid_token_format"
    assert problem["graph_code"] == 190
    assert problem["message"] == meta_graph_setup.INVALID_TOKEN_FORMAT_MESSAGE
    assert "starts with `EA`" in problem["message"]
    assert "`EAA` or `EAG`" in problem["message"]
    assert "over 100 characters" in problem["message"]
    assert "32-character value is an app secret or a verify token" in problem["message"]
    assert "Use cases" in problem["next_step"]
    assert "Step 1. Try it out" in problem["next_step"]
    assert "System users" in problem["next_step"]
    # A wrong value blocks every later call too.
    assert report["phone_numbers"]["state"] == "skipped"
    assert report["phone_number"]["state"] == "skipped"
    assert len(stub.requests) == 1
    assert report["ok"] is False
    assert ACCESS_TOKEN not in json.dumps(report)


def test_token_shape_accepts_ea_uppercase_prefix_and_rejects_bad_shapes():
    shape = meta_graph_setup.token_shape

    assert shape("EAA" + "a" * 98) == "access_token"  # 101 characters
    assert shape("EAG" + "g" * 160) == "access_token"
    assert shape("EAZ" + "z" * 120) == "access_token"
    assert shape("EAG" + "aB3_-" * 30) == "access_token"
    assert shape("EAA" + "a" * 97) == "invalid_token_format"  # exactly 100
    assert shape("  EAA" + "-" * 205 + "  ") == "access_token"
    assert shape("eaa" + "a" * 205) == "invalid_token_format"
    assert shape("Eaa" + "a" * 205) == "invalid_token_format"
    assert shape("EA1" + "a" * 205) == "invalid_token_format"
    assert shape("XAA" + "a" * 205) == "invalid_token_format"
    assert shape("EAA" + "a" * 50 + " " + "a" * 60) == "invalid_token_format"
    assert shape("EAA" + "a" * 50 + "\n" + "a" * 60) == "invalid_token_format"
    assert shape("EAG" + "a" * 50 + "+" + "a" * 60) == "invalid_token_format"
    assert shape("deadbeef" * 4) == "invalid_token_format"  # a 32-char app secret
    assert shape("voice-now-verify-token") == "invalid_token_format"
    assert shape("") == "invalid_token_format"
    assert shape(None) == "invalid_token_format"


def test_token_shape_never_echoes_the_value():
    secret = "EAAshort-value-that-is-not-a-token"
    assert secret not in meta_graph_setup.token_shape(secret)
    assert "EAA" not in meta_graph_setup.token_shape(secret)


def test_invalid_token_shape_fails_before_any_graph_round_trip():
    stub = StubGraph(ok_payload)
    wrong_value = "deadbeef" * 4

    report = meta_graph_setup.verify_setup(
        waba_id=WABA_ID,
        phone_number_id=PHONE_ID,
        token=wrong_value,
        app_id=APP_ID,
        transport=stub.transport(),
        sleep=lambda seconds: None,
    )

    subscription = report["subscription"]
    assert stub.requests == []
    assert subscription["state"] == "failed"
    assert subscription["error"]["kind"] == "invalid_token_format"
    assert subscription["error"]["message"] == meta_graph_setup.INVALID_TOKEN_FORMAT_MESSAGE
    assert report["phone_numbers"]["state"] == "skipped"
    assert report["phone_number"]["state"] == "skipped"
    assert report["ok"] is False
    assert wrong_value not in json.dumps(report)


def test_graph_code_100_quotes_the_graph_message():
    graph_message = "(#100) Tried accessing nonexisting field (phone_numbers)"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json=graph_error(100, graph_message))

    report, _ = report_from(handler)
    problem = report["subscription"]["error"]
    assert problem["kind"] == "invalid_parameter"
    assert graph_message in problem["message"]
    assert "WABA ID" in problem["next_step"]


@pytest.mark.parametrize("code", [200, 10])
def test_permission_codes_name_the_missing_permission(code):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json=graph_error(code, "Permissions error"))

    report, _ = report_from(handler)
    problem = report["subscription"]["error"]
    assert problem["kind"] == "missing_permission"
    assert "whatsapp_business_management" in problem["message"]
    assert "whatsapp_business_management" in problem["next_step"]


def test_network_failure_is_a_typed_provider_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("dns failure", request=request)

    report, _ = report_from(handler)
    problem = report["subscription"]["error"]
    assert problem["kind"] == "provider_unavailable"
    assert "could not be reached" in problem["message"]
    assert report["phone_numbers"]["state"] == "skipped"
    assert report["phone_number"]["state"] == "skipped"


def test_client_raises_typed_provider_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    client = meta_graph_setup.MetaGraphClient(
        ACCESS_TOKEN, transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ProviderUnavailable):
        client.request("GET", f"{WABA_ID}/phone_numbers")


def test_5xx_is_retried_but_4xx_is_not():
    attempts = {"count": 0}
    subscribe = ("POST", f"{SCOPE}/{WABA_ID}/subscribed_apps")

    def flaky(request: httpx.Request) -> httpx.Response:
        if (request.method, request.url.path) != subscribe:
            return ok_payload(request)
        attempts["count"] += 1
        if attempts["count"] < 3:
            return httpx.Response(503, json={"error": {"message": "busy"}})
        return httpx.Response(200, json={"success": True})

    report, stub = report_from(flaky)
    assert report["ok"] is True
    assert attempts["count"] == 3
    assert stub.calls.count(("POST", f"{SCOPE}/{WABA_ID}/subscribed_apps")) == 3

    attempts["count"] = 0

    def rejected(request: httpx.Request) -> httpx.Response:
        if (request.method, request.url.path) != subscribe:
            return ok_payload(request)
        attempts["count"] += 1
        return httpx.Response(400, json=graph_error(100, "bad field"))

    report, _ = report_from(rejected)
    assert report["subscription"]["state"] == "failed"
    assert attempts["count"] == 1


def test_retry_budget_is_bounded():
    attempts = {"count": 0}

    def always_503(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        return httpx.Response(503, json={"error": {"message": "busy"}})

    report, _ = report_from(always_503)
    assert attempts["count"] == meta_graph_setup.RETRY_ATTEMPTS
    assert report["subscription"]["error"]["kind"] == "provider_unavailable"


# -- IPv4 fallback (hosts with no IPv6 route) --------------------------------


def fake_resolver(seen: list[int]):
    """Resolver stub: an unforced lookup answers AAAA, a forced one answers A."""

    def resolve(host, port, family=0, type=0, proto=0, flags=0):  # noqa: A002
        seen.append(family)
        resolved = socket.AF_INET6 if family != socket.AF_INET else socket.AF_INET
        address = "::1" if resolved == socket.AF_INET6 else "127.0.0.1"
        return [(resolved, socket.SOCK_STREAM, 6, "", (address, port))]

    return resolve


def ipv6_unreachable(request: httpx.Request) -> httpx.ConnectError:
    return httpx.ConnectError(
        "[Errno 101] Network is unreachable", request=request
    )


def test_is_address_family_error_walks_the_cause_chain():
    enetunreach = OSError(errno.ENETUNREACH, "Network is unreachable")
    assert meta_graph_setup.is_address_family_error(enetunreach) is True
    wrapped = httpx.ConnectError("unreachable")
    wrapped.__cause__ = enetunreach
    assert meta_graph_setup.is_address_family_error(wrapped) is True
    gaierror = socket.gaierror(socket.EAI_NONAME, "Name or service not known")
    assert meta_graph_setup.is_address_family_error(gaierror) is True
    # A refused/read-timeout error is not addressed to the resolver: no fallback.
    assert meta_graph_setup.is_address_family_error(httpx.ReadTimeout("slow")) is False
    assert meta_graph_setup.is_address_family_error(OSError(errno.ECONNREFUSED, "no")) is False


def test_force_ipv4_context_manager_restores_the_resolver_even_on_error(monkeypatch):
    families: list[int] = []
    fake = fake_resolver(families)
    monkeypatch.setattr(socket, "getaddrinfo", fake)

    with meta_graph_setup.force_ipv4_resolution():
        assert socket.getaddrinfo is not fake
        resolved = socket.getaddrinfo("graph.facebook.com", 443, type=socket.SOCK_STREAM)
        assert resolved[0][0] == socket.AF_INET
        assert families == [socket.AF_INET]
    assert socket.getaddrinfo is fake

    with pytest.raises(RuntimeError, match="boom"):
        with meta_graph_setup.force_ipv4_resolution():
            assert socket.getaddrinfo is not fake
            raise RuntimeError("boom")
    assert socket.getaddrinfo is fake


def test_enetunreach_retries_once_over_ipv4_and_reuses_it(monkeypatch):
    resolver_families: list[int] = []
    fake = fake_resolver(resolver_families)
    monkeypatch.setattr(socket, "getaddrinfo", fake)
    attempts: list[httpx.Request] = []
    observed: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        # Observe which address family the client is resolving with right now.
        attempts.append(request)
        family = socket.getaddrinfo("graph.facebook.com", 443, type=socket.SOCK_STREAM)[0][0]
        observed.append(family)
        if len(attempts) == 1:
            raise ipv6_unreachable(request) from OSError(
                errno.ENETUNREACH, "Network is unreachable"
            )
        return ok_payload(request)

    report, stub = report_from(handler)

    assert report["ok"] is True
    assert report["network"]["state"] == "ok"
    assert report["network"]["ok"] is True
    assert report["network"]["ipv4_retry"] is True
    assert "IPv4 retry used" in report["network"]["detail"]
    # First attempt unforced (AAAA), the retry and every later call forced to A.
    assert observed == [socket.AF_INET6, socket.AF_INET, socket.AF_INET, socket.AF_INET, socket.AF_INET]
    assert resolver_families[0] == 0
    assert resolver_families[1:] == [socket.AF_INET] * 4
    assert len(attempts) == 5  # POST + its retry, then the three reads
    assert ("POST", f"{SCOPE}/{WABA_ID}/subscribed_apps") in stub.calls
    # The patch never leaks out of the client.
    assert socket.getaddrinfo is fake


def test_failed_ipv4_retry_is_reported_and_the_resolver_is_restored(monkeypatch):
    families: list[int] = []
    fake = fake_resolver(families)
    monkeypatch.setattr(socket, "getaddrinfo", fake)
    attempts: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        raise ipv6_unreachable(request) from OSError(
            errno.ENETUNREACH, "Network is unreachable"
        )

    report, _ = report_from(handler)

    assert report["ok"] is False
    assert report["subscription"]["error"]["kind"] == "provider_unavailable"
    assert report["network"]["state"] == "failed"
    assert report["network"]["ipv4_retry"] is True
    assert report["network"]["error"]["kind"] == "provider_unavailable"
    assert "graph.facebook.com" in report["network"]["next_step"]
    assert report["phone_numbers"]["state"] == "skipped"
    assert report["phone_number"]["state"] == "skipped"
    assert len(attempts) == 2  # the first attempt plus exactly one IPv4 retry
    assert socket.getaddrinfo is fake


def test_gaierror_cause_also_triggers_the_ipv4_retry(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", fake_resolver([]))
    attempts: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        if len(attempts) == 1:
            raise httpx.ConnectError("dns failed", request=request) from socket.gaierror(
                socket.EAI_NONAME, "Name or service not known"
            )
        return ok_payload(request)

    report, _ = report_from(handler)
    assert report["ok"] is True
    assert report["network"]["ipv4_retry"] is True
    assert len(attempts) == 5


# -- subscription / number states -------------------------------------------


def test_no_subscribed_app_reports_attention():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"data": []})

    report, _ = report_from(handler)
    subscription = report["subscription"]
    assert subscription["ok"] is False
    assert subscription["state"] == "attention"
    assert subscription["subscribed"] is False
    assert "no subscribed app" in subscription["detail"]


def test_other_app_subscribed_is_not_our_subscription():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"success": True})
        return httpx.Response(
            200, json={"data": [{"whatsapp_business_api_data": {"id": "999", "name": "Other"}}]}
        )

    report, _ = report_from(handler)
    subscription = report["subscription"]
    assert subscription["subscribed"] is False
    assert "another app" in subscription["detail"]
    assert "App ID" in subscription["next_step"]


def test_bound_phone_not_in_the_waba_is_flagged():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"{SCOPE}/{WABA_ID}/phone_numbers":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "444444444444444",
                            "display_phone_number": "+62 812 0000 2222",
                            "verified_name": "Other",
                            "quality_rating": "GREEN",
                            "status": "CONNECTED",
                        }
                    ]
                },
            )
        return ok_payload(request)

    report, _ = report_from(handler)
    numbers = report["phone_numbers"]
    assert numbers["ok"] is False
    assert numbers["bound_phone_listed"] is False
    assert PHONE_ID in numbers["detail"]
    assert report["phone_number"]["listed"] is False


def test_number_that_is_not_connected_needs_attention():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"success": True})
        if request.url.path == f"{SCOPE}/{WABA_ID}/subscribed_apps":
            return httpx.Response(
                200, json={"data": [{"whatsapp_business_api_data": {"id": APP_ID}}]}
            )
        if request.url.path == f"{SCOPE}/{WABA_ID}/phone_numbers":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": PHONE_ID,
                            "display_phone_number": "+62 812 0000 1111",
                            "verified_name": "Voice Now Demo",
                            "quality_rating": "YELLOW",
                            "status": "PENDING",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "display_phone_number": "+62 812 0000 1111",
                "verified_name": "Voice Now Demo",
                "quality_rating": "YELLOW",
                "code_verification_status": "NOT_VERIFIED",
            },
        )

    report, _ = report_from(handler)
    phone = report["phone_number"]
    assert phone["ok"] is False
    assert phone["state"] == "attention"
    assert phone["status"] == "PENDING"
    assert "not usable yet" in phone["detail"]
    assert "WhatsApp Manager" in phone["next_step"]
    assert report["ok"] is False


def test_recheck_is_idempotent():
    stub = StubGraph(ok_payload)
    kwargs = {
        "waba_id": WABA_ID,
        "phone_number_id": PHONE_ID,
        "token": ACCESS_TOKEN,
        "app_id": APP_ID,
        "transport": stub.transport(),
        "sleep": lambda seconds: None,
    }
    first = meta_graph_setup.verify_setup(**kwargs)
    second = meta_graph_setup.verify_setup(**kwargs)
    assert first.pop("checked_at")
    assert second.pop("checked_at")
    assert first == second
    # Re-check re-subscribes (Meta treats it as a no-op) instead of piling up rows.
    assert stub.calls.count(("POST", f"{SCOPE}/{WABA_ID}/subscribed_apps")) == 2


def test_read_only_status_never_subscribes():
    report, stub = report_from(subscribe=False)
    assert ("POST", f"{SCOPE}/{WABA_ID}/subscribed_apps") not in stub.calls
    # Nothing is subscribed yet, so the read-only poll reports that plainly.
    assert report["subscription"]["subscribed"] is True  # the stub lists our app
    assert report["ok"] is True


# -- config -----------------------------------------------------------------


def test_graph_version_and_base_url_come_from_config(monkeypatch):
    monkeypatch.setenv("META_GRAPH_VERSION", "v99.1")
    report, stub = report_from()
    assert report["graph_version"] == "v99.1"
    assert stub.calls[0][1] == f"/v99.1/{WABA_ID}/subscribed_apps"

    monkeypatch.setenv("META_GRAPH_VERSION", "https://evil.test/v1")
    assert meta_graph_setup.graph_version() == meta_graph_setup.GRAPH_DEFAULT_VERSION

    monkeypatch.setenv("META_GRAPH_BASE_URL", "https://graph-proxy.example.test/")
    assert meta_graph_setup.graph_base_url() == "https://graph-proxy.example.test"
    monkeypatch.setenv("META_GRAPH_BASE_URL", "file:///etc/passwd")
    assert meta_graph_setup.graph_base_url() == meta_graph_setup.GRAPH_BASE_DEFAULT


def test_redaction_covers_token_and_appsecret_proof():
    text = (
        f"GET https://graph.facebook.com/v21.0/x?access_token={ACCESS_TOKEN}"
        f"&appsecret_proof=deadbeef Authorization: Bearer {ACCESS_TOKEN}"
    )
    redacted = meta_graph_setup.redact_secrets(text, ACCESS_TOKEN)
    assert ACCESS_TOKEN not in redacted
    assert "deadbeef" not in redacted
    assert "[redacted]" in redacted


def test_redaction_masks_eag_token_even_without_explicit_token_argument():
    token = "EAG" + "modern-secret-value-" * 8
    text = f"Meta rejected value {token} in the request"
    redacted = meta_graph_setup.redact_secrets(text)
    assert token not in redacted
    assert "EAG" not in redacted
    assert "[redacted]" in redacted


# -- HTTP surface -----------------------------------------------------------


def _client(monkeypatch, *, role: str = "owner"):
    import src.unified_server_meta_routes as routes

    monkeypatch.setattr(
        routes,
        "_owner",
        lambda request: SimpleNamespace(tenant_id=TENANT_ID, user_id="operator", role=role),
    )
    monkeypatch.setattr(
        routes,
        "_actor",
        lambda request: SimpleNamespace(tenant_id=TENANT_ID, user_id="operator", role=role),
    )
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app), routes


def _bind(monkeypatch, routes, *, entry=None):
    monkeypatch.setattr(
        routes.meta_channel,
        "byo_metadata",
        lambda tenant_id: {
            "app_id": APP_ID,
            "waba_id": WABA_ID,
            "phone_number_id": PHONE_ID,
            "verify_token": None,
            "source": "byo",
            "mode": "standard",
        },
    )
    monkeypatch.setattr(
        routes.meta_channel,
        "channel_credentials",
        lambda tenant_id: (WABA_ID, PHONE_ID, ACCESS_TOKEN),
    )
    token_row = entry if entry is not None else {
        "token": VERIFY_TOKEN,
        "created_at": "2026-01-01T00:00:00Z",
        "rotated_at": None,
    }
    monkeypatch.setattr(routes.meta_webhook_tokens, "provision", lambda tenant_id: token_row)
    monkeypatch.setattr(routes.meta_webhook_tokens, "current", lambda tenant_id: token_row)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://voice.example.test")
    monkeypatch.setenv("META_APP_SECRET", "app-secret")


def test_verify_endpoint_returns_the_structured_report(monkeypatch):
    client, routes = _client(monkeypatch)
    _bind(monkeypatch, routes)
    stub = StubGraph(ok_payload)
    monkeypatch.setattr(routes, "_graph_transport", lambda: stub.transport())

    response = client.post("/api/integrations/meta/verify")

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert body["webhook_ready"] is True
    assert body["subscription"]["state"] == "ok"
    assert body["phone_number"]["quality_rating"] == "GREEN"
    assert body["webhook"] == {
        "callback_url": "https://voice.example.test/api/meta/webhook",
        "verify_token": VERIFY_TOKEN,
        "verify_token_provisioned": True,
        "env_fallback_configured": False,
        "app_secret_configured": True,
        "origin_configured": True,
        "ready": True,
    }
    assert response.headers["cache-control"] == "no-store"
    assert ("POST", f"{SCOPE}/{WABA_ID}/subscribed_apps") in stub.calls
    assert ACCESS_TOKEN not in response.text


def test_graph_status_endpoint_is_read_only(monkeypatch):
    client, routes = _client(monkeypatch)
    _bind(monkeypatch, routes)
    stub = StubGraph(ok_payload)
    monkeypatch.setattr(routes, "_graph_transport", lambda: stub.transport())

    response = client.get("/api/integrations/meta/graph-status")

    assert response.status_code == 200
    body = response.json()
    assert body["subscription"]["state"] == "ok"
    assert body["webhook"]["verify_token"] == VERIFY_TOKEN
    assert all(method == "GET" for method, _ in stub.calls)
    assert ACCESS_TOKEN not in response.text


def test_graph_status_without_a_provisioned_token_does_not_create_one(monkeypatch):
    client, routes = _client(monkeypatch)
    _bind(monkeypatch, routes, entry=None)
    monkeypatch.setattr(routes.meta_webhook_tokens, "current", lambda tenant_id: None)
    stub = StubGraph(ok_payload)
    monkeypatch.setattr(routes, "_graph_transport", lambda: stub.transport())
    monkeypatch.delenv("META_WEBHOOK_VERIFY_TOKEN", raising=False)

    body = client.get("/api/integrations/meta/graph-status").json()
    assert body["webhook"]["verify_token"] is None
    assert body["webhook"]["verify_token_provisioned"] is False
    assert body["webhook"]["ready"] is False
    assert body["webhook_ready"] is False


def test_verify_endpoint_reports_mapped_error_and_no_token_in_logs(monkeypatch, caplog):
    client, routes = _client(monkeypatch)
    _bind(monkeypatch, routes)

    def expired(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json=graph_error(190, "Session has expired"))

    monkeypatch.setattr(routes, "_graph_transport", lambda: StubGraph(expired).transport())
    caplog.set_level(logging.DEBUG, logger="src.meta_graph_setup")

    response = client.post("/api/integrations/meta/verify")

    assert response.status_code == 200
    body = response.json()
    assert body["subscription"]["error"]["kind"] == "token_expired"
    assert body["ready"] is False
    assert ACCESS_TOKEN not in response.text
    assert ACCESS_TOKEN not in caplog.text
    assert "Bearer " not in caplog.text


def test_verify_endpoint_reports_a_wrong_shaped_value_without_echoing_it(monkeypatch, caplog):
    client, routes = _client(monkeypatch)
    _bind(monkeypatch, routes)
    wrong_value = "not-a-token-" * 3
    monkeypatch.setattr(
        routes.meta_channel,
        "channel_credentials",
        lambda tenant_id: (WABA_ID, PHONE_ID, wrong_value),
    )
    stub = StubGraph(ok_payload)
    monkeypatch.setattr(routes, "_graph_transport", lambda: stub.transport())
    caplog.set_level(logging.DEBUG, logger="src.meta_graph_setup")

    response = client.post("/api/integrations/meta/verify")

    body = response.json()
    assert response.status_code == 200
    assert body["subscription"]["error"]["kind"] == "invalid_token_format"
    assert body["ready"] is False
    assert stub.requests == []  # the shape check never spends a round trip
    assert wrong_value not in response.text
    assert wrong_value not in caplog.text
    assert "Bearer " not in caplog.text


def test_both_endpoints_require_authentication(monkeypatch):
    import src.unified_server_meta_routes as routes

    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    assert client.post("/api/integrations/meta/verify").status_code == 401
    assert client.get("/api/integrations/meta/graph-status").status_code == 401


def test_verify_endpoint_404_without_binding(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(routes.meta_channel, "byo_metadata", lambda tenant_id: None)
    assert client.post("/api/integrations/meta/verify").status_code == 404
    assert client.get("/api/integrations/meta/graph-status").status_code == 404


def test_staff_actor_is_rejected(monkeypatch):
    client, routes = _client(monkeypatch, role="staff")

    def owner_only(request):
        from fastapi import HTTPException

        raise HTTPException(403, "owner access required")

    monkeypatch.setattr(routes, "_owner", owner_only)
    assert client.post("/api/integrations/meta/verify").status_code == 403


# -- end-to-end proof against a local stub Graph server ---------------------


class _StubMetaGraph(BaseHTTPRequestHandler):
    """Tiny stand-in for graph.facebook.com; records method, path and status."""

    routes: dict[tuple[str, str], tuple[int, dict]] = {}
    seen: list[tuple[str, str, str, int]] = []

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._respond()

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._respond()

    def _respond(self) -> None:
        split = urlsplit(self.path)
        status, payload = self.routes.get(
            (self.command, split.path),
            (404, {"error": {"code": 100, "message": f"no stub for {self.path}"}}),
        )
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        auth = self.headers.get("Authorization", "")
        scheme = auth.split(" ")[0] if auth else ""
        self.seen.append((self.command, split.path, scheme, status))

    def log_message(self, *args) -> None:  # keep the test output clean
        return


def test_end_to_end_against_local_stub_graph_server(monkeypatch):
    _StubMetaGraph.routes = {
        ("POST", f"{SCOPE}/{WABA_ID}/subscribed_apps"): (200, {"success": True}),
        ("GET", f"{SCOPE}/{WABA_ID}/subscribed_apps"): (
            200,
            {"data": [{"whatsapp_business_api_data": {"id": APP_ID, "name": "Demo"}}]},
        ),
        ("GET", f"{SCOPE}/{WABA_ID}/phone_numbers"): (
            200,
            {
                "data": [
                    {
                        "id": PHONE_ID,
                        "display_phone_number": "+62 812 0000 1111",
                        "verified_name": "Demo",
                        "quality_rating": "GREEN",
                        "status": "CONNECTED",
                    }
                ]
            },
        ),
        ("GET", f"{SCOPE}/{PHONE_ID}"): (
            200,
            {
                "display_phone_number": "+62 812 0000 1111",
                "verified_name": "Demo",
                "quality_rating": "GREEN",
                "code_verification_status": "VERIFIED",
            },
        ),
    }
    _StubMetaGraph.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StubMetaGraph)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        monkeypatch.setenv("META_GRAPH_BASE_URL", f"http://{host}:{port}")
        monkeypatch.setenv("META_GRAPH_VERSION", GRAPH_VERSION)
        # Never route the loopback stub through an operator proxy.
        for variable in (
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "ALL_PROXY",
            "http_proxy",
            "https_proxy",
            "all_proxy",
        ):
            monkeypatch.delenv(variable, raising=False)

        client, routes_mod = _client(monkeypatch)
        _bind(monkeypatch, routes_mod)
        response = client.post("/api/integrations/meta/verify")
        body = response.json()

        assert response.status_code == 200
        assert body["ready"] is True
        assert body["subscription"]["subscribed"] is True
        assert body["phone_number"]["status"] == "CONNECTED"

        print("stub Graph server received:")
        for method, path, scheme, status in _StubMetaGraph.seen:
            print(f"  {method} {path} -> {status} (Authorization: {scheme} [redacted])")
        print("report webhook:", {
            key: ("[redacted]" if key == "verify_token" else value)
            for key, value in body["webhook"].items()
        })
        assert ACCESS_TOKEN not in response.text
        assert len(_StubMetaGraph.seen) == 4
        # The token went in the header, never the URL, and never came back.
        assert all(scheme == "Bearer" for _, _, scheme, _ in _StubMetaGraph.seen)
        assert all(ACCESS_TOKEN not in path for _, path, _, _ in _StubMetaGraph.seen)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

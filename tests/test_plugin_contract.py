"""Test kontrak plugin Fase 0 Step 2 (Task 0.2.5).

Enam skenario wajib: signature valid, signature salah ditolak, timestamp basi
ditolak, URL privat/SSRF ditolak, timeout → ``fallback: capture_only``,
``X-VoiceNow-Request-Id`` benar-benar terkirim. Ditambah passthrough error
domain, validasi manifest, dan registry env tanpa membocorkan secret.
"""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import ValidationError

from src.plugins.client import PluginClient
from src.plugins.manifest import PluginAuthSpec, PluginManifest, PluginToolSpec
from src.plugins.registry import PluginRegistry, env_key
from src.plugins.signing import resolve_public, sign_payload, url_is_allowed, verify_payload

SECRET = "plugin-secret"
NOW = 1_700_000_000


def _manifest(name: str = "booking", auth_type: str = "hmac") -> PluginManifest:
    return PluginManifest(
        name=name,
        display_name="Booking",
        version="1.0.0",
        tools=[
            PluginToolSpec(
                name="booking_prepare",
                description="Siapkan booking",
                timeout_s=3.0,
            )
        ],
        auth=PluginAuthSpec(type=auth_type, secret_env="PLUGIN_BOOKING_SECRET"),
    )


def _resolver(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


def _make_client(
    handler,
    *,
    base_url: str = "https://plugin.example.com",
    secret: str = SECRET,
    resolver=_resolver,
    manifest: PluginManifest | None = None,
) -> tuple[PluginClient, httpx.Client]:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = PluginClient(
        manifest or _manifest(),
        base_url=base_url,
        secret=secret,
        http_client=http,
        resolver=resolver,
        clock=lambda: NOW,
    )
    return client, http


# ---------------------------------------------------------------------------
# HMAC
# ---------------------------------------------------------------------------


def test_signature_valid_accepts_fresh_payload():
    body = b'{"pesan":"halo dunia"}'
    timestamp = str(NOW)
    signature = sign_payload(SECRET, timestamp, body)
    assert verify_payload(SECRET, timestamp, body, signature, now=NOW)
    # Tepat 300 detik masih diterima; 301 detik ditolak.
    assert verify_payload(SECRET, timestamp, body, signature, now=NOW + 300)
    assert not verify_payload(SECRET, timestamp, body, signature, now=NOW + 301)


def test_signature_rejected_when_wrong_or_tampered():
    body = b'{"tool":"booking_prepare"}'
    timestamp = str(NOW)
    signature = sign_payload(SECRET, timestamp, body)
    assert not verify_payload("secret-lain", timestamp, body, signature, now=NOW)
    assert not verify_payload(SECRET, timestamp, body + b" ", signature, now=NOW)
    assert not verify_payload(SECRET, timestamp, body, "deadbeef", now=NOW)
    assert not verify_payload(SECRET, "bukan-angka", body, signature, now=NOW)


def test_stale_timestamp_rejected():
    body = b"{}"
    old = str(NOW - 301)
    assert not verify_payload(SECRET, old, body, sign_payload(SECRET, old, body), now=NOW)
    future = str(NOW + 301)
    assert not verify_payload(SECRET, future, body, sign_payload(SECRET, future, body), now=NOW)


# ---------------------------------------------------------------------------
# Klien: header, SSRF, timeout, upstream
# ---------------------------------------------------------------------------


def test_client_sends_signed_headers_and_request_id():
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = dict(request.headers)
        captured["body"] = request.content
        captured["url"] = str(request.url)
        headers = captured["headers"]
        assert verify_payload(
            SECRET,
            headers["x-voicenow-timestamp"],
            request.content,
            headers["x-voicenow-signature"],
            now=NOW,
        )
        return httpx.Response(200, json={"ok": True, "result": {"slot": "tersedia"}})

    client, http = _make_client(handler)
    try:
        result = client.call(
            "booking_prepare",
            {"party_size": 2},
            tenant_id="tenant-1",
            context={"channel": "whatsapp"},
            request_id="req-123",
        )
    finally:
        http.close()

    assert result == {"ok": True, "result": {"slot": "tersedia"}}
    headers = captured["headers"]
    assert headers["x-voicenow-request-id"] == "req-123"
    assert headers["x-voicenow-plugin"] == "booking"
    assert headers["x-voicenow-tool"] == "booking_prepare"
    assert headers["x-voicenow-tenant-id"] == "tenant-1"
    assert headers["x-voicenow-timestamp"] == str(NOW)
    assert headers["x-voicenow-signature"]
    assert captured["url"] == "https://plugin.example.com/tools/booking_prepare"
    assert json.loads(captured["body"]) == {
        "tool": "booking_prepare",
        "arguments": {"party_size": 2},
        "context": {"channel": "whatsapp"},
    }


def test_ssrf_private_resolution_blocked_without_http_call():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"ok": True})

    client, http = _make_client(
        handler,
        base_url="https://internal.example.com",
        resolver=lambda _host, _port: ["10.0.0.5"],
    )
    try:
        result = client.call("booking_prepare", {}, tenant_id="tenant-1")
    finally:
        http.close()

    assert result == {"ok": False, "fallback": "capture_only", "reason": "ssrf_blocked"}
    assert calls == []


def test_ssrf_non_https_blocked():
    client, http = _make_client(
        lambda request: httpx.Response(200, json={"ok": True}),
        base_url="http://plugin.example.com",
    )
    try:
        result = client.call("booking_prepare", {}, tenant_id="tenant-1")
    finally:
        http.close()
    assert result["fallback"] == "capture_only"
    assert result["reason"] == "ssrf_blocked"
    assert url_is_allowed("http://plugin.example.com")[0] is False
    assert resolve_public("https://internal.example", resolver=lambda _h, _p: ["127.0.0.1"])[0] is False


def test_timeout_returns_capture_only_fallback():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("plugin lambat", request=request)

    client, http = _make_client(handler)
    try:
        result = client.call("booking_prepare", {}, tenant_id="tenant-1")
    finally:
        http.close()

    assert result == {"ok": False, "fallback": "capture_only", "reason": "timeout"}


@pytest.mark.parametrize("status", [401, 403, 429, 503])
def test_upstream_error_returns_capture_only_fallback(status):
    client, http = _make_client(lambda request: httpx.Response(status, text="boom"))
    try:
        result = client.call("booking_prepare", {}, tenant_id="tenant-1")
    finally:
        http.close()

    assert result == {
        "ok": False,
        "fallback": "capture_only",
        "reason": f"upstream_{status}",
    }


def test_plugin_domain_error_passthrough_without_fallback():
    client, http = _make_client(
        lambda request: httpx.Response(
            200, json={"ok": False, "error": {"code": "slot_unavailable", "message": "penuh"}}
        )
    )
    try:
        result = client.call("booking_prepare", {}, tenant_id="tenant-1")
    finally:
        http.close()

    assert result == {"ok": False, "error": {"code": "slot_unavailable", "message": "penuh"}}
    assert "fallback" not in result


def test_client_requires_secret_and_known_tool():
    client, http = _make_client(lambda request: httpx.Response(200, json={"ok": True}), secret="")
    try:
        missing_secret = client.call("booking_prepare", {}, tenant_id="tenant-1")
        known_manifest_tool = _manifest()
        assert known_manifest_tool.tool("booking_prepare") is not None
        unknown = PluginClient(
            known_manifest_tool,
            base_url="https://plugin.example.com",
            secret=SECRET,
            http_client=http,
            resolver=_resolver,
        ).call("tidak_ada", {}, tenant_id="tenant-1")
    finally:
        http.close()

    assert missing_secret["fallback"] == "capture_only"
    assert missing_secret["reason"] == "plugin_secret_missing"
    assert unknown["error"]["code"] == "unknown_tool"


# ---------------------------------------------------------------------------
# Manifest + registry
# ---------------------------------------------------------------------------


def test_manifest_rejects_duplicate_tools_and_bad_names():
    with pytest.raises(ValidationError):
        PluginManifest(
            name="booking",
            display_name="Booking",
            version="1.0.0",
            tools=[
                PluginToolSpec(name="dup_tool", description="a"),
                PluginToolSpec(name="dup_tool", description="b"),
            ],
        )
    with pytest.raises(ValidationError):
        PluginToolSpec(name="X", description="huruf besar tidak sah")
    with pytest.raises(ValidationError):
        PluginManifest(name="Booking", display_name="B", version="1.0.0", tools=[])


def test_registry_resolves_env_and_hides_secrets():
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = dict(request.headers)
        return httpx.Response(200, json={"ok": True, "result": {"ok": 1}})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    registry = PluginRegistry(
        environ={
            "PLUGINS_ENABLED": "booking",
            "PLUGIN_BOOKING_URL": "https://plugin.example.com",
            "PLUGIN_BOOKING_SECRET": SECRET,
        },
        http_client=http,
        resolver=_resolver,
        clock=lambda: NOW,
    )
    registry.register(_manifest())
    try:
        assert registry.enabled_names == ("booking",)
        assert registry.is_enabled("booking") is True
        assert registry.client("booking") is not None
        assert registry.tool_specs()["booking"][0].name == "booking_prepare"
        status_dump = json.dumps(registry.status())
        assert SECRET not in status_dump
        assert "plugin.example.com" not in status_dump
        assert registry.call("booking", "booking_prepare", {}, tenant_id="tenant-1") == {
            "ok": True,
            "result": {"ok": 1},
        }
        assert captured["headers"]["x-voicenow-request-id"]
    finally:
        http.close()


def test_registry_degrades_by_reason():
    assert env_key("sales-engine") == "SALES_ENGINE"

    disabled = PluginRegistry(environ={})
    assert disabled.call("booking", "booking_prepare", tenant_id="t1") == {
        "ok": False,
        "fallback": "capture_only",
        "reason": "plugin_not_enabled",
    }

    unregistered = PluginRegistry(environ={"PLUGINS_ENABLED": "booking"})
    assert unregistered.call("booking", "booking_prepare", tenant_id="t1")["reason"] == (
        "plugin_unregistered"
    )

    unconfigured = PluginRegistry(environ={"PLUGINS_ENABLED": "booking"})
    unconfigured.register(_manifest())
    assert unconfigured.call("booking", "booking_prepare", tenant_id="t1")["reason"] == (
        "plugin_unconfigured"
    )

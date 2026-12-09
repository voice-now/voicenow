"""Per-tenant WhatsApp webhook verify tokens + the GET handshake.

No database, network or Meta call: ``meta_channel.query`` (the only transport
used by :mod:`src.meta_webhook_tokens`) is patched at its module boundary, and
the handshake routes monkeypatch the token resolver.
"""

from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from src import meta_channel, meta_webhook_tokens

TENANT_ID = "11111111-1111-1111-1111-111111111111"
ENV_TOKEN = "operator-env-token-0123456789"
TENANT_TOKEN = "tenant-token_abcdefghijklmnopqrstuvwxyz012345"
HEX_LITERAL = re.compile(r"convert_from\(decode\('([0-9a-f]+)','hex'\),'UTF8'\)")


def _row(token: str = TENANT_TOKEN) -> str:
    return json.dumps(
        {
            "token": token,
            "created_at": "2026-12-09T10:00:00+00:00",
            "rotated_at": "2026-12-09T10:00:00+00:00",
        }
    )


# -- token generation -------------------------------------------------------


def test_new_verify_token_is_url_safe_and_unique():
    tokens = {meta_webhook_tokens.new_verify_token() for _ in range(200)}
    assert len(tokens) == 200
    for token in tokens:
        assert meta_webhook_tokens.valid_token_shape(token)
        assert re.fullmatch(r"[A-Za-z0-9_-]{32}", token)


def test_valid_token_shape_rejects_unsafe_values():
    assert not meta_webhook_tokens.valid_token_shape("")
    assert not meta_webhook_tokens.valid_token_shape("spaces are not safe")
    assert not meta_webhook_tokens.valid_token_shape("short")
    assert not meta_webhook_tokens.valid_token_shape("x" * 129)


def test_provision_generates_a_token_once(monkeypatch):
    calls: list[str] = []

    def fake_query(sql: str) -> str:
        calls.append(sql)
        if "INSERT INTO public.meta_webhook_tokens" in sql:
            return _row()
        return ""  # no row yet

    monkeypatch.setattr(meta_channel, "query", fake_query)
    entry = meta_webhook_tokens.provision(TENANT_ID)

    assert entry["token"] == TENANT_TOKEN
    insert = next(sql for sql in calls if "INSERT" in sql)
    assert TENANT_ID in insert
    encoded = HEX_LITERAL.search(insert)
    assert encoded, "the generated token must be passed as a hex literal"
    generated = bytes.fromhex(encoded.group(1)).decode()
    assert meta_webhook_tokens.valid_token_shape(generated)


def test_provision_returns_the_stored_token_without_inserting(monkeypatch):
    calls: list[str] = []

    def fake_query(sql: str) -> str:
        calls.append(sql)
        return _row()

    monkeypatch.setattr(meta_channel, "query", fake_query)
    entry = meta_webhook_tokens.provision(TENANT_ID)
    assert entry["token"] == TENANT_TOKEN
    assert not any("INSERT" in sql for sql in calls)


def test_rotate_replaces_the_token_and_bumps_rotated_at(monkeypatch):
    calls: list[str] = []

    def fake_query(sql: str) -> str:
        calls.append(sql)
        if "INSERT INTO public.meta_webhook_tokens" in sql:
            return _row("rotated-token_abcdefghijklmnopqrstuvwxyz")
        return ""

    monkeypatch.setattr(meta_channel, "query", fake_query)
    entry = meta_webhook_tokens.rotate(TENANT_ID)

    assert entry["token"] == "rotated-token_abcdefghijklmnopqrstuvwxyz"
    upsert = "\n".join(calls)
    assert "ON CONFLICT (tenant_id) DO UPDATE" in upsert
    assert "rotated_at=now()" in upsert


def test_tenant_for_token_resolves_the_stored_value(monkeypatch):
    calls: list[str] = []

    def fake_query(sql: str) -> str:
        calls.append(sql)
        return TENANT_ID

    monkeypatch.setattr(meta_channel, "query", fake_query)
    assert meta_webhook_tokens.tenant_for_token(TENANT_TOKEN) == TENANT_ID
    assert meta_channel.literal(TENANT_TOKEN) in calls[0]


def test_tenant_for_token_ignores_unsafe_shapes_without_a_query(monkeypatch):
    def explode(sql: str) -> str:
        raise AssertionError(f"unexpected query: {sql}")

    monkeypatch.setattr(meta_channel, "query", explode)
    assert meta_webhook_tokens.tenant_for_token("bad token") is None
    assert meta_webhook_tokens.tenant_for_token("") is None


def test_tenant_for_token_returns_none_for_unknown_token(monkeypatch):
    monkeypatch.setattr(meta_channel, "query", lambda sql: "")
    assert meta_webhook_tokens.tenant_for_token(TENANT_TOKEN) is None


# -- GET handshake ----------------------------------------------------------


def _client(monkeypatch, *, role: str = "owner"):
    import src.unified_server_meta_routes as routes

    monkeypatch.setattr(
        routes,
        "_owner",
        lambda request: SimpleNamespace(tenant_id=TENANT_ID, user_id="operator", role=role),
    )
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app), routes


def test_handshake_accepts_the_tenant_token(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.delenv("META_WEBHOOK_VERIFY_TOKEN", raising=False)
    seen: list[str] = []

    def resolve(token: str) -> str:
        seen.append(token)
        return TENANT_ID

    monkeypatch.setattr(routes.meta_webhook_tokens, "tenant_for_token", resolve)
    response = client.get(
        "/api/meta/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": TENANT_TOKEN, "hub.challenge": "xyz"},
    )
    assert response.status_code == 200
    assert response.text == "xyz"
    assert seen == [TENANT_TOKEN]


def test_handshake_still_accepts_the_env_token(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setenv("META_WEBHOOK_VERIFY_TOKEN", ENV_TOKEN)

    def explode(token: str) -> str:
        raise AssertionError("the env token must be checked before the database")

    monkeypatch.setattr(routes.meta_webhook_tokens, "tenant_for_token", explode)
    response = client.get(
        "/api/meta/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": ENV_TOKEN, "hub.challenge": "ok"},
    )
    assert response.status_code == 200
    assert response.text == "ok"


def test_handshake_rejects_a_wrong_token(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setenv("META_WEBHOOK_VERIFY_TOKEN", ENV_TOKEN)
    monkeypatch.setattr(routes.meta_webhook_tokens, "tenant_for_token", lambda token: None)
    response = client.get(
        "/api/meta/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "xyz"},
    )
    assert response.status_code == 403


def test_handshake_rejects_a_missing_token_or_wrong_mode(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(routes.meta_webhook_tokens, "tenant_for_token", lambda token: TENANT_ID)
    assert client.get("/api/meta/webhook", params={"hub.mode": "subscribe"}).status_code == 403
    response = client.get(
        "/api/meta/webhook",
        params={"hub.mode": "unsubscribe", "hub.verify_token": TENANT_TOKEN, "hub.challenge": "x"},
    )
    assert response.status_code == 403


def test_handshake_does_not_accept_a_token_when_the_store_is_down(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.delenv("META_WEBHOOK_VERIFY_TOKEN", raising=False)

    def unavailable(token: str) -> str:
        raise HTTPException(503, "official channel store unavailable")

    monkeypatch.setattr(routes.meta_webhook_tokens, "tenant_for_token", unavailable)
    response = client.get(
        "/api/meta/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": TENANT_TOKEN, "hub.challenge": "x"},
    )
    assert response.status_code == 403


# -- owner-only token endpoints --------------------------------------------


def test_webhook_token_endpoint_returns_copyable_values(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://voice.example.test")
    monkeypatch.setenv("META_APP_SECRET", "app-secret")
    monkeypatch.setattr(
        routes.meta_webhook_tokens,
        "provision",
        lambda tenant_id: {"token": TENANT_TOKEN, "created_at": "c", "rotated_at": "r"},
    )
    response = client.get("/api/integrations/meta/webhook-token")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["callback_url"] == "https://voice.example.test/api/meta/webhook"
    assert body["verify_token"] == TENANT_TOKEN
    assert body["origin_configured"] is True
    assert body["app_secret_configured"] is True
    assert body["rotated"] is False


def test_webhook_token_endpoint_uses_the_request_origin_when_unconfigured(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("APP_BASE_URL", raising=False)
    monkeypatch.delenv("NEXT_PUBLIC_APP_URL", raising=False)
    monkeypatch.setattr(
        routes.meta_webhook_tokens,
        "provision",
        lambda tenant_id: {"token": TENANT_TOKEN, "created_at": "c", "rotated_at": "r"},
    )
    body = client.get("http://dash.example.test/api/integrations/meta/webhook-token").json()
    assert body["callback_url"] == "http://dash.example.test/api/meta/webhook"
    assert body["origin_configured"] is False


def test_rotate_endpoint_returns_the_new_token(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(
        routes.meta_webhook_tokens,
        "rotate",
        lambda tenant_id: {"token": "rotated_abcdefghijklmnop", "created_at": "c", "rotated_at": "r"},
    )
    response = client.post("/api/integrations/meta/webhook-token/rotate")
    assert response.status_code == 200
    assert response.json()["verify_token"] == "rotated_abcdefghijklmnop"
    assert response.json()["rotated"] is True


def test_webhook_token_endpoints_require_an_owner(monkeypatch):
    import src.unified_server_meta_routes as routes

    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    monkeypatch.setattr(
        routes,
        "_actor",
        lambda request: SimpleNamespace(tenant_id=TENANT_ID, user_id="staff", role="staff"),
    )
    assert client.get("/api/integrations/meta/webhook-token").status_code == 403
    assert client.post("/api/integrations/meta/webhook-token/rotate").status_code == 403


def test_webhook_token_endpoints_require_authentication():
    import src.unified_server_meta_routes as routes

    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    assert client.get("/api/integrations/meta/webhook-token").status_code == 401
    assert client.post("/api/integrations/meta/webhook-token/rotate").status_code == 401

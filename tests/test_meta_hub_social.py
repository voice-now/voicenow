"""Managed Cloud Social (Meta Hub) bind, handoff, lifecycle and webhooks.

The Hub's wire layouts (``vnh1`` handoff, ``vna1`` action token, encrypted
credentials envelope, social webhook projection) are re-implemented inline as
oracles so drift in either repository fails the suite. No real network calls
are made and no plaintext provider token is ever persisted.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
import httpx
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from src import (
    inbox_wa,
    meta_channel,
    meta_hub,
    meta_runtime,
    meta_social_channel,
    meta_voice,
    unified_server_meta_routes as routes,
)
from src.channels import gate, meta_social
from src.contracts.d24 import UsageState
from src.meta_runtime_parts.contracts import EventOutcome

TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "22222222-2222-2222-2222-222222222222"
OWNER_ID = "99999999-9999-9999-9999-999999999999"
HUB_URL = "https://hub.example.test"
WORKSPACE_ORIGIN = "https://workspace.example.test"
HUB_SECRET = "hub-shared-secret-0123456789abcdef"
PAGE = "123456789012345"
IG = "17841400000000000"
PSID = "987654321098765"
IGSID = "17841499999999999"
SECRET = "0123456789abcdef0123456789abcdef"
# Meta tokens are >100 chars and EA[A-Z]-shaped.
TOKEN = "EAG" + "a" * 150
TOKEN_REFRESHED = "EAG" + "b" * 150
EXPIRY = "2027-02-12T00:00:00Z"
SCOPES = [
    "pages_messaging",
    "pages_manage_metadata",
    "pages_show_list",
]

_OPTIONAL_ENV = (
    "META_APP_SECRET",
    "META_WEBHOOK_VERIFY_TOKEN",
    "PUBLIC_BASE_URL",
    "APP_BASE_URL",
    "NEXT_PUBLIC_APP_URL",
    "META_HUB_WORKSPACE_ID",
    "META_HUB_WORKSPACE_ORIGIN",
    "META_HUB_DEFAULT_TENANT_ID",
    "WEBCHAT_TENANT_ID",
)


def _b64raw(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _hub_style_credentials(document: dict, *, secret: str = HUB_SECRET) -> str:
    digest = hashlib.sha256(b"voicenow-hub-bind:v1:" + secret.encode("utf-8")).digest()
    cipher = Fernet(base64.urlsafe_b64encode(digest))
    return cipher.encrypt(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")


def _hub_style_handoff_token(
    *,
    workspace_id: str = TENANT,
    workspace_origin: str = WORKSPACE_ORIGIN,
    mode: str = "social",
    nonce: str = "n" * 24,
    issued_at: int,
    expires_at: int,
    secret: str = HUB_SECRET,
) -> str:
    claims = {
        "workspace_id": workspace_id,
        "workspace_origin": workspace_origin,
        "mode": mode,
        "nonce": nonce,
        "iat": int(issued_at),
        "exp": int(expires_at),
    }
    payload = _b64raw(json.dumps(claims, sort_keys=True, separators=(",", ":")).encode())
    signature = _b64raw(
        hmac.new(secret.encode(), f"vnh1.{payload}".encode(), hashlib.sha256).digest()
    )
    return f"vnh1.{payload}.{signature}"


def _hub_style_action_token(
    *,
    workspace_id: str = TENANT,
    workspace_origin: str = WORKSPACE_ORIGIN,
    action: str = "status",
    nonce: str = "n" * 24,
    issued_at: int,
    expires_at: int,
    channel: str | None = None,
    asset_id: str | None = None,
    secret: str = HUB_SECRET,
) -> str:
    """``voicenow-meta-hub``'s ``crypto.mint_action_token`` (vna1)."""
    claims: dict = {
        "workspace_id": workspace_id,
        "workspace_origin": workspace_origin,
        "action": action,
        "nonce": nonce,
        "iat": int(issued_at),
        "exp": int(expires_at),
    }
    if channel is not None:
        claims["channel"] = channel
    if asset_id is not None:
        claims["asset_id"] = asset_id
    payload = _b64raw(json.dumps(claims, sort_keys=True, separators=(",", ":")).encode())
    signature = _b64raw(
        hmac.new(secret.encode(), f"vna1.{payload}".encode(), hashlib.sha256).digest()
    )
    return f"vna1.{payload}.{signature}"


def _client(monkeypatch, *, role: str = "owner"):
    monkeypatch.setattr(
        routes,
        "_owner",
        lambda request: SimpleNamespace(
            tenant_id=TENANT, user_id=OWNER_ID, role=role
        ),
    )
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


@pytest.fixture()
def hub_env(monkeypatch):
    monkeypatch.setenv("META_HUB_URL", HUB_URL)
    monkeypatch.setenv("META_HUB_SHARED_SECRET", HUB_SECRET)
    for name in _OPTIONAL_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("META_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())


def _social_document(
    channel: str,
    *,
    asset_id: str,
    parent_asset_id: str | None,
    token: str = TOKEN,
    overrides: dict | None = None,
) -> dict:
    document = {
        "access_token": token,
        "token_expires_at": EXPIRY,
        "channel": channel,
        "asset_id": asset_id,
        "token_kind": "page",
        "parent_asset_id": parent_asset_id,
        "onboarding_source": "tech_provider",
    }
    document.update(overrides or {})
    return document


def _social_bind_body(
    channel: str = "messenger",
    *,
    asset_id: str = PAGE,
    parent_asset_id: str | None = None,
    token: str = TOKEN,
    document_overrides: dict | None = None,
    **overrides,
) -> dict:
    """The exact envelope ``voicenow-meta-hub`` posts for a social route."""
    document = _social_document(
        channel,
        asset_id=asset_id,
        parent_asset_id=parent_asset_id,
        token=token,
        overrides=document_overrides,
    )
    body = {
        "workspace_id": TENANT,
        "channel": channel,
        "asset_id": asset_id,
        "waba_id": None,
        "phone_number_id": None,
        "display_phone_number": None,
        "mode": "social",
        "granted_scopes": list(SCOPES),
        "token_expires_at": EXPIRY,
        "credentials_key": "v1",
        "credentials": _hub_style_credentials(document),
        "issued_at": "2026-12-14T00:00:00Z",
        "nonce": "n" * 24,
        "parent_asset_id": parent_asset_id,
        "token_kind": "page",
        "onboarding_source": "tech_provider",
        "asset_name": "VoiceNow Test Page",
        "asset_handle": None,
    }
    body.update(overrides)
    if "token_expires_at" in overrides:
        document["token_expires_at"] = overrides["token_expires_at"]
        body["credentials"] = _hub_style_credentials(document)
    return body


def _post_bind(client, payload, *, secret: str = HUB_SECRET, header: str | None = None):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    return client.post(
        "/api/integrations/meta/hub-bind",
        content=raw,
        headers={
            "X-VoiceNow-Hub-Signature": header
            or meta_hub.hub_signature(secret, raw, timestamp=int(time.time()))
        },
    )


def _capture_store(monkeypatch):
    called: dict = {}
    calls: list[dict] = []

    def fake_save(tenant_id, **kwargs):
        calls.append(tenant_id)
        called.clear()
        called["tenant_id"] = tenant_id
        called.update(kwargs)
        return {"connected": True, "verified": True}

    monkeypatch.setattr(meta_social_channel, "save_hub_binding", fake_save)
    return called, calls


# ---------------------------------------------------------------------------
# Action token & handoff wire compatibility
# ---------------------------------------------------------------------------


def test_action_token_is_byte_for_byte_compatible_with_the_hub():
    issued_at = 1_800_000_000
    status = meta_hub.mint_action_token(
        HUB_SECRET,
        workspace_id=TENANT,
        workspace_origin=WORKSPACE_ORIGIN,
        action="status",
        nonce="n" * 24,
        now=issued_at,
        ttl=300,
    )
    assert status == _hub_style_action_token(
        issued_at=issued_at, expires_at=issued_at + 300
    )
    assert status.startswith("vna1.") and status.count(".") == 2
    disconnect = meta_hub.mint_action_token(
        HUB_SECRET,
        workspace_id=TENANT,
        workspace_origin=WORKSPACE_ORIGIN,
        action="disconnect",
        channel="instagram",
        asset_id=IG,
        nonce="n" * 24,
        now=issued_at,
        ttl=300,
    )
    assert disconnect == _hub_style_action_token(
        action="disconnect",
        channel="instagram",
        asset_id=IG,
        issued_at=issued_at,
        expires_at=issued_at + 300,
    )
    claims = meta_hub.verify_action_token(
        disconnect, HUB_SECRET, now=issued_at + 1
    )
    assert claims["action"] == "disconnect"
    assert claims["channel"] == "instagram"
    assert claims["asset_id"] == IG


def test_action_token_verifies_a_hub_minted_token_and_rejects_bad_ones():
    issued_at = 1_800_000_000
    hub_token = _hub_style_action_token(issued_at=issued_at, expires_at=issued_at + 300)
    assert meta_hub.verify_action_token(hub_token, HUB_SECRET, now=issued_at + 5)[
        "workspace_id"
    ] == TENANT
    with pytest.raises(meta_hub.HandoffTokenError) as exc:
        meta_hub.verify_action_token(
            hub_token, "another-secret-0123456789abcdef", now=issued_at + 5
        )
    assert exc.value.code == "invalid_signature"
    with pytest.raises(meta_hub.HandoffTokenError) as exc:
        meta_hub.verify_action_token(hub_token, HUB_SECRET, now=issued_at + 301)
    assert exc.value.code == "expired"
    with pytest.raises(ValueError):
        meta_hub.mint_action_token(
            HUB_SECRET,
            workspace_id=TENANT,
            workspace_origin=WORKSPACE_ORIGIN,
            action="status",
            channel="messenger",
        )
    with pytest.raises(ValueError):
        meta_hub.mint_action_token(
            HUB_SECRET,
            workspace_id=TENANT,
            workspace_origin=WORKSPACE_ORIGIN,
            action="disconnect",
            channel="instagram",
            asset_id="not-numeric",
        )
    with pytest.raises(ValueError):
        meta_hub.mint_action_token(
            HUB_SECRET,
            workspace_id=TENANT,
            workspace_origin=WORKSPACE_ORIGIN,
            action="disconnect",
            channel="telegram",
            asset_id=IG,
        )


def test_social_handoff_token_matches_hub_and_endpoint(hub_env, monkeypatch):
    client = _client(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", WORKSPACE_ORIGIN)
    response = client.get("/api/integrations/meta/hub-handoff?mode=social")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["configured"] is True
    assert body["mode"] == "social"
    url = urlsplit(body["url"])
    assert url.scheme == "https" and url.netloc == "hub.example.test"
    assert url.path == "/connect"
    token = parse_qs(url.query)["handoff"][0]
    claims = meta_hub.verify_handoff_token(token, HUB_SECRET)
    assert claims["mode"] == "social"
    assert claims["workspace_id"] == TENANT
    assert claims["workspace_origin"] == WORKSPACE_ORIGIN
    assert token == _hub_style_handoff_token(
        workspace_id=TENANT,
        workspace_origin=WORKSPACE_ORIGIN,
        mode="social",
        nonce=claims["nonce"],
        issued_at=claims["iat"],
        expires_at=claims["exp"],
    )
    assert HUB_SECRET not in response.text


def test_social_handoff_fails_closed_when_hub_unconfigured(monkeypatch):
    monkeypatch.delenv("META_HUB_URL", raising=False)
    monkeypatch.delenv("META_HUB_SHARED_SECRET", raising=False)
    client = _client(monkeypatch)
    assert (
        client.get("/api/integrations/meta/hub-handoff?mode=social").status_code
        == 409
    )
    # Existing WhatsApp handoff behaviour is unchanged (404).
    assert client.get("/api/integrations/meta/hub-handoff").status_code == 404


def test_social_handoff_remains_owner_only(hub_env, monkeypatch):
    client = _client(monkeypatch)

    def forbidden(request):
        raise HTTPException(status_code=403, detail="owner access required")

    monkeypatch.setattr(routes, "_owner", forbidden)
    assert (
        client.get("/api/integrations/meta/hub-handoff?mode=social").status_code
        == 403
    )


def test_social_action_request_posts_token_to_hub_social_endpoints(
    hub_env,
):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"workspace_id": TENANT, "routes": []})
        return httpx.Response(200, json={"disconnected": True})

    transport = httpx.MockTransport(handler)
    token = "vna1.test-token-never-logged"
    status, body = asyncio.run(
        meta_hub.social_action_request("status", token, transport=transport)
    )
    assert status == 200
    assert body["workspace_id"] == TENANT
    assert str(seen[0].url) == f"{HUB_URL}/api/integrations/social/status"
    assert json.loads(seen[0].content) == {"token": token}

    status, _body = asyncio.run(
        meta_hub.social_action_request("disconnect", token, transport=transport)
    )
    assert status == 200
    assert str(seen[1].url) == f"{HUB_URL}/api/integrations/social/disconnect"

    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(meta_hub.HubUnavailableError) as exc:
        asyncio.run(
            meta_hub.social_action_request(
                "status", token, transport=httpx.MockTransport(broken)
            )
        )
    assert token not in str(exc.value)


# ---------------------------------------------------------------------------
# POST /api/integrations/meta/hub-bind — Messenger & Instagram
# ---------------------------------------------------------------------------


def test_social_hub_bind_messenger_decrypts_and_persists(hub_env, monkeypatch):
    client = _client(monkeypatch)
    called, calls = _capture_store(monkeypatch)
    body = _social_bind_body("messenger", asset_id=PAGE)
    response = _post_bind(client, body)
    assert response.status_code == 200, response.text
    assert calls == [TENANT]
    assert called["channel"] == "messenger"
    assert called["asset_id"] == PAGE
    assert called["parent_asset_id"] is None
    assert called["access_token"] == TOKEN
    assert called["token_expires_at"] == EXPIRY
    assert called["granted_scopes"] == sorted(SCOPES)
    assert called["onboarding_source"] == "tech_provider"
    assert called["token_kind"] == "page"
    assert called["asset_name"] == "VoiceNow Test Page"
    assert called["asset_handle"] is None
    result = response.json()
    assert result["bound"] is True
    assert result["channel"] == "messenger"
    assert result["asset_id"] == PAGE
    assert TOKEN not in response.text
    assert body["credentials"] not in response.text
    assert HUB_SECRET not in response.text


def test_social_hub_bind_instagram_persists_parent_page(hub_env, monkeypatch):
    client = _client(monkeypatch)
    called, calls = _capture_store(monkeypatch)
    body = _social_bind_body(
        "instagram",
        asset_id=IG,
        parent_asset_id=PAGE,
        asset_name="VoiceNow Test IG",
        asset_handle="voicenow.test",
    )
    response = _post_bind(client, body)
    assert response.status_code == 200, response.text
    assert calls == [TENANT]
    assert called["channel"] == "instagram"
    assert called["asset_id"] == IG
    assert called["parent_asset_id"] == PAGE
    assert called["access_token"] == TOKEN
    assert called["asset_handle"] == "voicenow.test"
    result = response.json()
    assert result["channel"] == "instagram"
    assert result["parent_asset_id"] == PAGE
    assert TOKEN not in response.text
    assert body["credentials"] not in response.text


def test_social_hub_bind_rejects_bad_envelopes(hub_env, monkeypatch):
    client = _client(monkeypatch)
    _called, calls = _capture_store(monkeypatch)
    cases = [
        _social_bind_body(
            "instagram", asset_id=IG, parent_asset_id=None
        ),
        _social_bind_body(
            "instagram", asset_id=IG, parent_asset_id="not-numeric"
        ),
        _social_bind_body("messenger", asset_id="not-numeric"),
        _social_bind_body("messenger", token="EAAG-short"),
        _social_bind_body("messenger", token="deadbeef" * 20),
        _social_bind_body("messenger", onboarding_source="partner"),
        _social_bind_body("messenger", token_kind="user"),
        _social_bind_body("messenger", mode="standard"),
        _social_bind_body("messenger", granted_scopes="pages_messaging"),
        _social_bind_body("messenger", token_expires_at="not-a-date"),
        _social_bind_body(
            "messenger", parent_asset_id="999999999999999"
        ),
        _social_bind_body("messenger", document_overrides={"channel": "instagram"}),
        _social_bind_body("messenger", document_overrides={"asset_id": "999999999999999"}),
        _social_bind_body("messenger", document_overrides={"parent_asset_id": PAGE}),
        _social_bind_body("messenger", credentials=None, access_token=None),
    ]
    for body in cases:
        response = _post_bind(client, body)
        assert response.status_code in (400, 422), response.text
        assert TOKEN not in response.text
    assert calls == []


def test_social_hub_bind_fails_closed_on_signature_and_config(hub_env, monkeypatch):
    client = _client(monkeypatch)
    _called, calls = _capture_store(monkeypatch)
    body = _social_bind_body("messenger")
    assert _post_bind(client, body, secret="wrong-secret-0123456789abcdef").status_code == 403
    raw = json.dumps(body, separators=(",", ":")).encode()
    stale = meta_hub.hub_signature(
        HUB_SECRET, raw, timestamp=int(time.time()) - 301
    )
    assert _post_bind(client, body, header=stale).status_code == 403
    assert client.post("/api/integrations/meta/hub-bind", content=raw).status_code == 403
    monkeypatch.delenv("META_HUB_URL", raising=False)
    monkeypatch.delenv("META_HUB_SHARED_SECRET", raising=False)
    assert _post_bind(client, body).status_code == 403
    assert calls == []


def test_social_hub_bind_conflict_first_409_leaves_incumbent_intact(
    hub_env, monkeypatch
):
    client = _client(monkeypatch)
    captured: list[str] = []

    def fake_query(sql: str) -> str:
        captured.append(sql)
        if (
            "SELECT tenant_id FROM public.channel_bindings" in sql
            and "LIMIT 1" in sql
            and meta_channel.literal(PAGE) in sql
        ):
            return OTHER_TENANT
        raise AssertionError(f"unexpected mutation before conflict: {sql}")

    monkeypatch.setattr(meta_channel, "query", fake_query)
    response = _post_bind(client, _social_bind_body("messenger"))
    assert response.status_code == 409
    assert "already bound" in response.json()["detail"]
    assert TOKEN not in response.text
    assert all("INSERT INTO public.channel_bindings" not in sql for sql in captured)
    assert all("DELETE FROM public.channel_bindings" not in sql for sql in captured)


def test_social_hub_bind_same_tenant_reconnect_updates_token_expiry_metadata(
    hub_env, monkeypatch
):
    client = _client(monkeypatch)
    captured: list[str] = []

    def fake_query(sql: str) -> str:
        captured.append(sql)
        if "SELECT tenant_id FROM public.channel_bindings" in sql and "LIMIT 1" in sql:
            return TENANT
        if "INSERT INTO public.channel_bindings" in sql:
            return TENANT
        return ""

    monkeypatch.setattr(meta_channel, "query", fake_query)
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": {"connected": True, "verified": True},
    )
    first = _post_bind(
        client,
        _social_bind_body(
            "instagram",
            asset_id=IG,
            parent_asset_id=PAGE,
            asset_name="First Name",
            asset_handle="first.handle",
        ),
    )
    assert first.status_code == 200, first.text
    second_body = _social_bind_body(
        "instagram",
        asset_id=IG,
        parent_asset_id=PAGE,
        token=TOKEN_REFRESHED,
        token_expires_at="2027-08-01T12:30:00Z",
        granted_scopes=["instagram_manage_messages", "instagram_basic"],
        asset_name="Refreshed Name",
        asset_handle="refreshed.handle",
    )
    second = _post_bind(client, second_body)
    assert second.status_code == 200, second.text
    inserts = [sql for sql in captured if "INSERT INTO public.channel_bindings" in sql]
    assert len(inserts) == 2
    refresh_sql = inserts[1]
    literals = _decoded_hex_literals(refresh_sql)
    for expected in (
        "ON CONFLICT (channel,external_id) DO UPDATE",
        "status='active'",
        "verified_at=now()",
        "token_expires_at=excluded.token_expires_at",
        "granted_scopes=excluded.granted_scopes",
        "onboarding_source=excluded.onboarding_source",
        "asset_name=excluded.asset_name",
        "asset_handle=excluded.asset_handle",
        "credentials_ref='hub'",
    ):
        assert expected in refresh_sql
    assert "2027-08-01T12:30:00Z" in literals
    assert "first.handle" not in literals
    assert "refreshed.handle" in literals
    assert "First Name" not in literals
    assert "Refreshed Name" in literals
    assert TOKEN_REFRESHED not in refresh_sql
    # Both tokens are stored as Fernet ciphertext, decrypting to the plaintext.
    cipher = Fernet(os.environ["META_TOKEN_ENCRYPTION_KEY"].encode())
    decrypted: list[str] = []
    for hex_value in re.findall(
        r"convert_from\(decode\('([0-9a-f]+)','hex'\),'UTF8'\)", refresh_sql
    ):
        try:
            decrypted.append(cipher.decrypt(bytes.fromhex(hex_value)).decode())
        except Exception:  # noqa: BLE001 — plain metadata literals are not ciphertext
            continue
    assert TOKEN_REFRESHED in decrypted


def test_social_hub_bind_validation_in_store(hub_env, monkeypatch):
    monkeypatch.delenv("META_HUB_URL", raising=False)
    monkeypatch.delenv("META_HUB_SHARED_SECRET", raising=False)
    with pytest.raises(HTTPException) as exc:
        meta_social_channel.save_hub_binding(
            TENANT,
            channel="messenger",
            asset_id=PAGE,
            access_token=TOKEN,
        )
    assert exc.value.status_code == 409
    monkeypatch.setenv("META_HUB_URL", HUB_URL)
    monkeypatch.setenv("META_HUB_SHARED_SECRET", HUB_SECRET)
    bad_cases = [
        {"channel": "whatsapp", "asset_id": PAGE, "access_token": TOKEN},
        {"channel": "messenger", "asset_id": "bad", "access_token": TOKEN},
        {"channel": "instagram", "asset_id": IG, "parent_asset_id": None,
         "access_token": TOKEN},
        {"channel": "instagram", "asset_id": IG, "parent_asset_id": "12x",
         "access_token": TOKEN},
        {"channel": "messenger", "asset_id": PAGE, "access_token": "EAGshort"},
        {"channel": "messenger", "asset_id": PAGE, "access_token": TOKEN,
         "onboarding_source": "other"},
        {"channel": "messenger", "asset_id": PAGE, "access_token": TOKEN,
         "token_kind": "user"},
        {"channel": "messenger", "asset_id": PAGE, "access_token": TOKEN,
         "granted_scopes": "not-a-list"},
        {"channel": "messenger", "asset_id": PAGE, "access_token": TOKEN,
         "token_expires_at": "nope"},
        {"channel": "messenger", "asset_id": PAGE, "access_token": TOKEN,
         "asset_name": "x" * 300},
    ]
    for kwargs in bad_cases:
        with pytest.raises(HTTPException) as exc:
            meta_social_channel.save_hub_binding(TENANT, **kwargs)
        assert exc.value.status_code == 422


def test_delete_binding_is_scoped_to_tenant_channel_and_asset(monkeypatch):
    captured: list[str] = []
    monkeypatch.setattr(
        meta_channel, "query", lambda sql: captured.append(sql) or TENANT
    )
    assert (
        meta_social_channel.delete_binding(
            TENANT, channel="instagram", asset_id=IG
        )
        is True
    )
    sql = captured[-1]
    assert sql.startswith("DELETE FROM public.channel_bindings")
    assert f"tenant_id='{TENANT}'" in sql
    assert meta_channel.literal("instagram") in sql
    assert meta_channel.literal(IG) in sql
    assert "whatsapp" not in sql


# ---------------------------------------------------------------------------
# Hub Social status & disconnect lifecycle proxies
# ---------------------------------------------------------------------------


def _local_status(channel: str, asset_id: str, *, connected: bool = True) -> dict:
    return {
        "connected": connected,
        "channel": channel,
        "asset_id": asset_id,
        "page_id": PAGE if channel == "instagram" else asset_id,
        "display_name": "Local Name",
        "verify_token": "per-tenant-verify-secret",
        "status": "active" if connected else None,
        "verified": connected,
        "readiness": "ready" if connected else "channel_unbound",
        "source": "hub" if connected else None,
        "token_kind": "page" if connected else None,
        "token_expires_at": EXPIRY if connected else None,
        "granted_scopes": list(SCOPES) if connected else [],
        "onboarding_source": "tech_provider" if connected else None,
        "asset_name": "Local Name" if connected else None,
        "asset_handle": "local.handle" if connected else None,
    }


def test_hub_social_status_signs_vna1_and_merges_local_state(hub_env, monkeypatch):
    client = _client(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", WORKSPACE_ORIGIN)
    calls: list[tuple[str, str]] = []

    async def fake_action(action: str, token: str):
        calls.append((action, token))
        return 200, {
            "workspace_id": TENANT,
            "count": 2,
            "access_token": TOKEN,
            "credentials": "ciphertext-must-not-leak",
            "routes": [
                {
                    "channel": "messenger",
                    "asset_id": PAGE,
                    "asset_name": "VoiceNow Page",
                    "asset_handle": None,
                    "parent_asset_id": None,
                    "token_kind": "page",
                    "mode": "social",
                    "status": "active",
                    "route_status": "active",
                    "granted_scopes": list(SCOPES),
                    "token_expires_at": EXPIRY,
                    "reauth_due_at": "2027-02-12T00:00:00Z",
                    "has_credentials": True,
                    "access_token": TOKEN,
                },
                {
                    "channel": "instagram",
                    "asset_id": IG,
                    "asset_name": "VoiceNow IG",
                    "asset_handle": "voicenow.test",
                    "parent_asset_id": PAGE,
                    "token_kind": "page",
                    "mode": "social",
                    "status": "reauth_required",
                    "route_status": "active",
                    "granted_scopes": list(SCOPES),
                    "token_expires_at": EXPIRY,
                    "reauth_due_at": None,
                    "has_credentials": True,
                },
            ],
        }

    monkeypatch.setattr(meta_hub, "social_action_request", fake_action)
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": _local_status(
            channel, PAGE if channel == "messenger" else IG
        ),
    )
    response = client.get("/api/integrations/meta/hub-social/status")
    assert response.status_code == 200, response.text
    assert len(calls) == 1
    action, token = calls[0]
    assert action == "status"
    claims = meta_hub.verify_action_token(token, HUB_SECRET)
    assert claims["action"] == "status"
    assert claims["workspace_id"] == TENANT
    assert claims["workspace_origin"] == WORKSPACE_ORIGIN
    body = response.json()
    assert body["configured"] is True
    assert body["mode"] == "social"
    assert body["count"] == 2
    first = body["routes"][0]
    assert first["channel"] == "messenger" and first["status"] == "active"
    assert first["local"]["matches_local"] is True
    assert first["local_connected"] is True and first["local_verified"] is True
    second = body["routes"][1]
    assert second["channel"] == "instagram"
    assert second["status"] == "reauth_required"
    assert second["asset_handle"] == "voicenow.test"
    assert second["parent_asset_id"] == PAGE
    text = response.text
    for forbidden in (
        TOKEN,
        HUB_SECRET,
        "ciphertext-must-not-leak",
        "per-tenant-verify-secret",
        token,
        "access_token",
        "verify_token",
    ):
        assert forbidden not in text
    assert "credentials" not in body
    for route in body["routes"]:
        assert "credentials" not in route
        assert "access_token" not in route
        assert "verify_token" not in route


def test_hub_social_status_fails_closed_without_leaking(hub_env, monkeypatch):
    client = _client(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", WORKSPACE_ORIGIN)

    async def fail(action: str, token: str):
        return 500, {"detail": f"boom {TOKEN} {HUB_SECRET}"}

    monkeypatch.setattr(meta_hub, "social_action_request", fail)
    response = client.get("/api/integrations/meta/hub-social/status")
    assert response.status_code == 502
    assert TOKEN not in response.text and HUB_SECRET not in response.text

    async def unavailable(action: str, token: str):
        raise meta_hub.HubUnavailableError("down")

    monkeypatch.setattr(meta_hub, "social_action_request", unavailable)
    assert (
        client.get("/api/integrations/meta/hub-social/status").status_code == 502
    )

    monkeypatch.delenv("META_HUB_URL", raising=False)
    monkeypatch.delenv("META_HUB_SHARED_SECRET", raising=False)
    assert (
        client.get("/api/integrations/meta/hub-social/status").status_code == 404
    )


def test_hub_social_status_is_owner_only(hub_env, monkeypatch):
    client = _client(monkeypatch)

    def forbidden(request):
        raise HTTPException(status_code=403, detail="owner access required")

    monkeypatch.setattr(routes, "_owner", forbidden)
    assert (
        client.get("/api/integrations/meta/hub-social/status").status_code == 403
    )
    assert (
        client.post(
            "/api/integrations/meta/hub-social/disconnect",
            json={"channel": "messenger", "asset_id": PAGE},
        ).status_code
        == 403
    )


def test_hub_social_disconnect_signs_token_and_clears_local_binding(
    hub_env, monkeypatch
):
    client = _client(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", WORKSPACE_ORIGIN)
    calls: list[tuple[str, str]] = []
    deleted: list[dict] = []

    async def fake_action(action: str, token: str):
        calls.append((action, token))
        return 200, {
            "disconnected": True,
            "unsubscribed": True,
            "channel": "instagram",
            "asset_id": IG,
            "workspace_id": TENANT,
            "secret": TOKEN,
        }

    monkeypatch.setattr(meta_hub, "social_action_request", fake_action)
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": _local_status(channel, IG),
    )

    def fake_delete(tenant, **kwargs):
        deleted.append({"tenant": tenant, **kwargs})
        return True

    monkeypatch.setattr(meta_social_channel, "delete_binding", fake_delete)
    response = client.post(
        "/api/integrations/meta/hub-social/disconnect",
        json={"channel": "instagram", "asset_id": IG},
    )
    assert response.status_code == 200, response.text
    assert len(calls) == 1
    action, token = calls[0]
    assert action == "disconnect"
    claims = meta_hub.verify_action_token(token, HUB_SECRET)
    assert claims["action"] == "disconnect"
    assert claims["channel"] == "instagram"
    assert claims["asset_id"] == IG
    assert claims["workspace_id"] == TENANT
    assert deleted == [
        {"tenant": TENANT, "channel": "instagram", "asset_id": IG}
    ]
    body = response.json()
    assert body["disconnected"] is True
    assert body["local_cleared"] is True
    assert body["hub_route_found"] is True
    assert body["unsubscribed"] is True
    for forbidden in (TOKEN, HUB_SECRET, token):
        assert forbidden not in response.text


def test_hub_social_disconnect_fails_closed_and_preserves_local_on_hub_error(
    hub_env, monkeypatch
):
    client = _client(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", WORKSPACE_ORIGIN)
    deleted: list[dict] = []
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": _local_status(channel, PAGE),
    )
    monkeypatch.setattr(
        meta_social_channel,
        "delete_binding",
        lambda tenant, **kwargs: deleted.append(kwargs) or True,
    )

    async def fail(action: str, token: str):
        return 500, {"detail": f"boom {TOKEN}"}

    monkeypatch.setattr(meta_hub, "social_action_request", fail)
    response = client.post(
        "/api/integrations/meta/hub-social/disconnect",
        json={"channel": "messenger", "asset_id": PAGE},
    )
    assert response.status_code == 502
    assert deleted == []
    assert TOKEN not in response.text

    assert (
        client.post(
            "/api/integrations/meta/hub-social/disconnect",
            json={"channel": "whatsapp", "asset_id": PAGE},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/integrations/meta/hub-social/disconnect",
            json={"channel": "messenger", "asset_id": "bad"},
        ).status_code
        == 422
    )
    # A route not owned by this tenant's local binding is refused.
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": _local_status(channel, "999999999999999"),
    )
    assert (
        client.post(
            "/api/integrations/meta/hub-social/disconnect",
            json={"channel": "messenger", "asset_id": PAGE},
        ).status_code
        == 404
    )

    monkeypatch.delenv("META_HUB_URL", raising=False)
    monkeypatch.delenv("META_HUB_SHARED_SECRET", raising=False)
    assert (
        client.post(
            "/api/integrations/meta/hub-social/disconnect",
            json={"channel": "messenger", "asset_id": PAGE},
        ).status_code
        == 404
    )


def test_hub_social_disconnect_clears_local_when_hub_route_already_gone(
    hub_env, monkeypatch
):
    client = _client(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", WORKSPACE_ORIGIN)
    deleted: list[dict] = []

    async def gone(action: str, token: str):
        return 404, {"detail": "Route not found."}

    monkeypatch.setattr(meta_hub, "social_action_request", gone)
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": _local_status(channel, PAGE),
    )
    monkeypatch.setattr(
        meta_social_channel,
        "delete_binding",
        lambda tenant, **kwargs: deleted.append(kwargs) or True,
    )
    response = client.post(
        "/api/integrations/meta/hub-social/disconnect",
        json={"channel": "messenger", "asset_id": PAGE},
    )
    assert response.status_code == 200, response.text
    assert response.json()["hub_route_found"] is False
    assert deleted == [{"channel": "messenger", "asset_id": PAGE}]


# ---------------------------------------------------------------------------
# Hub-forwarded page / instagram webhooks
# ---------------------------------------------------------------------------


def _page_payload(*messaging: dict) -> dict:
    return {
        "object": "page",
        "entry": [
            {"id": PAGE, "time": 1_700_000_000_000, "messaging": list(messaging)}
        ],
    }


def _ig_payload(*messaging: dict) -> dict:
    return {
        "object": "instagram",
        "entry": [
            {"id": IG, "time": 1_700_000_000_000, "messaging": list(messaging)}
        ],
    }


def _msg(
    mid: str = "m_1",
    text: str = "halo",
    *,
    sender: str = PSID,
    recipient: str = PAGE,
) -> dict:
    return {
        "sender": {"id": sender},
        "recipient": {"id": recipient},
        "timestamp": 1_700_000_000_000,
        "message": {"mid": mid, "text": text},
    }


def _signed_hub_post(client, payload: dict, **headers):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    signed = {
        "X-VoiceNow-Hub-Signature": meta_hub.hub_signature(
            HUB_SECRET, raw, timestamp=int(time.time())
        ),
        **headers,
    }
    return client.post("/api/meta/webhook", content=raw, headers=signed)


def _capture_runtime(monkeypatch):
    called: list[dict] = []

    async def process(tenant, events):
        events = list(events)
        called.append({"tenant": tenant, "events": events})
        return [
            EventOutcome(
                event_id=event.event_id,
                kind=event.kind,
                action="stored",
                reason="ok",
            )
            for event in events
        ]

    monkeypatch.setattr(meta_runtime, "process_events", process)
    return called


def test_hub_forwarded_page_webhook_dispatches_to_messenger_adapter(
    hub_env, monkeypatch
):
    # Deliberately no META_APP_SECRET: Hub-forwarded mode verifies only the
    # workspace signature.
    monkeypatch.delenv("META_APP_SECRET", raising=False)
    client = _client(monkeypatch)
    called = _capture_runtime(monkeypatch)
    resolved: list[tuple[str, str]] = []
    monkeypatch.setattr(
        meta_social_channel,
        "tenant_for_asset",
        lambda channel, asset: resolved.append((channel, str(asset))) or TENANT,
    )
    payload = _page_payload(_msg("m_hub_1", "hi from hub"))
    response = _signed_hub_post(client, payload)
    assert response.status_code == 200, response.text
    assert resolved == [("messenger", PAGE)]
    assert len(called) == 1
    event = called[0]["events"][0]
    assert event.channel == "messenger"
    assert event.kind == "message"
    assert event.event_id == f"{PAGE}:m_hub_1"
    assert event.sender == PSID
    assert event.text == "hi from hub"
    assert event.raw["identity"] == {
        "channel": "messenger",
        "asset_id": PAGE,
        "peer_id": PSID,
    }
    for secret in (HUB_SECRET, TOKEN):
        assert secret not in response.text


def test_hub_forwarded_instagram_webhook_dispatches_to_instagram_adapter(
    hub_env, monkeypatch
):
    client = _client(monkeypatch)
    called = _capture_runtime(monkeypatch)
    resolved: list[tuple[str, str]] = []
    monkeypatch.setattr(
        meta_social_channel,
        "tenant_for_asset",
        lambda channel, asset: resolved.append((channel, str(asset))) or TENANT,
    )
    payload = _ig_payload(
        _msg("m_hub_ig", "hi ig", sender=IGSID, recipient=IG)
    )
    response = _signed_hub_post(client, payload)
    assert response.status_code == 200, response.text
    assert resolved == [("instagram", IG)]
    event = called[0]["events"][0]
    assert event.channel == "instagram"
    assert event.kind == "message"
    assert event.event_id == f"{IG}:m_hub_ig"
    assert event.sender == IGSID
    assert event.text == "hi ig"
    assert event.raw["identity"] == {
        "channel": "instagram",
        "asset_id": IG,
        "peer_id": IGSID,
    }
    assert HUB_SECRET not in response.text


def test_hub_forwarded_social_webhooks_suppress_echoes_and_dedupe(
    hub_env, monkeypatch
):
    client = _client(monkeypatch)
    called = _capture_runtime(monkeypatch)
    monkeypatch.setattr(
        meta_social_channel, "tenant_for_asset", lambda channel, asset: TENANT
    )
    # Messenger: staff echo + duplicate incoming mid + one unique message.
    echo = _msg("m_echo", "page reply", sender=PAGE, recipient=PSID)
    echo["message"]["is_echo"] = True
    payload = _page_payload(
        echo,
        _msg("m_dup", "first"),
        _msg("m_dup", "retry"),
        _msg("m_2", "second"),
    )
    assert _signed_hub_post(client, payload).status_code == 200
    events = called[-1]["events"]
    messages = [event for event in events if event.kind == "message"]
    echoes = [event for event in events if event.kind == "unknown"]
    assert [event.event_id for event in messages] == [f"{PAGE}:m_dup", f"{PAGE}:m_2"]
    assert len(echoes) == 1 and echoes[0].raw["echo"] is True
    # Instagram: sender == IG asset is treated as an echo even without is_echo.
    ig_echo = _msg("m_ig_echo", "account reply", sender=IG, recipient=IGSID)
    ig_payload = _ig_payload(ig_echo, _msg("m_ig", "customer", sender=IGSID, recipient=IG))
    assert _signed_hub_post(client, ig_payload).status_code == 200
    ig_events = called[-1]["events"]
    assert [event.kind for event in ig_events] == ["unknown", "message"]
    assert [event.event_id for event in ig_events if event.kind == "message"] == [
        f"{IG}:m_ig"
    ]


def test_hub_forwarded_social_webhook_requires_valid_hub_signature(
    hub_env, monkeypatch
):
    client = _client(monkeypatch)
    called = _capture_runtime(monkeypatch)
    monkeypatch.setattr(
        meta_social_channel, "tenant_for_asset", lambda channel, asset: TENANT
    )
    payload = _page_payload(_msg("m_1", "hi"))
    raw = json.dumps(payload, separators=(",", ":")).encode()
    # Direct Meta signature is not accepted without a configured App secret.
    import hmac as _hmac
    import hashlib as _hashlib

    direct = "sha256=" + _hmac.new(
        SECRET.encode(), raw, _hashlib.sha256
    ).hexdigest()
    assert (
        client.post(
            "/api/meta/webhook",
            content=raw,
            headers={"X-Hub-Signature-256": direct},
        ).status_code
        == 403
    )
    wrong = meta_hub.hub_signature(
        "wrong-secret-0123456789abcdef", raw, timestamp=int(time.time())
    )
    assert (
        client.post(
            "/api/meta/webhook",
            content=raw,
            headers={"X-VoiceNow-Hub-Signature": wrong},
        ).status_code
        == 403
    )
    stale = meta_hub.hub_signature(
        HUB_SECRET, raw, timestamp=int(time.time()) - 301
    )
    assert (
        client.post(
            "/api/meta/webhook",
            content=raw,
            headers={"X-VoiceNow-Hub-Signature": stale},
        ).status_code
        == 403
    )
    assert called == []


def _runtime_env(monkeypatch):
    state = {
        "stored": [],
        "seen": set(),
        "records": [],
        "handoffs": [],
        "replies": 0,
        "record_inbound_calls": 0,
    }

    def record_inbound(
        tenant, *, event_id, sender, text, occurred_at=None, media=(), channel="whatsapp"
    ):
        state["record_inbound_calls"] += 1
        state["stored"].append(
            {
                "event_id": event_id,
                "sender": sender,
                "text": text,
                "channel": channel,
            }
        )
        duplicate = event_id in state["seen"]
        state["seen"].add(event_id)
        return inbox_wa.InboundRecord(
            stored=not duplicate,
            duplicate=duplicate,
            motif="duplicate" if duplicate else "stored",
            mode="ai",
            generation=0,
            opted_out=False,
        )

    def record_ai_reply(tenant, **kwargs):
        state["records"].append(kwargs)
        return {"id": "m1"}

    async def reply_to_message(tenant, event):
        state["replies"] += 1
        return meta_voice.AgentReply(True, text="Halo dari agen")

    monkeypatch.setattr(inbox_wa, "record_inbound", record_inbound)
    monkeypatch.setattr(inbox_wa, "record_ai_reply", record_ai_reply)
    monkeypatch.setattr(inbox_wa, "has_ai_reply", lambda *a, **k: False)
    monkeypatch.setattr(
        inbox_wa,
        "ai_allowed",
        lambda *a, **k: {"allowed": False, "reason": "human_takeover", "window_open": True},
    )
    monkeypatch.setattr(
        inbox_wa, "last_inbound_at", lambda *a, **k: datetime.now(timezone.utc)
    )
    monkeypatch.setattr(
        inbox_wa,
        "handoff",
        lambda tenant, conversation, reason, **k: state["handoffs"].append(reason),
    )
    monkeypatch.setattr(meta_voice, "reply_to_message", reply_to_message)
    monkeypatch.setattr("src.booking_inbox.booking_reply", lambda *a, **k: None)
    from src.control_plane import usage_limits as ledger

    monkeypatch.setattr(ledger, "record_chat_reply", lambda *a, **k: {"units": 1})
    monkeypatch.setattr(
        gate,
        "preflight",
        lambda tenant, call_id, **kwargs: gate.GateDecision(
            True,
            "ok",
            UsageState(
                tenant_id=TENANT,
                balance=1500,
                limit_units=1500,
                used_units=0,
                concurrency_active=0,
                concurrency_cap=2,
            ),
            channel="messenger",
            alerts=(),
        ),
    )
    return state


def test_hub_forwarded_page_webhook_stores_inbox_and_suppresses_echo(
    hub_env, monkeypatch
):
    monkeypatch.setenv("META_APP_SECRET", SECRET)
    state = _runtime_env(monkeypatch)
    # Human Inbox mode: record inbound, never generate AI.
    monkeypatch.setattr(
        meta_social_channel,
        "binding_for_tenant",
        lambda tenant, channel="messenger": {
            "tenant_id": TENANT,
            "channel": channel,
            "external_id": PAGE if channel == "messenger" else IG,
            "asset_id": PAGE if channel == "messenger" else IG,
        },
    )
    monkeypatch.setattr(
        meta_social_channel, "tenant_for_asset", lambda channel, asset: TENANT
    )
    monkeypatch.setattr(
        meta_runtime, "_chat_access_denial", lambda tenant, channel="whatsapp": None
    )
    client = _client(monkeypatch)
    response = _signed_hub_post(client, _page_payload(_msg("m_inbox_1", "halo")))
    assert response.status_code == 200, response.text
    assert state["record_inbound_calls"] == 1
    stored = state["stored"][0]
    assert stored["event_id"] == f"{PAGE}:m_inbox_1"
    assert stored["sender"] == f"messenger:{PAGE}:{PSID}"
    assert stored["channel"] == "messenger"
    # Duplicate delivery is deduplicated by event_id.
    assert _signed_hub_post(client, _page_payload(_msg("m_inbox_1", "halo"))).status_code == 200
    assert state["stored"][-1]["event_id"] == f"{PAGE}:m_inbox_1"
    # Staff echo is recorded as an echo note and never stored as customer inbound.
    before = state["record_inbound_calls"]
    echo = _msg("m_echo_inbox", "page reply", sender=PAGE, recipient=PSID)
    echo["message"]["is_echo"] = True
    assert _signed_hub_post(client, _page_payload(echo)).status_code == 200
    assert state["record_inbound_calls"] == before
    assert HUB_SECRET not in response.text


def _extract_ciphertext_for_token(sql: str, token: str) -> str:
    cipher = Fernet(os.environ["META_TOKEN_ENCRYPTION_KEY"].encode())
    for hex_value in re.findall(
        r"convert_from\(decode\('([0-9a-f]+)','hex'\),'UTF8'\)", sql
    ):
        raw = bytes.fromhex(hex_value)
        try:
            if cipher.decrypt(raw).decode() == token:
                return raw.decode("ascii")
        except Exception:  # noqa: BLE001 — plain metadata literals are not ciphertext
            continue
    raise AssertionError("token ciphertext not found in SQL")


def _decoded_hex_literals(sql: str) -> list[str]:
    decoded: list[str] = []
    for hex_value in re.findall(
        r"convert_from\(decode\('([0-9a-f]+)','hex'\),'UTF8'\)", sql
    ):
        decoded.append(bytes.fromhex(hex_value).decode("utf-8"))
    return decoded


def test_hub_bound_token_is_used_for_outbound_send_and_redacted(
    hub_env, monkeypatch
):
    # Simulate the Hub-bound write and extract the stored ciphertext.
    captured: list[str] = []

    def fake_query(sql: str) -> str:
        captured.append(sql)
        if "SELECT tenant_id FROM public.channel_bindings" in sql and "LIMIT 1" in sql:
            return ""
        if "INSERT INTO public.channel_bindings" in sql:
            return TENANT
        return ""

    monkeypatch.setattr(meta_channel, "query", fake_query)
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": {"connected": True, "verified": True},
    )
    meta_social_channel.save_hub_binding(
        TENANT,
        channel="instagram",
        asset_id=IG,
        parent_asset_id=PAGE,
        access_token=TOKEN,
        granted_scopes=list(SCOPES),
        asset_name="VoiceNow IG",
        asset_handle="voicenow.test",
    )
    insert_sql = next(
        sql for sql in captured if "INSERT INTO public.channel_bindings" in sql
    )
    ciphertext = _extract_ciphertext_for_token(insert_sql, TOKEN)
    assert TOKEN not in insert_sql

    # The adapter's credential resolver decrypts that exact stored ciphertext.
    def credential_query(sql: str) -> str:
        if "json_build_array" in sql:
            return json.dumps([IG, ciphertext])
        return ""

    monkeypatch.setattr(meta_channel, "query", credential_query)
    monkeypatch.setattr(
        meta_social_channel,
        "stored_verify_token",
        lambda tenant, channel="instagram": "per-tenant-token",
    )
    sent: list[dict] = []

    def fake_post(url: str, token: str, payload: dict, *, timeout: float = 7.0):
        sent.append({"url": url, "token": token, "payload": payload})
        return 200, {"message_id": "m_out_hub"}

    monkeypatch.setattr(meta_social, "_post_json", fake_post)
    binding = {
        "tenant_id": TENANT,
        "channel": "instagram",
        "external_id": IG,
        "asset_id": IG,
        "page_id": PAGE,
    }
    recent = datetime.now(timezone.utc) - timedelta(hours=1)
    result = asyncio.run(
        meta_social.send_text(
            "instagram",
            binding,
            f"instagram:{IG}:{IGSID}",
            "hello from staff",
            last_inbound_at=recent,
        )
    )
    assert result.ok is True and result.provider_message_id == "m_out_hub"
    assert sent[0]["token"] == TOKEN
    assert sent[0]["url"].endswith(f"/{IG}/messages")
    assert sent[0]["payload"]["recipient"] == {"id": IGSID}
    # Outside the 24h window no network call is made.
    old = datetime.now(timezone.utc) - timedelta(hours=25)
    closed = asyncio.run(
        meta_social.send_text(
            "instagram",
            binding,
            f"instagram:{IG}:{IGSID}",
            "too late",
            last_inbound_at=old,
        )
    )
    assert closed.status == "template_required"
    assert closed.error_code == "window_closed"
    assert len(sent) == 1
    # Provider error text never returns the token.
    monkeypatch.setattr(
        meta_social,
        "_post_json",
        lambda *a, **k: (
            400,
            {
                "error": {
                    "code": 100,
                    "message": f"Invalid parameter {TOKEN} per-tenant-token",
                }
            },
        ),
    )
    failed = asyncio.run(
        meta_social.send_text(
            "instagram",
            binding,
            f"instagram:{IG}:{IGSID}",
            "hello",
            last_inbound_at=recent,
        )
    )
    assert failed.ok is False
    assert TOKEN not in (failed.detail or "")
    assert "per-tenant-token" not in (failed.detail or "")


def test_hub_bound_binding_reports_ready_and_metadata(monkeypatch):
    row = {
        "channel": "instagram",
        "external_id": IG,
        "page_id": PAGE,
        "display_name": "VoiceNow IG",
        "status": "active",
        "verify_token": None,
        "app_id": None,
        "verified_at": "2026-12-25T10:00:00+00:00",
        "source": "hub",
        "token_kind": "page",
        "token_expires_at": EXPIRY,
        "granted_scopes": list(SCOPES),
        "onboarding_source": "tech_provider",
        "asset_name": "VoiceNow IG",
        "asset_handle": "voicenow.test",
    }
    monkeypatch.setattr(meta_social_channel, "_row", lambda tenant, channel: row)
    monkeypatch.setattr(meta_channel, "credential_storage_ready", lambda: True)
    status = meta_social_channel.public_status(TENANT, "instagram")
    assert status["connected"] is True
    assert status["verified"] is True
    assert status["readiness"] == "ready"
    assert status["source"] == "hub"
    assert status["asset_handle"] == "voicenow.test"
    assert status["granted_scopes"] == sorted(SCOPES)
    assert status["token_expires_at"] == EXPIRY
    binding = meta_social_channel.binding_for_tenant(TENANT, "instagram")
    assert binding is not None
    assert binding["asset_handle"] == "voicenow.test"
    assert binding["ig_id"] == IG
    assert binding["page_id"] == PAGE

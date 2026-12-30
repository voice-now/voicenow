"""Hub-forwarded Meta webhooks: dual-mode HMAC, hub binding and handoff link.

No database and no network: the route seams and the credential store are
patched at their module boundary, and every signature is built with the same
helper the external Hub uses.

The handoff and credential-envelope tests deliberately re-implement the Hub's
byte layout inline instead of calling the production helpers, so a drift in
either direction fails the test suite.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from src import meta_channel, meta_hub, meta_events

TENANT_ID = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT_ID = "22222222-2222-2222-2222-222222222222"
OWNER_ID = "99999999-9999-9999-9999-999999999999"
HUB_URL = "https://hub.example.test"
WORKSPACE_ORIGIN = "https://workspace.example.test"
WORKSPACE_SLUG = "workspace"
HUB_SECRET = "hub-shared-secret-0123456789abcdef"
APP_SECRET = "meta-app-secret-for-direct-mode"
ACCESS_TOKEN = "EAAG-super-secret-access-token"
WABA_ID = "2222222222"
PHONE_NUMBER_ID = "3333333333"

DELIVERY = {
    "object": "whatsapp_business_account",
    "entry": [{"id": "1234567890", "changes": [{"field": "messages", "value": {}}]}],
}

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


def _raw(payload=None) -> bytes:
    return json.dumps(payload or DELIVERY, separators=(",", ":")).encode()


def _client(monkeypatch, *, role: str = "owner"):
    import src.unified_server_meta_routes as routes

    monkeypatch.setattr(
        routes,
        "_owner",
        lambda request: SimpleNamespace(tenant_id=TENANT_ID, user_id=OWNER_ID, role=role),
    )
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app), routes


@pytest.fixture()
def hub_env(monkeypatch):
    monkeypatch.setenv("META_HUB_URL", HUB_URL)
    monkeypatch.setenv("META_HUB_SHARED_SECRET", HUB_SECRET)
    for name in _OPTIONAL_ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture()
def ingested(monkeypatch):
    calls: list[dict] = []

    async def fake_ingest(body):
        calls.append(dict(body))
        return {"received": True, "results": []}

    monkeypatch.setattr(meta_events, "ingest_async", fake_ingest)
    return calls


# ---------------------------------------------------------------------------
# Compatibility oracles: the Hub's own layouts, copied field by field
# ---------------------------------------------------------------------------


def _b64raw(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _hub_style_handoff_token(
    *,
    workspace_id: str,
    workspace_origin: str = WORKSPACE_ORIGIN,
    mode: str = "standard",
    nonce: str = "n" * 24,
    issued_at: int,
    expires_at: int,
    secret: str = HUB_SECRET,
) -> str:
    """``voicenow-meta-hub``'s ``mint_handoff`` (src/meta_hub/crypto.py)."""
    claims = {
        "workspace_id": workspace_id,
        "workspace_origin": workspace_origin,
        "mode": mode,
        "nonce": nonce,
        "iat": int(issued_at),
        "exp": int(expires_at),
    }
    payload = _b64raw(json.dumps(claims, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    signature = _b64raw(
        hmac.new(secret.encode("utf-8"), f"vnh1.{payload}".encode("ascii"), hashlib.sha256).digest()
    )
    return f"vnh1.{payload}.{signature}"


def _hub_style_credentials(document: dict, *, secret: str = HUB_SECRET) -> str:
    """``voicenow-meta-hub``'s ``workspace_cipher`` + ``encrypt_for_workspace``."""
    digest = hashlib.sha256(b"voicenow-hub-bind:v1:" + secret.encode("utf-8")).digest()
    cipher = Fernet(base64.urlsafe_b64encode(digest))
    return cipher.encrypt(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def test_hub_configuration_needs_both_url_and_secret(monkeypatch):
    monkeypatch.delenv("META_HUB_URL", raising=False)
    monkeypatch.delenv("META_HUB_SHARED_SECRET", raising=False)
    assert meta_hub.hub_configured() is False
    monkeypatch.setenv("META_HUB_URL", HUB_URL)
    assert meta_hub.hub_configured() is False
    monkeypatch.setenv("META_HUB_SHARED_SECRET", HUB_SECRET)
    assert meta_hub.hub_configured() is True


@pytest.mark.parametrize(
    "url",
    [
        "ftp://hub.example.test",
        "https://user:pass@hub.example.test",
        "https://hub.example.test/connect?next=evil",
        "https://hub.example.test/connect#fragment",
        "hub.example.test",
    ],
)
def test_hub_url_must_be_a_plain_absolute_origin(monkeypatch, url):
    monkeypatch.setenv("META_HUB_URL", url)
    monkeypatch.setenv("META_HUB_SHARED_SECRET", HUB_SECRET)
    assert meta_hub.hub_base_url() == ""
    assert meta_hub.hub_configured() is False


def test_hub_connect_url_appends_connect_once(monkeypatch):
    monkeypatch.setenv("META_HUB_SHARED_SECRET", HUB_SECRET)
    monkeypatch.setenv("META_HUB_URL", HUB_URL + "/")
    assert meta_hub.hub_connect_url() == HUB_URL + "/connect"
    monkeypatch.setenv("META_HUB_URL", HUB_URL + "/connect")
    assert meta_hub.hub_connect_url() == HUB_URL + "/connect"


def test_weak_or_whitespace_hub_secrets_are_refused(monkeypatch):
    monkeypatch.setenv("META_HUB_URL", HUB_URL)
    for weak in ("short", "has whitespace in it 0123456789", "x" * 600):
        monkeypatch.setenv("META_HUB_SHARED_SECRET", weak)
        assert meta_hub.hub_secret() == ""
        assert meta_hub.hub_configured() is False


def test_direct_signature_round_trip_and_rejection():
    raw = b'{"entry":[]}'
    header = meta_hub.direct_signature(APP_SECRET, raw)
    assert meta_hub.verify_direct_signature(raw, header, APP_SECRET) is True
    assert meta_hub.verify_direct_signature(raw + b" ", header, APP_SECRET) is False
    assert meta_hub.verify_direct_signature(raw, header, "") is False
    assert meta_hub.verify_direct_signature(raw, "sha256=", APP_SECRET) is False
    assert meta_hub.verify_direct_signature(raw, header.replace("sha256=", "sha1="), APP_SECRET) is False


def test_hub_signature_round_trip_and_parse():
    now = int(time.time())
    header = meta_hub.hub_signature(HUB_SECRET, b"body", timestamp=now)
    assert header.startswith(f"t={now},v1=")
    assert meta_hub.parse_hub_signature(header) == (now, header.split("v1=")[1])
    assert meta_hub.verify_hub_signature(b"body", header, HUB_SECRET, now=now) is True


@pytest.mark.parametrize(
    "raw, header, now",
    [
        (b"tampered", None, None),  # body differs from the signed one
        (b"body", "t=1,v1=" + "0" * 64, 1_000),  # expired timestamp
        (b"body", "t=999999999999,v1=" + "0" * 64, 1_000),  # far future
    ],
)
def test_tampered_or_expired_hub_deliveries_are_refused(raw, header, now):
    stamp = 1_000
    signed = meta_hub.hub_signature(HUB_SECRET, b"body", timestamp=stamp)
    candidate = signed if header is None else header
    assert meta_hub.verify_hub_signature(raw, candidate, HUB_SECRET, now=now or stamp) is False


def test_hub_signature_replay_window_is_300_seconds():
    signed_at = 1_000_000
    header = meta_hub.hub_signature(HUB_SECRET, b"body", timestamp=signed_at)
    assert meta_hub.verify_hub_signature(b"body", header, HUB_SECRET, now=signed_at + 300) is True
    assert meta_hub.verify_hub_signature(b"body", header, HUB_SECRET, now=signed_at + 301) is False
    assert meta_hub.verify_hub_signature(b"body", header, HUB_SECRET, now=signed_at - 301) is False


@pytest.mark.parametrize(
    "header",
    [
        "",
        "v1=" + "0" * 64,
        "t=abc,v1=" + "0" * 64,
        "t=1000",
        "t=1000,v1=zzzz",
        "t=1000,v1=" + "0" * 64 + ",v2=" + "0" * 64,
        "t=1000,t=1001,v1=" + "0" * 64,
    ],
)
def test_malformed_hub_headers_are_refused(header):
    assert meta_hub.parse_hub_signature(header) is None
    assert meta_hub.verify_hub_signature(b"body", header, HUB_SECRET, now=1000) is False


def test_missing_hub_secret_never_verifies():
    header = meta_hub.hub_signature(HUB_SECRET, b"body", timestamp=1000)
    assert meta_hub.verify_hub_signature(b"body", header, "", now=1000) is False


# ---------------------------------------------------------------------------
# vnh1 handoff token
# ---------------------------------------------------------------------------


def test_handoff_token_is_byte_for_byte_compatible_with_the_hub():
    issued_at = 1_800_000_000
    token = meta_hub.handoff_token(
        HUB_SECRET,
        workspace_id="sales",
        workspace_origin=WORKSPACE_ORIGIN,
        mode="standard",
        nonce="n" * 24,
        now=issued_at,
        expires_at=issued_at + 600,
    )
    expected = _hub_style_handoff_token(
        workspace_id="sales", issued_at=issued_at, expires_at=issued_at + 600
    )
    assert token == expected
    parts = token.split(".")
    assert parts[0] == "vnh1" and len(parts) == 3
    assert "=" not in parts[1] and "=" not in parts[2]


def test_handoff_token_verifies_with_hub_claims():
    issued_at = 1_800_000_000
    claims = {
        "workspace_id": "sales",
        "workspace_origin": WORKSPACE_ORIGIN,
        "mode": "coexistence",
        "nonce": "n" * 24,
        "iat": issued_at,
        "exp": issued_at + 600,
    }
    token = meta_hub.handoff_token(
        HUB_SECRET,
        workspace_id="sales",
        workspace_origin=WORKSPACE_ORIGIN,
        mode="coexistence",
        nonce="n" * 24,
        now=issued_at,
        expires_at=issued_at + 600,
    )
    assert meta_hub.verify_handoff_token(token, HUB_SECRET, now=issued_at + 1) == claims


def test_handoff_token_accepts_a_hub_minted_token():
    issued_at = 1_800_000_000
    token = _hub_style_handoff_token(
        workspace_id="sales", issued_at=issued_at, expires_at=issued_at + 600
    )
    assert meta_hub.verify_handoff_token(token, HUB_SECRET, now=issued_at + 10)["workspace_id"] == "sales"


def test_handoff_token_signature_is_not_forgeable():
    issued_at = 1_800_000_000
    token = meta_hub.handoff_token(
        HUB_SECRET,
        workspace_id="sales",
        workspace_origin=WORKSPACE_ORIGIN,
        nonce="n" * 24,
        now=issued_at,
        expires_at=issued_at + 600,
    )
    prefix, payload, _signature = token.split(".")
    forged = f"{prefix}.{payload}.{_b64raw(bytes(32))}"
    with pytest.raises(meta_hub.HandoffTokenError) as excinfo:
        meta_hub.verify_handoff_token(forged, HUB_SECRET, now=issued_at)
    assert excinfo.value.code == "invalid_signature"
    with pytest.raises(meta_hub.HandoffTokenError) as excinfo:
        meta_hub.verify_handoff_token(token, "another-secret-0123456789abcdef", now=issued_at)
    assert excinfo.value.code == "invalid_signature"


@pytest.mark.parametrize(
    ("now", "max_ttl", "code"),
    [
        (1_800_000_601, 900, "expired"),
        (1_800_000_001, 300, "ttl_too_long"),
        (1_799_999_880, 900, "not_yet_valid"),
    ],
)
def test_handoff_token_time_windows_are_enforced(now, max_ttl, code):
    issued_at = 1_800_000_000
    token = meta_hub.handoff_token(
        HUB_SECRET,
        workspace_id="sales",
        workspace_origin=WORKSPACE_ORIGIN,
        nonce="n" * 24,
        now=issued_at,
        expires_at=issued_at + 600,
    )
    with pytest.raises(meta_hub.HandoffTokenError) as excinfo:
        meta_hub.verify_handoff_token(token, HUB_SECRET, now=now, max_ttl=max_ttl)
    assert excinfo.value.code == code


@pytest.mark.parametrize(
    "token",
    [
        "",
        "vnh1",
        "vnh1..",
        "vnh2." + "a" * 20 + "." + "b" * 20,
        "vnh1." + "a" * 20 + ".bad",
        "vnh1." + "a" * 3000 + "." + "b" * 20,
    ],
)
def test_malformed_handoff_tokens_are_refused(token):
    with pytest.raises(meta_hub.HandoffTokenError) as excinfo:
        meta_hub.verify_handoff_token(token, HUB_SECRET, now=1_800_000_000)
    assert excinfo.value.code == "invalid_format"


@pytest.mark.parametrize(
    "claims",
    [
        {"workspace_id": "Bad Workspace"},
        {"mode": "whatsapp"},
        {"workspace_origin": "https://workspace.example.test/settings"},
        {"nonce": "short"},
    ],
)
def test_handoff_token_claims_are_validated(claims):
    issued_at = 1_800_000_000
    base = {
        "workspace_id": "sales",
        "workspace_origin": WORKSPACE_ORIGIN,
        "mode": "standard",
        "nonce": "n" * 24,
        "iat": issued_at,
        "exp": issued_at + 600,
    }
    base.update(claims)
    payload = _b64raw(json.dumps(base, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    signature = _b64raw(
        hmac.new(HUB_SECRET.encode(), f"vnh1.{payload}".encode(), hashlib.sha256).digest()
    )
    with pytest.raises(meta_hub.HandoffTokenError) as excinfo:
        meta_hub.verify_handoff_token(f"vnh1.{payload}.{signature}", HUB_SECRET, now=issued_at + 1)
    assert excinfo.value.code == "invalid_claims"


def test_workspace_identity_is_normalized():
    assert meta_hub.normalize_workspace_id("  Sales-Space  ") == "sales-space"
    assert meta_hub.normalize_workspace_id(TENANT_ID) == TENANT_ID
    for invalid in ("", "Sales Space", "-sales", "sales_1", "x" * 65):
        with pytest.raises(ValueError):
            meta_hub.normalize_workspace_id(invalid)
    assert meta_hub.workspace_origin("https://Workspace.Example.Test:443/settings?a=1") == (
        "https://workspace.example.test"
    )
    assert meta_hub.workspace_origin("http://localhost:8000/hub/") == "http://localhost:8000"
    for invalid in ("", "hub.example.test", "ftp://hub.example.test", "https://user:pw@hub.example.test"):
        assert meta_hub.workspace_origin(invalid) == ""


def test_handoff_url_is_connect_plus_a_vnh1_token(hub_env, monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", WORKSPACE_ORIGIN)
    issued_at = 1_800_000_000
    url = meta_hub.handoff_url(
        workspace_id="sales",
        workspace_origin=WORKSPACE_ORIGIN,
        mode="coexistence",
        expires_at=issued_at + 600,
        now=issued_at,
    )
    assert url.startswith(HUB_URL + "/connect?handoff=vnh1.")
    parts = urlsplit(url)
    assert parts.path == "/connect"
    query = parse_qs(parts.query)
    assert list(query) == ["handoff"]
    token = query["handoff"][0]
    claims = meta_hub.verify_handoff_token(token, HUB_SECRET, now=issued_at + 1)
    assert token == _hub_style_handoff_token(
        workspace_id="sales",
        mode="coexistence",
        nonce=claims["nonce"],
        issued_at=issued_at,
        expires_at=issued_at + 600,
    )
    assert claims["workspace_origin"] == WORKSPACE_ORIGIN
    assert claims["mode"] == "coexistence"
    assert ACCESS_TOKEN not in url


def test_handoff_url_is_empty_without_hub_configuration(monkeypatch):
    monkeypatch.delenv("META_HUB_URL", raising=False)
    monkeypatch.delenv("META_HUB_SHARED_SECRET", raising=False)
    assert (
        meta_hub.handoff_url(
            workspace_id="sales", workspace_origin=WORKSPACE_ORIGIN, expires_at=1_800_000_600, now=1_800_000_000
        )
        == ""
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"workspace_id": "Not A Slug"},
        {"workspace_origin": "https://workspace.example.test/settings"},
        {"workspace_origin": "workspace.example.test"},
        {"mode": "whatsapp"},
        {"nonce": "short"},
        {"expires_at": 1_800_000_030},  # shorter than the Hub's minimum (60 s)
        {"expires_at": 1_800_001_000},  # longer than the Hub's maximum (900 s)
    ],
)
def test_handoff_url_rejects_invalid_claims(hub_env, overrides):
    with pytest.raises(ValueError):
        meta_hub.handoff_url(
            **{
                "workspace_id": "sales",
                "workspace_origin": WORKSPACE_ORIGIN,
                "expires_at": 1_800_000_600,
                "now": 1_800_000_000,
                **overrides,
            }
        )


def test_hub_credentials_envelope_matches_the_hub_derivation():
    document = {
        "access_token": ACCESS_TOKEN,
        "token_expires_at": "2027-02-12T00:00:00Z",
        "channel": "whatsapp",
        "asset_id": PHONE_NUMBER_ID,
    }
    ciphertext = _hub_style_credentials(document)
    assert ACCESS_TOKEN not in ciphertext
    assert meta_hub.decrypt_hub_credentials(ciphertext, HUB_SECRET) == document
    with pytest.raises(meta_hub.HubCredentialsError):
        meta_hub.decrypt_hub_credentials(ciphertext, "another-secret-0123456789abcdef")
    with pytest.raises(meta_hub.HubCredentialsError):
        meta_hub.decrypt_hub_credentials("not-a-fernet-token", HUB_SECRET)


# ---------------------------------------------------------------------------
# POST /api/meta/webhook — both modes
# ---------------------------------------------------------------------------


def test_direct_webhook_still_verifies_with_the_app_secret(
    hub_env, ingested, monkeypatch
):
    client, routes = _client(monkeypatch)
    monkeypatch.setenv("META_APP_SECRET", APP_SECRET)
    monkeypatch.setattr(routes, "_webhook_tenant", lambda payload: None)
    raw = _raw()
    response = client.post(
        "/api/meta/webhook",
        content=raw,
        headers={"X-Hub-Signature-256": meta_hub.direct_signature(APP_SECRET, raw)},
    )
    assert response.status_code == 200
    assert response.json()["received"] is True
    assert ingested == [DELIVERY]


def test_direct_webhook_rejects_a_wrong_signature_even_with_hub_configured(
    hub_env, ingested, monkeypatch
):
    client, routes = _client(monkeypatch)
    monkeypatch.setenv("META_APP_SECRET", APP_SECRET)
    monkeypatch.setattr(routes, "_webhook_tenant", lambda payload: None)
    raw = _raw()
    response = client.post(
        "/api/meta/webhook",
        content=raw,
        headers={"X-Hub-Signature-256": meta_hub.direct_signature("wrong", raw)},
    )
    assert response.status_code == 403
    assert ingested == []


def test_hub_forwarded_delivery_is_accepted(hub_env, ingested, monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(routes, "_webhook_tenant", lambda payload: TENANT_ID)
    raw = _raw()
    response = client.post(
        "/api/meta/webhook",
        content=raw,
        headers={"X-VoiceNow-Hub-Signature": meta_hub.hub_signature(HUB_SECRET, raw)},
    )
    assert response.status_code == 200
    assert ingested == [DELIVERY]


def test_hub_forwarded_delivery_rejects_a_tampered_body(hub_env, ingested, monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(routes, "_webhook_tenant", lambda payload: TENANT_ID)
    signed = _raw()
    response = client.post(
        "/api/meta/webhook",
        content=_raw({"object": "whatsapp_business_account", "entry": []}),
        headers={"X-VoiceNow-Hub-Signature": meta_hub.hub_signature(HUB_SECRET, signed)},
    )
    assert response.status_code == 403
    assert ingested == []


def test_hub_forwarded_delivery_rejects_an_expired_timestamp(hub_env, ingested, monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(routes, "_webhook_tenant", lambda payload: TENANT_ID)
    raw = _raw()
    response = client.post(
        "/api/meta/webhook",
        content=raw,
        headers={
            "X-VoiceNow-Hub-Signature": meta_hub.hub_signature(
                HUB_SECRET, raw, timestamp=int(time.time()) - 301
            )
        },
    )
    assert response.status_code == 403
    assert ingested == []


def test_hub_forwarded_delivery_is_refused_when_unconfigured(ingested, monkeypatch):
    monkeypatch.delenv("META_HUB_URL", raising=False)
    monkeypatch.delenv("META_HUB_SHARED_SECRET", raising=False)
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(routes, "_webhook_tenant", lambda payload: TENANT_ID)
    raw = _raw()
    response = client.post(
        "/api/meta/webhook",
        content=raw,
        headers={"X-VoiceNow-Hub-Signature": meta_hub.hub_signature(HUB_SECRET, raw)},
    )
    assert response.status_code == 403
    assert ingested == []


def test_a_direct_header_never_falls_back_to_the_hub_key(hub_env, ingested, monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(routes, "_webhook_tenant", lambda payload: TENANT_ID)
    monkeypatch.setenv("META_APP_SECRET", APP_SECRET)
    raw = _raw()
    response = client.post(
        "/api/meta/webhook",
        content=raw,
        headers={
            "X-Hub-Signature-256": meta_hub.direct_signature("wrong-secret", raw),
            "X-VoiceNow-Hub-Signature": meta_hub.hub_signature(HUB_SECRET, raw),
        },
    )
    assert response.status_code == 403
    assert ingested == []


def test_a_webhook_without_any_signature_is_refused(hub_env, ingested, monkeypatch):
    client, _routes = _client(monkeypatch)
    response = client.post("/api/meta/webhook", content=_raw())
    assert response.status_code == 403
    assert ingested == []


def test_a_signed_but_invalid_json_delivery_is_400(hub_env, ingested, monkeypatch):
    client, _routes = _client(monkeypatch)
    raw = b"not-json"
    response = client.post(
        "/api/meta/webhook",
        content=raw,
        headers={"X-VoiceNow-Hub-Signature": meta_hub.hub_signature(HUB_SECRET, raw)},
    )
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# POST /api/integrations/meta/hub-bind
# ---------------------------------------------------------------------------


def _legacy_bind_body(**overrides) -> dict:
    payload = {
        "tenant_id": TENANT_ID,
        "waba_id": WABA_ID,
        "phone_number_id": PHONE_NUMBER_ID,
        "access_token": ACCESS_TOKEN,
        "app_id": "4444444444",
        "verify_token": "verify-me",
        "mode": "standard",
    }
    payload.update(overrides)
    return payload


def _hub_bind_body(**overrides) -> dict:
    """The exact envelope ``voicenow-meta-hub`` posts to ``hub-bind``."""
    document = {
        "access_token": ACCESS_TOKEN,
        "token_expires_at": "2027-02-12T00:00:00Z",
        "channel": "whatsapp",
        "asset_id": PHONE_NUMBER_ID,
    }
    payload = {
        "workspace_id": TENANT_ID,
        "channel": "whatsapp",
        "asset_id": PHONE_NUMBER_ID,
        "waba_id": WABA_ID,
        "phone_number_id": PHONE_NUMBER_ID,
        "display_phone_number": "+1 202-555-0100",
        "mode": "standard",
        "granted_scopes": [
            "whatsapp_business_management",
            "whatsapp_business_messaging",
        ],
        "token_expires_at": "2027-02-12T00:00:00Z",
        "credentials_key": "v1",
        "credentials": _hub_style_credentials(document),
        "issued_at": "2026-12-14T00:00:00Z",
        "nonce": "n" * 24,
    }
    payload.update(overrides)
    return payload


def _post_bind(client, payload, secret=HUB_SECRET, header=None):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    return client.post(
        "/api/integrations/meta/hub-bind",
        content=raw,
        headers={
            "X-VoiceNow-Hub-Signature": header
            or meta_hub.hub_signature(secret, raw, timestamp=int(time.time()))
        },
    )


def _patch_save(monkeypatch):
    called: dict = {}
    calls: list[str] = []

    def fake_save(tenant_id, **kwargs):
        calls.append(tenant_id)
        called["tenant"] = tenant_id
        called.update(kwargs)
        return {"connected": True}

    monkeypatch.setattr(meta_channel, "save_hub_binding", fake_save)
    return called, calls


def test_hub_bind_is_refused_when_unconfigured(monkeypatch):
    for name in ("META_HUB_URL", "META_HUB_SHARED_SECRET"):
        monkeypatch.delenv(name, raising=False)
    client, _routes = _client(monkeypatch)
    called, calls = _patch_save(monkeypatch)
    assert _post_bind(client, _hub_bind_body()).status_code == 403
    assert calls == [] and called == {}


def test_hub_bind_rejects_an_invalid_signature(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    _called, calls = _patch_save(monkeypatch)
    response = _post_bind(client, _hub_bind_body(), secret="another-secret-0123456789abcdef")
    assert response.status_code == 403
    assert calls == []


def test_hub_bind_rejects_a_tampered_payload(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    _called, calls = _patch_save(monkeypatch)
    signed = json.dumps(_hub_bind_body(), separators=(",", ":")).encode()
    tampered = json.dumps(
        _hub_bind_body(phone_number_id="9999999999"), separators=(",", ":")
    ).encode()
    response = client.post(
        "/api/integrations/meta/hub-bind",
        content=tampered,
        headers={"X-VoiceNow-Hub-Signature": meta_hub.hub_signature(HUB_SECRET, signed)},
    )
    assert response.status_code == 403
    assert calls == []


def test_hub_bind_decrypts_the_hub_credentials_envelope(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    called, calls = _patch_save(monkeypatch)
    body = _hub_bind_body()
    response = _post_bind(client, body)
    assert response.status_code == 200, response.text
    assert calls == [TENANT_ID]
    assert called["tenant"] == TENANT_ID
    assert called["waba_id"] == WABA_ID
    assert called["phone_number_id"] == PHONE_NUMBER_ID
    assert called["access_token"] == ACCESS_TOKEN
    assert called["mode"] == "standard"
    assert called["app_id"] is None and called["verify_token"] is None
    result = response.json()
    assert result["bound"] is True
    assert result["tenant_id"] == TENANT_ID
    assert result["connected"] is True
    # Neither the plaintext token nor the envelope ciphertext is echoed back.
    assert ACCESS_TOKEN not in response.text
    assert body["credentials"] not in response.text
    assert "credentials" not in result


def test_hub_bind_maps_a_configured_workspace_slug(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    called, _calls = _patch_save(monkeypatch)
    monkeypatch.setenv("META_HUB_WORKSPACE_ID", "Workspace")
    monkeypatch.setenv("META_HUB_DEFAULT_TENANT_ID", TENANT_ID)
    response = _post_bind(client, _hub_bind_body(workspace_id=WORKSPACE_SLUG))
    assert response.status_code == 200, response.text
    assert called["tenant"] == TENANT_ID


def test_hub_bind_slug_falls_back_to_the_webchat_tenant(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    called, _calls = _patch_save(monkeypatch)
    monkeypatch.setenv("META_HUB_WORKSPACE_ID", WORKSPACE_SLUG)
    monkeypatch.setenv("WEBCHAT_TENANT_ID", OTHER_TENANT_ID)
    response = _post_bind(client, _hub_bind_body(workspace_id=WORKSPACE_SLUG))
    assert response.status_code == 200, response.text
    assert called["tenant"] == OTHER_TENANT_ID


def test_hub_bind_rejects_an_unknown_workspace_slug(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    _called, calls = _patch_save(monkeypatch)
    monkeypatch.setenv("META_HUB_WORKSPACE_ID", WORKSPACE_SLUG)
    monkeypatch.setenv("META_HUB_DEFAULT_TENANT_ID", TENANT_ID)
    response = _post_bind(client, _hub_bind_body(workspace_id="ghost"))
    assert response.status_code == 422
    assert calls == []


def test_hub_bind_rejects_a_slug_without_a_configured_tenant(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    _called, calls = _patch_save(monkeypatch)
    monkeypatch.setenv("META_HUB_WORKSPACE_ID", WORKSPACE_SLUG)
    response = _post_bind(client, _hub_bind_body(workspace_id=WORKSPACE_SLUG))
    assert response.status_code == 422
    assert calls == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"channel": "messenger"},
        {"credentials_key": "v2"},
        {"credentials": "not-a-fernet-token"},
        {"credentials": ""},
        {"workspace_id": "Not A Slug"},
        {"waba_id": ""},
        {"phone_number_id": ""},
        {"mode": "social"},
        {"mode": 7},
    ],
)
def test_hub_bind_rejects_invalid_envelopes(hub_env, monkeypatch, overrides):
    client, _routes = _client(monkeypatch)
    _called, calls = _patch_save(monkeypatch)
    response = _post_bind(client, _hub_bind_body(**overrides))
    assert response.status_code in (400, 422)
    assert calls == []


def test_hub_bind_rejects_credentials_encrypted_with_another_secret(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    _called, calls = _patch_save(monkeypatch)
    document = {
        "access_token": ACCESS_TOKEN,
        "token_expires_at": "2027-02-12T00:00:00Z",
        "channel": "whatsapp",
        "asset_id": PHONE_NUMBER_ID,
    }
    other = _hub_style_credentials(document, secret="another-secret-0123456789abcdef")
    response = _post_bind(client, _hub_bind_body(credentials=other))
    assert response.status_code == 422
    assert calls == []


@pytest.mark.parametrize(
    "document",
    [
        {"access_token": ACCESS_TOKEN, "channel": "instagram", "asset_id": PHONE_NUMBER_ID},
        {"access_token": ACCESS_TOKEN, "channel": "whatsapp", "asset_id": "9999999999"},
        {"access_token": "", "channel": "whatsapp", "asset_id": PHONE_NUMBER_ID},
        {"channel": "whatsapp", "asset_id": PHONE_NUMBER_ID},
    ],
)
def test_hub_bind_rejects_mismatched_or_empty_credentials(hub_env, monkeypatch, document):
    client, _routes = _client(monkeypatch)
    _called, calls = _patch_save(monkeypatch)
    response = _post_bind(
        client, _hub_bind_body(credentials=_hub_style_credentials(document))
    )
    assert response.status_code == 422
    assert calls == []


def test_legacy_plaintext_hub_bind_still_works(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    called, _calls = _patch_save(monkeypatch)
    response = _post_bind(client, _legacy_bind_body())
    assert response.status_code == 200
    assert called["tenant"] == TENANT_ID
    assert called["access_token"] == ACCESS_TOKEN
    assert called["app_id"] == "4444444444"
    assert called["verify_token"] == "verify-me"
    assert ACCESS_TOKEN not in response.text


@pytest.mark.parametrize(
    "overrides",
    [
        {"tenant_id": "not-a-uuid"},
        {"waba_id": ""},
        {"phone_number_id": ""},
        {"access_token": ""},
        {"mode": 7},
    ],
)
def test_hub_bind_rejects_invalid_legacy_payloads(hub_env, monkeypatch, overrides):
    client, _routes = _client(monkeypatch)
    _called, calls = _patch_save(monkeypatch)
    response = _post_bind(client, _legacy_bind_body(**overrides))
    assert response.status_code in (400, 422)
    assert calls == []


def test_save_hub_binding_encrypts_the_token_and_marks_the_hub_source(hub_env, monkeypatch):
    monkeypatch.setenv("META_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    captured: list[str] = []

    def fake_query(sql: str) -> str:
        captured.append(sql)
        return TENANT_ID

    monkeypatch.setattr(meta_channel, "query", fake_query)
    monkeypatch.setattr(meta_channel, "_register_binding", lambda *a, **k: None)
    monkeypatch.setattr(meta_channel, "public_status", lambda tenant_id: {"connected": True})
    status = meta_channel.save_hub_binding(
        TENANT_ID,
        waba_id=WABA_ID,
        phone_number_id=PHONE_NUMBER_ID,
        access_token=ACCESS_TOKEN,
        app_id="4444444444",
        verify_token="verify-me",
    )
    assert status == {"connected": True}
    sql = captured[0]
    assert "EAAG-super-secret-access-token" not in sql
    assert "'hub'" in sql
    assert meta_channel.literal("verify-me") in sql
    import re

    literals = re.findall(r"convert_from\(decode\('([0-9a-f]+)','hex'\),'UTF8'\)", sql)
    cipher = Fernet(meta_channel.os.environ["META_TOKEN_ENCRYPTION_KEY"].encode())
    assert cipher.decrypt(bytes.fromhex(literals[0])).decode() == ACCESS_TOKEN


def test_save_hub_binding_refuses_when_hub_mode_is_off(monkeypatch):
    monkeypatch.delenv("META_HUB_URL", raising=False)
    monkeypatch.delenv("META_HUB_SHARED_SECRET", raising=False)
    with pytest.raises(HTTPException) as exc:
        meta_channel.save_hub_binding(
            TENANT_ID,
            waba_id=WABA_ID,
            phone_number_id=PHONE_NUMBER_ID,
            access_token=ACCESS_TOKEN,
        )
    assert exc.value.status_code == 409


# ---------------------------------------------------------------------------
# GET /api/integrations/meta/hub-handoff
# ---------------------------------------------------------------------------


def _handoff_claims(client, path="/api/integrations/meta/hub-handoff", **kwargs):
    response = client.get(path, **kwargs)
    assert response.status_code == 200, response.text
    body = response.json()
    url = urlsplit(body["url"])
    assert url.path == "/connect"
    query = parse_qs(url.query)
    assert list(query) == ["handoff"]
    return body, meta_hub.verify_handoff_token(query["handoff"][0], HUB_SECRET)


def test_hub_handoff_is_owner_only(hub_env, monkeypatch):
    client, routes = _client(monkeypatch)

    def forbidden(request):
        raise HTTPException(status_code=403, detail="owner access required")

    monkeypatch.setattr(routes, "_owner", forbidden)
    assert client.get("/api/integrations/meta/hub-handoff").status_code == 403


def test_hub_handoff_returns_a_signed_short_lived_vnh1_url(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", WORKSPACE_ORIGIN)
    body, claims = _handoff_claims(client)
    assert body["configured"] is True
    assert body["expires_in"] == meta_hub.HANDOFF_TTL_SECONDS
    assert body["workspace_id"] == TENANT_ID
    assert body["mode"] == "standard"
    assert claims["workspace_id"] == TENANT_ID
    assert claims["workspace_origin"] == WORKSPACE_ORIGIN
    assert claims["mode"] == "standard"
    expires_at = int(
        datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00")).timestamp()
    )
    assert claims["exp"] == expires_at
    assert expires_at > int(time.time())
    assert body["url"].startswith(HUB_URL + "/connect?")


def test_hub_handoff_accepts_a_validated_mode(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", WORKSPACE_ORIGIN)
    body, claims = _handoff_claims(
        client, path="/api/integrations/meta/hub-handoff?mode=coexistence"
    )
    assert body["mode"] == "coexistence"
    assert claims["mode"] == "coexistence"


@pytest.mark.parametrize("mode", ["messenger", "", "whatsapp"])
def test_hub_handoff_rejects_an_unknown_mode(hub_env, monkeypatch, mode):
    client, _routes = _client(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", WORKSPACE_ORIGIN)
    response = client.get(f"/api/integrations/meta/hub-handoff?mode={mode}")
    assert response.status_code == 422


def test_hub_handoff_uses_the_configured_workspace_identity(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    monkeypatch.setenv("META_HUB_WORKSPACE_ID", "Sales")
    monkeypatch.setenv(
        "META_HUB_WORKSPACE_ORIGIN", "https://Workspace.Example.TEST:443/settings"
    )
    body, claims = _handoff_claims(client)
    assert body["workspace_id"] == "sales"
    assert claims["workspace_id"] == "sales"
    assert claims["workspace_origin"] == "https://workspace.example.test"


def test_hub_handoff_falls_back_to_the_request_origin(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    _body, claims = _handoff_claims(client)
    assert claims["workspace_origin"] == "http://testserver"


def test_hub_handoff_refuses_an_invalid_pinned_origin(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    monkeypatch.setenv("META_HUB_WORKSPACE_ORIGIN", "not-a-url")
    assert client.get("/api/integrations/meta/hub-handoff").status_code == 503


def test_hub_handoff_refuses_an_invalid_pinned_workspace_id(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    monkeypatch.setenv("META_HUB_WORKSPACE_ID", "Bad Slug!")
    assert client.get("/api/integrations/meta/hub-handoff").status_code == 503


def test_hub_handoff_is_404_when_unconfigured(monkeypatch):
    for name in ("META_HUB_URL", "META_HUB_SHARED_SECRET"):
        monkeypatch.delenv(name, raising=False)
    client, _routes = _client(monkeypatch)
    assert client.get("/api/integrations/meta/hub-handoff").status_code == 404


def test_public_status_exposes_hub_capabilities_even_when_byo_is_off(
    hub_env, monkeypatch
):
    monkeypatch.setenv("META_BYO_ENABLED", "0")
    monkeypatch.setenv("META_COEXISTENCE_ENABLED", "1")
    monkeypatch.setattr(meta_channel, "query", lambda sql: "")
    status = meta_channel.public_status(TENANT_ID)
    assert status["enabled"] is True
    assert status["byo_enabled"] is False
    assert status["hub_configured"] is True
    assert status["coexistence_enabled"] is True

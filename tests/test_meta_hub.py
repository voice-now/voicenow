"""Hub-forwarded Meta webhooks: dual-mode HMAC, hub binding and handoff link.

No database and no network: the route seams and the credential store are
patched at their module boundary, and every signature is built with the same
helper the external Hub uses.
"""

from __future__ import annotations

import json
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from src import meta_channel, meta_hub, meta_events

TENANT_ID = "11111111-1111-1111-1111-111111111111"
OWNER_ID = "99999999-9999-9999-9999-999999999999"
HUB_URL = "https://hub.example.test"
HUB_SECRET = "hub-shared-secret-0123456789abcdef"
APP_SECRET = "meta-app-secret-for-direct-mode"
ACCESS_TOKEN = "EAAG-super-secret-access-token"

DELIVERY = {
    "object": "whatsapp_business_account",
    "entry": [{"id": "1234567890", "changes": [{"field": "messages", "value": {}}]}],
}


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
    monkeypatch.delenv("META_APP_SECRET", raising=False)
    monkeypatch.delenv("META_WEBHOOK_VERIFY_TOKEN", raising=False)


@pytest.fixture()
def ingested(monkeypatch):
    calls: list[dict] = []

    async def fake_ingest(body):
        calls.append(dict(body))
        return {"received": True, "results": []}

    monkeypatch.setattr(meta_events, "ingest_async", fake_ingest)
    return calls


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


def test_handoff_url_is_signed_and_short_lived(hub_env, monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://app.example.test")
    expires_at = int(time.time()) + 600
    url = meta_hub.handoff_url(
        tenant_id=TENANT_ID,
        owner_id=OWNER_ID,
        expires_at=expires_at,
        return_to="https://app.example.test",
    )
    parts = urlsplit(url)
    assert url.startswith(HUB_URL + "/connect?")
    query = parse_qs(parts.query)
    assert query["tenant_id"] == [TENANT_ID]
    assert query["expires_at"] == [str(expires_at)]
    assert query["return_to"] == ["https://app.example.test"]
    assert query["sig"] == [
        meta_hub.handoff_signature(
            HUB_SECRET,
            tenant_id=TENANT_ID,
            owner_id=OWNER_ID,
            expires_at=expires_at,
            return_to="https://app.example.test",
        )
    ]
    assert ACCESS_TOKEN not in url


def test_handoff_url_is_empty_without_hub_configuration(monkeypatch):
    monkeypatch.delenv("META_HUB_URL", raising=False)
    monkeypatch.delenv("META_HUB_SHARED_SECRET", raising=False)
    assert meta_hub.handoff_url(tenant_id=TENANT_ID, owner_id=OWNER_ID, expires_at=1) == ""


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


def _bind_body(**overrides) -> dict:
    payload = {
        "tenant_id": TENANT_ID,
        "waba_id": "2222222222",
        "phone_number_id": "3333333333",
        "access_token": ACCESS_TOKEN,
        "app_id": "4444444444",
        "verify_token": "verify-me",
        "mode": "standard",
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


def test_hub_bind_is_refused_when_unconfigured(monkeypatch):
    for name in ("META_HUB_URL", "META_HUB_SHARED_SECRET"):
        monkeypatch.delenv(name, raising=False)
    client, _routes = _client(monkeypatch)
    called: list = []
    monkeypatch.setattr(
        meta_channel, "save_hub_binding", lambda *a, **k: called.append((a, k)) or {}
    )
    assert _post_bind(client, _bind_body()).status_code == 403
    assert called == []


def test_hub_bind_rejects_an_invalid_signature(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    called: list = []
    monkeypatch.setattr(
        meta_channel, "save_hub_binding", lambda *a, **k: called.append((a, k)) or {}
    )
    response = _post_bind(client, _bind_body(), secret="another-secret-0123456789abcdef")
    assert response.status_code == 403
    assert called == []


def test_hub_bind_rejects_a_tampered_payload(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    called: list = []
    monkeypatch.setattr(
        meta_channel, "save_hub_binding", lambda *a, **k: called.append((a, k)) or {}
    )
    signed = json.dumps(_bind_body(), separators=(",", ":")).encode()
    tampered = json.dumps(_bind_body(access_token="EAAG-other"), separators=(",", ":")).encode()
    response = client.post(
        "/api/integrations/meta/hub-bind",
        content=tampered,
        headers={"X-VoiceNow-Hub-Signature": meta_hub.hub_signature(HUB_SECRET, signed)},
    )
    assert response.status_code == 403
    assert called == []


def test_hub_bind_upserts_the_encrypted_binding(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    called: dict = {}

    def fake_save(tenant_id, **kwargs):
        called["tenant"] = tenant_id
        called.update(kwargs)
        return {"connected": True}

    monkeypatch.setattr(meta_channel, "save_hub_binding", fake_save)
    response = _post_bind(client, _bind_body())
    assert response.status_code == 200
    body = response.json()
    assert body["bound"] is True
    assert body["tenant_id"] == TENANT_ID
    assert body["phone_number_id"] == "3333333333"
    assert body["connected"] is True
    assert called["tenant"] == TENANT_ID
    assert called["waba_id"] == "2222222222"
    assert called["phone_number_id"] == "3333333333"
    assert called["access_token"] == ACCESS_TOKEN
    assert called["app_id"] == "4444444444"
    assert called["verify_token"] == "verify-me"
    # The access token is never echoed back to the Hub.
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
def test_hub_bind_rejects_invalid_payloads(hub_env, monkeypatch, overrides):
    client, _routes = _client(monkeypatch)
    called: list = []
    monkeypatch.setattr(
        meta_channel, "save_hub_binding", lambda *a, **k: called.append((a, k)) or {}
    )
    response = _post_bind(client, _bind_body(**overrides))
    assert response.status_code in (400, 422)
    assert called == []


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
        waba_id="2222222222",
        phone_number_id="3333333333",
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
            waba_id="2222222222",
            phone_number_id="3333333333",
            access_token=ACCESS_TOKEN,
        )
    assert exc.value.status_code == 409


# ---------------------------------------------------------------------------
# GET /api/integrations/meta/hub-handoff
# ---------------------------------------------------------------------------


def test_hub_handoff_is_owner_only(hub_env, monkeypatch):
    client, routes = _client(monkeypatch)

    def forbidden(request):
        raise HTTPException(status_code=403, detail="owner access required")

    monkeypatch.setattr(routes, "_owner", forbidden)
    assert client.get("/api/integrations/meta/hub-handoff").status_code == 403


def test_hub_handoff_returns_a_signed_short_lived_url(hub_env, monkeypatch):
    client, _routes = _client(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://app.example.test")
    response = client.get("/api/integrations/meta/hub-handoff")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["configured"] is True
    assert body["expires_in"] == meta_hub.HANDOFF_TTL_SECONDS
    query = parse_qs(urlsplit(body["url"]).query)
    expires_at = int(query["expires_at"][0])
    assert expires_at > int(time.time())
    assert query["sig"] == [
        meta_hub.handoff_signature(
            HUB_SECRET,
            tenant_id=TENANT_ID,
            owner_id=OWNER_ID,
            expires_at=expires_at,
            return_to="https://app.example.test",
        )
    ]


def test_hub_handoff_is_404_when_unconfigured(monkeypatch):
    for name in ("META_HUB_URL", "META_HUB_SHARED_SECRET"):
        monkeypatch.delenv(name, raising=False)
    client, _routes = _client(monkeypatch)
    assert client.get("/api/integrations/meta/hub-handoff").status_code == 404

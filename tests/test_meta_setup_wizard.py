"""Self-hosted BYO Meta onboarding wizard + provider status (Step 1C).

The tests never touch a real database, Meta Graph API, or the network:
``meta_channel.query`` and ``_fetch_phone_profile`` are patched at their
module boundaries, mirroring the production call sites.
"""

from __future__ import annotations

import json
import socket
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from src import meta_channel

TENANT_ID = "11111111-1111-1111-1111-111111111111"
APP_ID = "123456789012345"
WABA_ID = "222222222222222"
PHONE_ID = "333333333333333"
ACCESS_TOKEN = "EAAG-super-secret-system-user-token"
VERIFY_TOKEN = "voice-now-verify-token"


def _fernet_key() -> str:
    return Fernet.generate_key().decode()


@pytest.fixture()
def encryption_key(monkeypatch):
    monkeypatch.setenv("META_TOKEN_ENCRYPTION_KEY", _fernet_key())


@pytest.fixture()
def captured(monkeypatch):
    """Capture SQL and keep the vault status query out of the assertions."""
    calls: list[str] = []

    def fake_query(sql: str) -> str:
        calls.append(sql)
        return f"{TENANT_ID}"

    monkeypatch.setattr(meta_channel, "query", fake_query)
    monkeypatch.setattr(meta_channel, "_register_binding", lambda *a, **k: None)
    monkeypatch.setattr(
        meta_channel,
        "public_status",
        lambda tenant_id: {"connected": True, "phone_number_id": PHONE_ID},
    )
    return calls


def _save(**overrides):
    kwargs = {
        "app_id": APP_ID,
        "waba_id": WABA_ID,
        "phone_number_id": PHONE_ID,
        "access_token": ACCESS_TOKEN,
        "verify_token": VERIFY_TOKEN,
        "mode": "standard",
    }
    kwargs.update(overrides)
    return meta_channel.save_byo_binding(TENANT_ID, **kwargs)


# -- BYO binding ------------------------------------------------------------


def test_byo_enabled_by_default_and_can_be_disabled(monkeypatch):
    monkeypatch.delenv("META_BYO_ENABLED", raising=False)
    assert meta_channel.byo_enabled() is True
    monkeypatch.setenv("META_BYO_ENABLED", "0")
    assert meta_channel.byo_enabled() is False
    monkeypatch.setenv("META_BYO_ENABLED", "false")
    assert meta_channel.byo_enabled() is False


def test_save_byo_binding_does_not_require_tech_provider(monkeypatch, encryption_key, captured):
    monkeypatch.delenv("META_TECH_PROVIDER_APPROVED", raising=False)
    status = _save()
    assert status["connected"] is True
    sql = "\n".join(captured)
    assert ACCESS_TOKEN not in sql, "plain access token must never reach SQL"
    assert meta_channel.literal(APP_ID) in sql
    assert WABA_ID in sql and PHONE_ID in sql
    assert meta_channel.literal(VERIFY_TOKEN) in sql
    assert "'byo'" in sql
    assert "encrypted_token" in sql


def test_save_byo_binding_encrypts_and_roundtrips(monkeypatch, encryption_key):
    captured_sql: list[str] = []

    def fake_query(sql: str) -> str:
        captured_sql.append(sql)
        return TENANT_ID

    monkeypatch.setattr(meta_channel, "query", fake_query)
    monkeypatch.setattr(meta_channel, "_register_binding", lambda *a, **k: None)
    monkeypatch.setattr(meta_channel, "public_status", lambda tenant_id: {"connected": True})
    _save()
    sql = captured_sql[0]
    # extract the hex literal of the encrypted token and prove it decrypts to the token
    import re

    hex_literals = re.findall(r"convert_from\(decode\('([0-9a-f]+)','hex'\),'UTF8'\)", sql)
    assert hex_literals
    # The encrypted System User token is the first hex literal in the INSERT.
    cipher = Fernet(meta_channel.os.environ["META_TOKEN_ENCRYPTION_KEY"].encode())
    assert cipher.decrypt(bytes.fromhex(hex_literals[0])).decode() == ACCESS_TOKEN
    assert all(ACCESS_TOKEN != bytes.fromhex(value).decode() for value in hex_literals)


@pytest.mark.parametrize(
    "overrides",
    [
        {"app_id": "not-a-number"},
        {"app_id": ""},
        {"waba_id": "abc"},
        {"phone_number_id": "' OR 1=1--"},
        {"access_token": "   "},
        {"mode": "qr"},
        {"verify_token": "line\nbreak"},
        {"verify_token": "x" * 300},
    ],
)
def test_save_byo_binding_rejects_invalid_input(encryption_key, overrides):
    with pytest.raises(HTTPException) as exc:
        _save(**overrides)
    assert exc.value.status_code == 422


def test_save_byo_binding_respects_disable_flag(monkeypatch, encryption_key):
    monkeypatch.setenv("META_BYO_ENABLED", "0")
    with pytest.raises(HTTPException) as exc:
        _save()
    assert exc.value.status_code == 409


def test_missing_encryption_key_has_clear_error(monkeypatch):
    monkeypatch.delenv("META_TOKEN_ENCRYPTION_KEY", raising=False)
    with pytest.raises(HTTPException) as exc:
        _save()
    assert exc.value.status_code == 503
    assert "META_TOKEN_ENCRYPTION_KEY" in str(exc.value.detail)
    assert "not set" in str(exc.value.detail)


def test_invalid_encryption_key_has_clear_error(monkeypatch):
    monkeypatch.setenv("META_TOKEN_ENCRYPTION_KEY", "not-a-fernet-key")
    with pytest.raises(HTTPException) as exc:
        _save()
    assert exc.value.status_code == 503
    assert "invalid" in str(exc.value.detail)


def test_save_byo_binding_reports_phone_conflict(monkeypatch, encryption_key):
    def fake_query(sql: str) -> str:
        if "INSERT INTO public.meta_channels" in sql:
            raise HTTPException(503, "official channel store unavailable")
        return "1"

    monkeypatch.setattr(meta_channel, "query", fake_query)
    with pytest.raises(HTTPException) as exc:
        _save()
    assert exc.value.status_code == 409
    assert "phone already bound" in str(exc.value.detail)


def test_byo_metadata_returns_non_secret_configuration(monkeypatch):
    payload = (
        '{"waba_id":"222","phone_number_id":"333","app_id":"123",'
        '"verify_token":"vt","source":"byo","mode":"standard"}'
    )
    monkeypatch.setattr(meta_channel, "query", lambda sql: payload)
    metadata = meta_channel.byo_metadata(TENANT_ID)
    assert metadata is not None
    assert metadata["app_id"] == "123"
    assert metadata["verify_token"] == "vt"
    assert metadata["mode"] == "standard"
    assert "access_token" not in metadata
    assert "encrypted_token" not in metadata


def test_public_status_exposes_byo_capability(monkeypatch):
    monkeypatch.setattr(meta_channel, "query", lambda sql: "")
    monkeypatch.delenv("META_TECH_PROVIDER_APPROVED", raising=False)
    monkeypatch.delenv("META_BYO_ENABLED", raising=False)
    status = meta_channel.public_status(TENANT_ID)
    assert status["enabled"] is True
    assert status["byo_enabled"] is True


# -- HTTP routes ------------------------------------------------------------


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
    marks: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        routes.meta_channel,
        "mark_binding_verified",
        lambda tenant_id, *, verified: marks.append((tenant_id, verified)),
    )
    routes._test_verified_marks = marks
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app), routes


def test_save_endpoint_returns_webhook_readiness_without_token(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(routes.meta_channel, "save_byo_binding", lambda tid, **kw: {"connected": True})
    monkeypatch.setattr(
        routes.meta_channel,
        "byo_metadata",
        lambda tid: {"verify_token": VERIFY_TOKEN, "app_id": APP_ID},
    )
    monkeypatch.setenv("META_WEBHOOK_VERIFY_TOKEN", VERIFY_TOKEN)
    monkeypatch.setenv("META_APP_SECRET", "app-secret")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://voice.example.test")
    response = client.post(
        "/api/integrations/meta/byo/save",
        json={
            "app_id": APP_ID,
            "waba_id": WABA_ID,
            "phone_number_id": PHONE_ID,
            "access_token": ACCESS_TOKEN,
            "verify_token": VERIFY_TOKEN,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["saved"] is True
    assert body["webhook_url"] == "https://voice.example.test/api/meta/webhook"
    assert body["webhook_ready"] is True
    assert body["verify_token_check"] == {"configured": True, "matches": True}
    assert ACCESS_TOKEN not in response.text


def test_save_endpoint_rejects_missing_fields(monkeypatch):
    client, _ = _client(monkeypatch)
    response = client.post("/api/integrations/meta/byo/save", json={"app_id": APP_ID})
    assert response.status_code == 422
    assert "access_token" not in response.text


def test_verify_endpoint_success(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(
        routes.meta_channel,
        "byo_metadata",
        lambda tid: {"verify_token": VERIFY_TOKEN, "app_id": APP_ID},
    )
    monkeypatch.setattr(
        routes.meta_channel, "channel_credentials", lambda tid: ("waba", PHONE_ID, ACCESS_TOKEN)
    )
    monkeypatch.setattr(
        routes,
        "_fetch_phone_profile",
        lambda phone, token: {
            "display_phone_number": "+62 812 0000 1111",
            "verified_name": "Voice Now Demo",
            "quality_rating": "GREEN",
        },
    )
    monkeypatch.setenv("META_WEBHOOK_VERIFY_TOKEN", VERIFY_TOKEN)
    monkeypatch.setenv("META_APP_SECRET", "app-secret")
    response = client.post("/api/integrations/meta/byo/verify")
    assert response.status_code == 200
    body = response.json()
    assert body["verified"] is True
    assert body["phone_number"] == "+62 812 0000 1111"
    assert body["verified_name"] == "Voice Now Demo"
    assert body["webhook_ready"] is True
    assert body["verify_token_match"] is True
    assert ACCESS_TOKEN not in response.text
    assert routes._test_verified_marks == [(TENANT_ID, True)]


def test_verify_endpoint_reports_graph_401(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(routes.meta_channel, "byo_metadata", lambda tid: {"verify_token": VERIFY_TOKEN})
    monkeypatch.setattr(
        routes.meta_channel, "channel_credentials", lambda tid: ("waba", PHONE_ID, ACCESS_TOKEN)
    )

    def unauthorized(phone: str, token: str):
        request = httpx.Request("GET", "https://graph.facebook.com/v23.0/" + phone)
        response = httpx.Response(401, request=request)
        raise httpx.HTTPStatusError("unauthorized", request=request, response=response)

    monkeypatch.setattr(routes, "_fetch_phone_profile", unauthorized)
    response = client.post("/api/integrations/meta/byo/verify")
    assert response.status_code == 200
    body = response.json()
    assert body["verified"] is False
    assert "401" in body["detail"]
    assert ACCESS_TOKEN not in response.text
    assert routes._test_verified_marks == [(TENANT_ID, False)]


def test_verify_endpoint_reports_network_failure(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(routes.meta_channel, "byo_metadata", lambda tid: {"verify_token": VERIFY_TOKEN})
    monkeypatch.setattr(
        routes.meta_channel, "channel_credentials", lambda tid: ("waba", PHONE_ID, ACCESS_TOKEN)
    )

    def unreachable(phone: str, token: str):
        raise httpx.ConnectError("dns failure")

    monkeypatch.setattr(routes, "_fetch_phone_profile", unreachable)
    response = client.post("/api/integrations/meta/byo/verify")
    assert response.status_code == 200
    body = response.json()
    assert body["verified"] is False
    assert "could not be reached" in body["detail"]
    assert ACCESS_TOKEN not in response.text


def test_verify_endpoint_404_without_binding(monkeypatch):
    client, routes = _client(monkeypatch)
    monkeypatch.setattr(routes.meta_channel, "byo_metadata", lambda tid: None)
    response = client.post("/api/integrations/meta/byo/verify")
    assert response.status_code == 404


def test_provider_status_returns_safe_summary(monkeypatch):
    client, routes = _client(monkeypatch)

    class FakeRegistry:
        def status(self):
            return {
                "llm": {"configured": True, "provider": "OpenAICompatProvider"},
                "stt": {"configured": False, "reason": "not configured"},
                "tts": {"configured": False, "reason": "not configured"},
                "realtime": {"configured": False, "reason": "not configured"},
            }

    monkeypatch.setattr(routes, "get_registry", lambda: FakeRegistry())
    response = client.get("/api/providers/status")
    assert response.status_code == 200
    body = response.json()
    assert body["llm"]["configured"] is True
    assert body["stt"]["configured"] is False
    assert body["env_hints"]["llm"] == ["LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"]
    assert "api_key" not in response.text.lower() or "LLM_API_KEY" in response.text


def _provider_status(configured: dict[str, bool]) -> dict:
    names = {
        "llm": "OpenAICompatProvider",
        "stt": "LocalWhisperSTT",
        "tts": "LocalKokoroTTS",
        "realtime": "QwenRealtimeProvider",
    }
    out = {}
    for kind in ("llm", "stt", "tts", "realtime"):
        if configured.get(kind):
            out[kind] = {
                "configured": True,
                "provider": names[kind],
                "capabilities": {"streaming": True},
            }
        else:
            out[kind] = {
                "configured": False,
                "reason": "raw provider error https://provider.example/secret",
            }
    return out


def _provider_inventory(monkeypatch, configured: dict[str, bool]):
    client, routes = _client(monkeypatch)

    class FakeRegistry:
        def status(self):
            return _provider_status(configured)

    monkeypatch.setattr(routes, "get_registry", lambda: FakeRegistry())
    response = client.get("/api/providers/status")
    assert response.status_code == 200, response.text
    return response.json()


def test_provider_inventory_distinguishes_configured_supported_tested(monkeypatch):
    body = _provider_inventory(
        monkeypatch,
        {"llm": True, "stt": True, "tts": True, "realtime": True},
    )

    chat = body["chat"]
    assert chat["adapter_configured"] is True
    assert chat["catalog_state"] == "not_checked"
    assert chat["inference_state"] == "not_tested"
    assert chat["tested"] is False
    assert chat["legs"]["llm"]["adapter"] == "OpenAICompatProvider"

    voice = body["voice_calls"]
    assert voice["transport"] == {
        "dispatcher": "src.meta_runtime_parts.events.process_event",
        "entry": "src.meta_runtime_parts.calls._process_call",
        "placeholder": "meta_voice.start_call_conversation",
        "placeholder_wired": False,
        "audio_handled": False,
        "media_bridge": "not_implemented",
        "proven": False,
        "ready": False,
        "blocker": "media_bridge_unavailable",
    }
    for path in ("realtime", "cascade"):
        assert voice[path]["adapter_configured"] is True
        assert voice[path]["calls_supported"] is False
        assert voice[path]["available_for_live_calls"] is False
        assert voice[path]["tested"] is False
        assert voice[path]["blocker"] == "media_bridge_unavailable"
        assert voice[path]["missing_legs"] == []
    assert voice["realtime"]["legs"]["realtime"]["adapter"] == "QwenRealtimeProvider"
    assert set(voice["cascade"]["legs"]) == {"stt", "llm", "tts"}

    new_payload = json.dumps({"chat": chat, "voice_calls": voice})
    assert "provider.example" not in new_payload
    assert "raw provider error" not in new_payload


def test_provider_inventory_reports_missing_cascade_legs(monkeypatch):
    body = _provider_inventory(
        monkeypatch,
        {"llm": True, "stt": False, "tts": False, "realtime": False},
    )
    voice = body["voice_calls"]
    assert voice["realtime"]["adapter_configured"] is False
    assert voice["realtime"]["missing_legs"] == ["realtime"]
    assert voice["cascade"]["adapter_configured"] is False
    assert voice["cascade"]["missing_legs"] == ["stt", "tts"]
    assert voice["cascade"]["calls_supported"] is False
    assert voice["cascade"]["available_for_live_calls"] is False


def test_provider_inventory_realtime_config_without_media_bridge(monkeypatch):
    body = _provider_inventory(
        monkeypatch,
        {"llm": False, "stt": False, "tts": False, "realtime": True},
    )
    voice = body["voice_calls"]
    assert voice["realtime"]["adapter_configured"] is True
    assert voice["realtime"]["calls_supported"] is False
    assert voice["realtime"]["available_for_live_calls"] is False
    assert voice["realtime"]["blocker"] == "media_bridge_unavailable"
    assert voice["cascade"]["adapter_configured"] is False


def test_provider_inventory_makes_zero_network_egress(monkeypatch):
    client, _routes = _client(monkeypatch)

    class FakeRegistry:
        def status(self):
            return _provider_status(
                {"llm": True, "stt": True, "tts": True, "realtime": True}
            )

    import src.unified_server_meta_routes as routes

    monkeypatch.setattr(routes, "get_registry", lambda: FakeRegistry())

    def _no_connect(*args, **kwargs):
        raise AssertionError("provider status must not open a socket")

    monkeypatch.setattr(socket, "create_connection", _no_connect)
    monkeypatch.setattr(socket.socket, "connect", _no_connect)
    response = client.get("/api/providers/status")
    assert response.status_code == 200, response.text
    assert response.json()["voice_calls"]["transport"]["ready"] is False


def test_provider_inventory_does_not_expose_url_adapters(monkeypatch):
    client, routes = _client(monkeypatch)
    status = _provider_status(
        {"llm": True, "stt": True, "tts": True, "realtime": True}
    )
    status["llm"]["provider"] = "https://secret.example/provider"

    class FakeRegistry:
        def status(self):
            return status

    monkeypatch.setattr(routes, "get_registry", lambda: FakeRegistry())
    response = client.get("/api/providers/status")
    assert response.status_code == 200
    body = response.json()
    assert body["chat"]["legs"]["llm"]["adapter"] is None
    assert "secret.example" not in json.dumps(body["voice_calls"])
    assert "secret.example" not in json.dumps(body["chat"])


def test_local_loopback_registration_does_not_claim_live_meta_capability(monkeypatch):
    from src import meta_voice
    from src.media.local_call import LocalCallResult

    class Loopback:
        mode = "realtime"
        ready = True

        async def run(self, tenant_id, event):
            return LocalCallResult(True, self.mode, "ok")

    meta_voice.register_local_call_transport(Loopback())
    try:
        body = _provider_inventory(
            monkeypatch,
            {"llm": True, "stt": True, "tts": True, "realtime": True},
        )
    finally:
        meta_voice.reset_seams()
    assert body["voice_calls"]["transport"]["audio_handled"] is False
    assert body["voice_calls"]["transport"]["media_bridge"] == "not_implemented"
    assert body["voice_calls"]["realtime"]["available_for_live_calls"] is False
    assert body["voice_calls"]["cascade"]["available_for_live_calls"] is False


def test_owner_endpoints_require_authentication(monkeypatch):
    import src.unified_server_meta_routes as routes

    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    assert client.post("/api/integrations/meta/byo/save", json={}).status_code == 401
    assert client.post("/api/integrations/meta/byo/verify").status_code == 401
    assert client.get("/api/providers/status").status_code == 401

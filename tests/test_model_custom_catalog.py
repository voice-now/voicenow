"""Owner-configurable "Other" model destinations, catalog fetch and SSRF guard.

Every endpoint is a private ``127.0.0.1`` HTTP server; no test reaches a model
provider or a public DNS name. Custom URLs are accepted here only because the
fixtures pass ``allow_private=True`` (or set the server environment flag
``MODEL_ALLOW_PRIVATE_CUSTOM_URLS=1`` for the route tests); the production
default is exercised explicitly.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from src import install_checks, model_config, model_credentials
from src.model_profiles import ModelSetupError, validate_custom_base_url

TENANT = "11111111-1111-1111-1111-111111111111"
OWNER = "33333333-3333-3333-3333-333333333333"
SECRET_KEY = "sk-custom-catalog-only-0001"
NEW_KEY = "sk-custom-catalog-only-0002"
MODEL = "fixture-model"


class CatalogStub:
    """A bounded ``/models`` fixture; records every path and auth header."""

    def __init__(
        self,
        *,
        models: list[str] | None = None,
        status: int = 200,
        require_key: bool = False,
    ) -> None:
        self.models = [MODEL] if models is None else list(models)
        self.status = status
        self.require_key = require_key
        self.paths: list[str] = []
        self.auth_headers: list[str | None] = []
        self.api_key_headers: list[str | None] = []
        self.version_headers: list[str | None] = []

    def handler(self):
        stub = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "CatalogStub/1"

            def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler contract
                stub.paths.append(self.path)
                authorization = self.headers.get("Authorization")
                api_key = self.headers.get("x-api-key")
                stub.auth_headers.append(authorization)
                stub.api_key_headers.append(api_key)
                stub.version_headers.append(self.headers.get("anthropic-version"))
                status = stub.status
                if stub.require_key and not (authorization or api_key):
                    status = 401
                if status == 200:
                    payload = json.dumps(
                        {"object": "list", "data": [{"id": name} for name in stub.models]}
                    ).encode()
                else:
                    payload = b'{"error": "stub"}'
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args: object) -> None:
                pass

        return Handler


@pytest.fixture()
def destinations():
    """Two independent local destinations; yields ``[(stub, base), ...]``."""
    pairs = []
    for stub in (CatalogStub(), CatalogStub(require_key=True)):
        server = ThreadingHTTPServer(("127.0.0.1", 0), stub.handler())
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        pairs.append((stub, server, thread))
    try:
        yield [
            (stub, f"http://127.0.0.1:{server.server_address[1]}")
            for stub, server, _thread in pairs
        ]
    finally:
        for _stub, server, thread in pairs:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


@pytest.fixture(autouse=True)
def _clean_custom_env(monkeypatch):
    for name in (
        "MODEL_ADVANCED_PROFILES",
        "MODEL_PROFILES",
        "MODEL_ALLOW_PRIVATE_CUSTOM_URLS",
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "LLM_PROVIDER",
        "LLM_CONFIG_ORIGIN",
        "ANTHROPIC_VERSION",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("JWT_SECRET", "test-only-jwt-secret-for-derivation")
    model_config.invalidate_config_cache()
    model_config.reset_probe_cache()
    install_checks.reset_model_check_cache()
    yield
    model_config.invalidate_config_cache()
    model_config.reset_probe_cache()
    install_checks.reset_model_check_cache()


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    import src.unified_server as us
    import src.unified_server_model_routes as routes

    routes.reset_rate_limits()
    yield TestClient(us.app)
    routes.reset_rate_limits()


def _as_owner(monkeypatch) -> None:
    import src.unified_server_model_routes as routes
    from src.tenant_staff_access import StaffAccess

    monkeypatch.setattr(
        routes,
        "resolve_staff_access",
        lambda request: StaffAccess(tenant_id=TENANT, user_id=OWNER, role="owner"),
    )
    monkeypatch.setattr(routes.model_config, "install_tenant_id", lambda **kwargs: TENANT)


def _fake_store(monkeypatch):
    """In-memory replacement for the install row, shared by save and runtime."""
    state: dict[str, model_config.SavedConfig | None] = {"row": None}

    def _read():
        return TENANT, state["row"]

    def _save(
        tenant_id,
        provider_id,
        model,
        ciphertext,
        *,
        actor_id,
        custom_base_url=None,
        custom_protocol=None,
    ):
        state["row"] = model_config.SavedConfig(
            tenant_id=tenant_id,
            provider_id=provider_id,
            model=model,
            api_key_ciphertext=ciphertext,
            verified_at="2026-12-14T00:00:00Z",
            custom_base_url=custom_base_url,
            custom_protocol=custom_protocol,
        )
        model_config.invalidate_config_cache()

    import src.unified_server_model_routes as routes

    monkeypatch.setattr(routes.model_config, "_read_install_row", _read)
    monkeypatch.setattr(routes.model_config, "save_config", _save)
    monkeypatch.setattr(routes.model_config, "install_tenant_id", lambda **kwargs: TENANT)
    model_config.invalidate_config_cache()
    return state


def _allow_private(monkeypatch) -> None:
    monkeypatch.setenv("MODEL_ALLOW_PRIVATE_CUSTOM_URLS", "1")


def _save_custom(
    client,
    provider_id: str,
    base_url: str,
    *,
    key: str | None = None,
    model: str = MODEL,
):
    body: dict[str, Any] = {
        "provider_id": provider_id,
        "model": model,
        "base_url": base_url,
    }
    if key is not None:
        body["api_key"] = key
    return client.post("/api/model/save", json=body)


# ---------------------------------------------------------------------------
# SSRF guard: the production default refuses every non-public destination
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "base_url",
    [
        "http://127.0.0.1/v1",
        "https://127.0.0.1/v1",
        "https://10.0.0.5/v1",
        "https://192.168.1.4/v1",
        "https://169.254.169.254/v1",
        "https://localhost/v1",
        "https://api.local/v1",
        "https://api.internal/v1",
        "https://metadata.google.internal/v1",
        "http://example.com/v1",
        "https://user:pass@example.com/v1",
        "https://example.com/v1?token=1",
        "https://example.com/v1#frag",
        "https://",
        "",
        "ftp://example.com/v1",
    ],
)
def test_private_or_unsafe_custom_destinations_are_rejected_by_default(base_url: str):
    with pytest.raises(ModelSetupError) as caught:
        validate_custom_base_url(base_url)
    assert caught.value.code == "invalid_base_url"
    assert caught.value.message == "Enter a valid public HTTPS base URL."


def test_endpoint_paths_and_length_are_rejected_for_custom_destinations():
    for base_url in (
        "http://127.0.0.1:1/v1/models",
        "http://127.0.0.1:1/v1/chat/completions",
        "http://127.0.0.1:1/v1/messages",
        f"http://127.0.0.1:1/{'a' * 260}",
    ):
        with pytest.raises(ModelSetupError) as caught:
            validate_custom_base_url(base_url, allow_private=True)
        assert caught.value.code == "invalid_base_url"


def test_metadata_is_refused_even_with_allow_private():
    with pytest.raises(ModelSetupError) as caught:
        validate_custom_base_url("http://169.254.169.254/latest/meta-data", allow_private=True)
    assert caught.value.code == "invalid_base_url"


def test_anthropic_custom_paths_are_restricted():
    assert (
        validate_custom_base_url(
            "http://127.0.0.1:1/v1",
            allow_private=True,
            protocol="anthropic_messages",
        )
        == "http://127.0.0.1:1/v1"
    )
    for path in ("/messages", "/v1/messages", "/v1/messages/", "/v2"):
        with pytest.raises(ModelSetupError):
            validate_custom_base_url(
                f"http://127.0.0.1:1{path}",
                allow_private=True,
                protocol="anthropic_messages",
            )


def test_private_fixture_is_allowed_only_with_the_explicit_flag():
    assert (
        validate_custom_base_url("http://127.0.0.1:43123/v1/", allow_private=True)
        == "http://127.0.0.1:43123/v1"
    )
    # ...and the production default (flag absent) refuses the same URL.
    with pytest.raises(ModelSetupError):
        validate_custom_base_url("http://127.0.0.1:43123/v1")


# ---------------------------------------------------------------------------
# Fixed built-ins refuse a browser-supplied destination
# ---------------------------------------------------------------------------


def test_fixed_builtin_rejects_a_base_url_on_save(monkeypatch, client):
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)
    response = client.post(
        "/api/model/save",
        json={
            "provider_id": "openai",
            "model": "gpt-4o-mini",
            "api_key": SECRET_KEY,
            "base_url": "https://evil.example/v1",
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_request"
    assert "evil.example" not in response.text
    assert SECRET_KEY not in response.text


def test_fixed_builtin_rejects_a_base_url_on_catalog_and_test(monkeypatch, client):
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)
    payload = {"provider_id": "gemini", "base_url": "https://evil.example/v1"}
    for route in ("/api/model/catalog", "/api/model/test"):
        body = {**payload, "model": "gemini-2.5-flash", "api_key": SECRET_KEY}
        response = client.post(route, json=body)
        assert response.status_code == 422, response.text
        assert response.json()["detail"]["code"] == "invalid_request"
        assert "evil.example" not in response.text


def test_custom_route_refuses_a_private_url_when_the_flag_is_off(
    monkeypatch, client, destinations
):
    stub, base = destinations[0]
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)
    response = _save_custom(client, "custom_openai", f"{base}/v1", key=SECRET_KEY)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_base_url"
    assert base not in response.text
    assert stub.paths == []


# ---------------------------------------------------------------------------
# POST /api/model/catalog
# ---------------------------------------------------------------------------


def test_catalog_lists_filtered_models_without_leaking_url_or_key(
    monkeypatch, client, destinations
):
    stub, base = destinations[0]
    stub.models = [MODEL, "bad model with spaces", "dup", "dup", "../escape", "gpt-4o-mini"]
    _allow_private(monkeypatch)
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)

    response = client.post(
        "/api/model/catalog",
        json={"provider_id": "custom_openai", "base_url": f"{base}/v1", "api_key": SECRET_KEY},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["state"] == "verified"
    assert body["models"] == [MODEL, "dup", "gpt-4o-mini"]
    assert stub.paths == ["/v1/models"]
    assert stub.auth_headers == [f"Bearer {SECRET_KEY}"]
    assert base not in response.text
    assert SECRET_KEY not in response.text


def test_catalog_caps_the_model_list_at_200(monkeypatch, client, destinations):
    stub, base = destinations[0]
    stub.models = [f"fixture-model-{index}" for index in range(250)]
    _allow_private(monkeypatch)
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)
    response = client.post(
        "/api/model/catalog",
        json={"provider_id": "custom_openai", "base_url": f"{base}/v1"},
    )
    assert response.status_code == 200, response.text
    assert len(response.json()["models"]) == 200


def test_catalog_reports_invalid_key_without_echoing_it(monkeypatch, client, destinations):
    stub, base = destinations[0]
    stub.status = 401
    _allow_private(monkeypatch)
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)
    response = client.post(
        "/api/model/catalog",
        json={"provider_id": "custom_openai", "base_url": f"{base}/v1", "api_key": SECRET_KEY},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["state"] == "invalid_key"
    assert body["models"] == []
    assert SECRET_KEY not in response.text


def test_catalog_uses_the_saved_key_only_for_the_same_destination(
    monkeypatch, client, destinations
):
    stub_a, base_a = destinations[0]
    stub_b, base_b = destinations[1]
    _allow_private(monkeypatch)
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)
    saved = _save_custom(client, "custom_openai", f"{base_a}/v1", key=SECRET_KEY)
    assert saved.status_code == 200, saved.text

    same = client.post(
        "/api/model/catalog",
        json={"provider_id": "custom_openai", "base_url": f"{base_a}/v1"},
    )
    assert same.status_code == 200, same.text
    assert stub_a.auth_headers[-1] == f"Bearer {SECRET_KEY}"

    # A different URL is a different destination: the saved ciphertext is not
    # sent there, so the key-required fixture answers 401.
    other = client.post(
        "/api/model/catalog",
        json={"provider_id": "custom_openai", "base_url": f"{base_b}/v1"},
    )
    assert other.status_code == 200, other.text
    assert other.json()["state"] == "invalid_key"
    assert stub_b.auth_headers == [None]
    assert SECRET_KEY not in other.text


def test_catalog_rejects_an_invalid_submitted_key(monkeypatch, client, destinations):
    _stub, base = destinations[0]
    _allow_private(monkeypatch)
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)
    response = client.post(
        "/api/model/catalog",
        json={
            "provider_id": "custom_openai",
            "base_url": f"{base}/v1",
            "api_key": "bad\r\nInjected: 1",
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_key_format"


def test_catalog_is_owner_only(monkeypatch, client, destinations):
    from src.tenant_staff_access import StaffAccess

    import src.unified_server_model_routes as routes

    _allow_private(monkeypatch)
    monkeypatch.setattr(
        routes,
        "resolve_staff_access",
        lambda request: StaffAccess(tenant_id=TENANT, user_id=OWNER, role="staff"),
    )
    _stub, base = destinations[0]
    response = client.post(
        "/api/model/catalog",
        json={"provider_id": "custom_openai", "base_url": f"{base}/v1"},
    )
    assert response.status_code == 403


# ---------------------------------------------------------------------------
# Save / reload round-trip and fail-closed credential reuse
# ---------------------------------------------------------------------------


def test_custom_openai_save_reload_round_trip(monkeypatch, client, destinations):
    stub, base = destinations[0]
    _allow_private(monkeypatch)
    _as_owner(monkeypatch)
    state = _fake_store(monkeypatch)

    response = _save_custom(client, "custom_openai", f"{base}/v1/", key=SECRET_KEY)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["state"] == "verified"
    assert body["source"] == "saved"
    assert body["provider_id"] == "custom_openai"
    assert body["protocol"] == "openai_compat"
    assert base not in response.text
    assert SECRET_KEY not in response.text

    row = state["row"]
    assert row is not None
    assert row.provider_id.startswith("custom_openai@")
    assert row.custom_base_url == f"{base}/v1"
    assert row.custom_protocol == "openai_compat"
    assert SECRET_KEY not in (row.api_key_ciphertext or "")

    config = model_config.effective_config()
    assert config.source == "saved"
    assert config.provider_id == "custom_openai"
    assert config.provider == "openai_compat"
    assert config.base_url == f"{base}/v1"
    assert config.api_version == ""
    assert config.catalog == "openai_models"

    status = client.get("/api/model/status")
    assert status.status_code == 200
    assert status.json()["state"] == "verified"
    assert base not in status.text
    assert SECRET_KEY not in status.text
    assert stub.paths[0] == "/v1/models"


def test_custom_anthropic_save_uses_native_protocol_and_round_trips(
    monkeypatch, client, destinations
):
    stub, base = destinations[0]
    _allow_private(monkeypatch)
    _as_owner(monkeypatch)
    state = _fake_store(monkeypatch)

    response = _save_custom(client, "custom_anthropic", base, key=SECRET_KEY)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["protocol"] == "anthropic_messages"
    assert body["catalog"] == "anthropic_models"
    assert body["api_version"] == "2023-06-01"
    assert stub.paths == ["/v1/models"]
    assert stub.api_key_headers == [SECRET_KEY]
    assert stub.version_headers == ["2023-06-01"]
    assert stub.auth_headers == [None]

    row = state["row"]
    assert row is not None
    assert row.provider_id.startswith("custom_anthropic@")
    assert row.custom_base_url == base
    assert row.custom_protocol == "anthropic_messages"

    config = model_config.effective_config()
    assert config.source == "saved"
    assert config.provider == "anthropic_messages"
    assert config.api_version == "2023-06-01"
    assert config.catalog == "anthropic_models"

    payload = model_config.readiness_json(
        config,
        model_config.Readiness(
            state=model_config.STATE_VERIFIED,
            provider="anthropic_messages",
            configured_model=MODEL,
        ),
    )
    rendered = json.dumps(payload)
    assert base not in rendered
    assert SECRET_KEY not in rendered
    publics = {item["id"]: item for item in payload["presets"]}
    assert publics["custom_anthropic"]["is_custom"] is True
    assert all("base_url" not in item for item in payload["presets"])


def test_changing_the_custom_url_clears_the_saved_key(monkeypatch, client, destinations):
    stub_a, base_a = destinations[0]
    stub_b, base_b = destinations[1]
    _allow_private(monkeypatch)
    _as_owner(monkeypatch)
    state = _fake_store(monkeypatch)

    first = _save_custom(client, "custom_openai", f"{base_a}/v1", key=SECRET_KEY)
    assert first.status_code == 200, first.text
    first_ciphertext = state["row"].api_key_ciphertext

    # Re-pointing the destination without a new key must fail closed and make
    # no request: the old ciphertext must never be reused for the new host.
    refused = _save_custom(client, "custom_openai", f"{base_b}/v1")
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "destination_reselection_required"
    assert stub_b.paths == []
    assert state["row"].api_key_ciphertext == first_ciphertext

    rebind = _save_custom(client, "custom_openai", f"{base_b}/v1", key=NEW_KEY)
    assert rebind.status_code == 200, rebind.text
    assert state["row"].custom_base_url == f"{base_b}/v1"
    assert state["row"].api_key_ciphertext != first_ciphertext
    assert model_credentials.decrypt_secret(state["row"].api_key_ciphertext) == NEW_KEY
    assert stub_a.auth_headers == [f"Bearer {SECRET_KEY}"]
    assert stub_b.auth_headers == [f"Bearer {NEW_KEY}"]


def test_switching_custom_openai_to_custom_anthropic_clears_the_key(
    monkeypatch, client, destinations
):
    _stub, base = destinations[0]
    _allow_private(monkeypatch)
    _as_owner(monkeypatch)
    state = _fake_store(monkeypatch)

    first = _save_custom(client, "custom_openai", base, key=SECRET_KEY)
    assert first.status_code == 200, first.text

    refused = _save_custom(client, "custom_anthropic", base)
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "destination_reselection_required"

    switched = _save_custom(client, "custom_anthropic", base, key=NEW_KEY)
    assert switched.status_code == 200, switched.text
    assert state["row"].provider_id.startswith("custom_anthropic@")
    assert state["row"].custom_protocol == "anthropic_messages"
    assert model_credentials.decrypt_secret(state["row"].api_key_ciphertext) == NEW_KEY


def test_custom_presets_expose_no_url_and_fixed_presets_stay_fixed():
    public = {item["id"]: item for item in model_config.presets()}
    assert public["custom_openai"]["is_custom"] is True
    assert public["custom_openai"]["protocol"] == "openai_compat"
    assert public["custom_anthropic"]["is_custom"] is True
    assert public["custom_anthropic"]["protocol"] == "anthropic_messages"
    assert public["openai"]["is_custom"] is False
    assert all("base_url" not in item for item in public.values())


# ---------------------------------------------------------------------------
# Audit and migration
# ---------------------------------------------------------------------------


def test_model_bodies_are_private_for_audit_and_catalog_is_excluded():
    from src.audit import EXCLUDED, ROUTES
    from src.parts.audit.middleware import _is_private_body_path

    for path in (
        "/api/model/save",
        "/api/model/test",
        "/api/model/catalog",
        "/api/model/voice/save",
        "/api/model/future-route",
    ):
        assert _is_private_body_path(path) is True
    assert _is_private_body_path("/api/tickets") is False
    assert ("POST", "/api/model/catalog") not in ROUTES
    assert (
        EXCLUDED["POST /api/model/catalog"]
        == "read-only model list fetch; credentials stay out of activity log"
    )


def test_migration_0014_is_additive_and_idempotent():
    sql = (
        Path(__file__).resolve().parent.parent
        / "migrations"
        / "0014_custom_model_destination.sql"
    ).read_text()
    assert "add column if not exists custom_base_url text" in sql
    assert "add column if not exists custom_protocol text" in sql
    assert "drop " not in sql.lower()
    assert "api_key text" not in sql


def test_voice_catalog_alias_inherits_chat_key_prioritizes_voice_and_refuses_base_url(
    monkeypatch, client, destinations
):
    stub, base = destinations[1]  # requires Authorization header
    stub.models = [f"qwen-chat-{idx}" for idx in range(215)] + [
        "qwen3.8-flash",
        "qwen3-omni-flash-realtime",
        "qwen-audio-3.1-realtime-flash",
    ]
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)

    import src.unified_server_model_routes as routes

    qwen_preset = model_config.PRESETS["qwen"]
    monkeypatch.setattr(
        model_config,
        "PRESETS",
        {
            **model_config.PRESETS,
            "qwen": model_config.ProviderPreset(
                id=qwen_preset.id,
                label=qwen_preset.label,
                base_url=f"{base}/compatible-mode/v1",
                requires_key=True,
                default_model=qwen_preset.default_model,
                protocol=qwen_preset.protocol,
                catalog=qwen_preset.catalog,
                is_fixed=True,
            ),
        },
    )
    saved = client.post(
        "/api/model/save",
        json={"provider_id": "qwen", "model": "qwen3.8-flash", "api_key": SECRET_KEY},
    )
    assert saved.status_code == 200, saved.text

    rejected = client.post(
        "/api/model/catalog",
        json={"provider_id": "qwen_realtime", "base_url": "https://evil.example/v1"},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "invalid_request"
    assert "evil.example" not in rejected.text

    listed = client.post("/api/model/catalog", json={"provider_id": "qwen_realtime"})
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["ok"] is True
    assert body["state"] == "verified"
    assert len(body["models"]) == routes.MAX_CATALOG_MODELS
    assert body["models"][:2] == [
        "qwen3-omni-flash-realtime",
        "qwen-audio-3.1-realtime-flash",
    ]
    assert stub.auth_headers[-1] == f"Bearer {SECRET_KEY}"
    assert SECRET_KEY not in listed.text


def test_voice_catalog_reads_saved_voice_key_and_isolates_cross_vendor_chat_key(
    monkeypatch, client, destinations
):
    stub_chat, base_chat = destinations[0]
    stub_chat.models = ["qwen-plus"]
    stub, base = destinations[1]
    stub.models = ["speech-2.8-hd", "speech-2.8-turbo"]
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)

    import src.unified_server_model_routes as routes

    monkeypatch.setattr(
        routes.voice_model_config,
        "stored_key_for_provider",
        lambda tenant_id, pid: NEW_KEY if pid == "minimax_tts" else "",
    )
    qwen_preset = model_config.PRESETS["qwen"]
    mm_preset = model_config.PRESETS["minimax"]
    openai_preset = model_config.PRESETS["openai"]
    monkeypatch.setattr(
        model_config,
        "PRESETS",
        {
            **model_config.PRESETS,
            "qwen": model_config.ProviderPreset(
                id=qwen_preset.id,
                label=qwen_preset.label,
                base_url=f"{base_chat}/compatible-mode/v1",
                requires_key=True,
                default_model=qwen_preset.default_model,
                protocol=qwen_preset.protocol,
                catalog=qwen_preset.catalog,
                is_fixed=True,
            ),
            "minimax": model_config.ProviderPreset(
                id=mm_preset.id,
                label=mm_preset.label,
                base_url=f"{base}/v1",
                requires_key=True,
                default_model=mm_preset.default_model,
                protocol=mm_preset.protocol,
                catalog=mm_preset.catalog,
                is_fixed=True,
            ),
            "openai": model_config.ProviderPreset(
                id=openai_preset.id,
                label=openai_preset.label,
                base_url=f"{base}/v1",
                requires_key=True,
                default_model=openai_preset.default_model,
                protocol=openai_preset.protocol,
                catalog=openai_preset.catalog,
                is_fixed=True,
            ),
        },
    )
    # Chat row saved under qwen; minimax_tts reads its saved voice key.
    saved = client.post(
        "/api/model/save",
        json={"provider_id": "qwen", "model": "qwen-plus", "api_key": SECRET_KEY},
    )
    assert saved.status_code == 200, saved.text

    mm_res = client.post("/api/model/catalog", json={"provider_id": "minimax_tts"})
    assert mm_res.status_code == 200, mm_res.text
    assert mm_res.json()["models"] == ["speech-2.8-hd", "speech-2.8-turbo"]
    assert stub.auth_headers[-1] == f"Bearer {NEW_KEY}"

    # openai_realtime must NOT inherit the qwen chat key.
    oa_res = client.post("/api/model/catalog", json={"provider_id": "openai_realtime"})
    assert oa_res.status_code == 200, oa_res.text
    assert oa_res.json()["state"] == "invalid_key"
    assert stub.auth_headers[-1] is None

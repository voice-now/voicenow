"""Advanced profile runtime fixtures: native catalog, Save, and real turns.

Every endpoint is a private ``127.0.0.1`` HTTP server. No external provider or
vendor API is contacted. The tests exercise the owner Save route, the saved-row
resolver, the registry and ``run_turn`` end to end.
"""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from src import install_checks, model_config
from src.contracts.d24 import ChannelInboundEvent
from src.model_profiles import ANTHROPIC_CATALOG, ANTHROPIC_PROTOCOL
from src.pipeline.turn import run_turn
from src.providers.anthropic_messages import DEFAULT_API_VERSION, AnthropicMessagesProvider
from src.providers.openai_compat import OpenAICompatProvider
from src.providers.registry import ProviderRegistry, reset_registry

TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "22222222-2222-2222-2222-222222222222"
OWNER = "33333333-3333-3333-3333-333333333333"
SECRET_KEY = "sk-runtime-test-only-0001"


class StubEndpoint:
    """Anthropic Messages, OpenAI chat and catalog fixtures in one server."""

    def __init__(
        self,
        *,
        models: tuple[str, ...] = ("fixture-model",),
        catalog_status: int = 200,
        reply: str = "Halo dari fixture.",
    ) -> None:
        self.models = list(models)
        self.catalog_status = catalog_status
        self.reply = reply
        self.paths: list[tuple[str, str]] = []
        self.headers: list[dict[str, str]] = []
        self.bodies: list[dict] = []

    def handler(self):
        stub = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "StubEndpoint/1"

            def do_GET(self) -> None:  # noqa: N802
                stub.paths.append(("GET", self.path))
                stub.headers.append({key.lower(): value for key, value in self.headers.items()})
                if not self.path.endswith("/models"):
                    self.send_response(404)
                    self.end_headers()
                    return
                if stub.catalog_status != 200:
                    self.send_response(stub.catalog_status)
                    self.end_headers()
                    return
                body = json.dumps(
                    {"object": "list", "data": [{"id": model} for model in stub.models]}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    body = {}
                stub.paths.append(("POST", self.path))
                stub.headers.append({key.lower(): value for key, value in self.headers.items()})
                stub.bodies.append(body)
                if self.path.endswith("/v1/messages"):
                    answer = {
                        "id": "msg_fixture",
                        "type": "message",
                        "role": "assistant",
                        "model": body.get("model", "fixture-model"),
                        "content": [{"type": "text", "text": stub.reply}],
                        "stop_reason": "end_turn",
                        "stop_sequence": None,
                        "usage": {"input_tokens": 3, "output_tokens": 4},
                    }
                elif self.path.endswith("/chat/completions"):
                    answer = {
                        "model": body.get("model", "fixture-model"),
                        "choices": [
                            {
                                "message": {"role": "assistant", "content": stub.reply},
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 3, "completion_tokens": 4},
                    }
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                payload = json.dumps(answer).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args: object) -> None:
                pass

        return Handler

    def paths_of(self, method: str) -> list[str]:
        return [path for verb, path in self.paths if verb == method]

    def headers_of(self, method: str) -> dict[str, str]:
        for verb, headers in zip((verb for verb, _ in self.paths), self.headers, strict=True):
            if verb == method:
                return headers
        raise AssertionError(f"no {method} request recorded")

    def last_body(self) -> dict:
        return self.bodies[-1] if self.bodies else {}


@pytest.fixture()
def endpoint():
    stub = StubEndpoint()
    server = ThreadingHTTPServer(("127.0.0.1", 0), stub.handler())
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield stub, f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.fixture(autouse=True)
def _clean_runtime_env(monkeypatch):
    for name in (
        "MODEL_ADVANCED_PROFILES",
        "MODEL_PROFILES",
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
    reset_registry()
    yield
    model_config.invalidate_config_cache()
    model_config.reset_probe_cache()
    install_checks.reset_model_check_cache()
    reset_registry()


def _profile(
    profile_id: str,
    *,
    protocol: str,
    base_url: str,
    catalog: str,
    requires_key: bool = True,
) -> dict:
    return {
        "id": profile_id,
        "label": profile_id,
        "protocol": protocol,
        "base_url": base_url,
        "catalog": catalog,
        "requires_key": requires_key,
        "allow_private_network": True,
    }


def _set_profiles(monkeypatch, *profiles: dict) -> None:
    monkeypatch.setenv("MODEL_ADVANCED_PROFILES", "1")
    monkeypatch.setenv("MODEL_PROFILES", json.dumps(list(profiles)))


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    import src.unified_server as us
    import src.unified_server_model_routes as routes

    routes.reset_rate_limits()
    yield TestClient(us.app)
    routes.reset_rate_limits()


def _as_owner(monkeypatch, *, tenant: str = TENANT, role: str = "owner"):
    import src.unified_server_model_routes as routes
    from src.tenant_staff_access import StaffAccess

    monkeypatch.setattr(
        routes,
        "resolve_staff_access",
        lambda request: StaffAccess(tenant_id=tenant, user_id=OWNER, role=role),
    )
    monkeypatch.setattr(routes.model_config, "install_tenant_id", lambda **kwargs: TENANT)


def _fake_store(monkeypatch):
    state: dict[str, model_config.SavedConfig | None] = {"row": None}

    def _read():
        return TENANT, state["row"]

    def _save(tenant_id, provider_id, model, ciphertext, *, actor_id,
              custom_base_url=None, custom_protocol=None):
        state["row"] = model_config.SavedConfig(
            tenant_id=tenant_id,
            provider_id=provider_id,
            model=model,
            api_key_ciphertext=ciphertext,
            verified_at="2026-12-13T00:00:00Z",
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


def _event() -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="webchat",
        tenant_id="t1",
        event_id="evt-profile-runtime-1",
        kind="message",
        sender="visitor-1",
        recipient="site-1",
        occurred_at=datetime.now(UTC),
        text="Halo",
    )


def test_native_anthropic_catalog_save_then_runtime_turn(monkeypatch, endpoint, client):
    stub, base = endpoint
    _set_profiles(
        monkeypatch,
        _profile(
            "local_anthropic",
            protocol=ANTHROPIC_PROTOCOL,
            base_url=base,
            catalog=ANTHROPIC_CATALOG,
        ),
    )
    _as_owner(monkeypatch)
    state = _fake_store(monkeypatch)

    response = client.post(
        "/api/model/save",
        json={"provider_id": "local_anthropic", "model": "fixture-model", "api_key": SECRET_KEY},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "saved"
    assert body["state"] == "verified"
    assert SECRET_KEY not in response.text
    assert base not in response.text
    assert state["row"] is not None

    get_headers = stub.headers_of("GET")
    assert get_headers["x-api-key"] == SECRET_KEY
    assert get_headers["anthropic-version"] == DEFAULT_API_VERSION
    assert "authorization" not in get_headers

    reset_registry()
    provider = ProviderRegistry().resolve("llm")
    assert isinstance(provider, AnthropicMessagesProvider)
    result = asyncio.run(run_turn("t1", _event()))
    assert result.ok is True
    assert result.text == stub.reply
    assert stub.paths_of("POST")[-1] == "/v1/messages"
    post_headers = stub.headers_of("POST")
    assert post_headers["x-api-key"] == SECRET_KEY
    assert post_headers["anthropic-version"] == DEFAULT_API_VERSION
    assert stub.last_body()["model"] == "fixture-model"
    assert "system" in stub.last_body()


def test_trusted_custom_openai_save_then_runtime_turn(monkeypatch, endpoint, client):
    stub, base = endpoint
    _set_profiles(
        monkeypatch,
        _profile(
            "local_openai",
            protocol="openai_compat",
            base_url=f"{base}/v1",
            catalog="openai_models",
        ),
    )
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)

    response = client.post(
        "/api/model/save",
        json={"provider_id": "local_openai", "model": "fixture-model", "api_key": SECRET_KEY},
    )
    assert response.status_code == 200, response.text
    assert stub.headers_of("GET")["authorization"] == f"Bearer {SECRET_KEY}"

    reset_registry()
    provider = ProviderRegistry().resolve("llm")
    assert isinstance(provider, OpenAICompatProvider)
    result = asyncio.run(run_turn("t1", _event()))
    assert result.ok is True
    assert result.text == stub.reply
    assert stub.paths_of("POST")[-1] == "/v1/chat/completions"
    assert stub.headers_of("POST")["authorization"] == f"Bearer {SECRET_KEY}"


def test_bundled_ollama_remains_selectable_when_flag_is_on(monkeypatch):
    monkeypatch.setenv("MODEL_ADVANCED_PROFILES", "1")
    monkeypatch.setenv("LLM_BASE_URL", model_config.BUNDLED_BASE_URL)
    monkeypatch.setenv("LLM_API_KEY", model_config.BUNDLED_API_KEY)
    monkeypatch.setenv("LLM_MODEL", model_config.BUNDLED_MODEL)

    preset, model, key = model_config.validate_selection("bundled_ollama", "llama3.2", None)
    config = model_config.resolution_for(preset, model, key)
    assert config.base_url == model_config.BUNDLED_BASE_URL
    assert config.provider == "openai_compat"
    assert config.api_key == model_config.BUNDLED_API_KEY


def test_native_catalog_auth_and_distinct_no_catalog_state(monkeypatch, endpoint):
    stub, base = endpoint
    readiness = model_config.probe(
        base,
        SECRET_KEY,
        "fixture-model",
        protocol=ANTHROPIC_PROTOCOL,
        catalog=ANTHROPIC_CATALOG,
    )
    assert readiness.state == model_config.STATE_VERIFIED
    assert stub.paths_of("GET")[-1] == "/v1/models"
    assert stub.headers_of("GET")["x-api-key"] == SECRET_KEY
    assert stub.headers_of("GET")["anthropic-version"] == DEFAULT_API_VERSION

    before = len(stub.paths)
    no_catalog = model_config.probe(
        base,
        SECRET_KEY,
        "fixture-model",
        protocol=ANTHROPIC_PROTOCOL,
        catalog="none",
    )
    assert no_catalog.state == model_config.STATE_CATALOG_UNSUPPORTED
    assert len(stub.paths) == before

    stub.catalog_status = 404
    missing = model_config.probe(
        base,
        SECRET_KEY,
        "fixture-model",
        protocol=ANTHROPIC_PROTOCOL,
        catalog=ANTHROPIC_CATALOG,
    )
    assert missing.state == model_config.STATE_CATALOG_UNSUPPORTED


def test_save_refuses_unverified_catalog_without_any_post(monkeypatch, endpoint, client):
    stub, base = endpoint
    stub.catalog_status = 404
    _set_profiles(
        monkeypatch,
        _profile(
            "local_anthropic",
            protocol=ANTHROPIC_PROTOCOL,
            base_url=base,
            catalog=ANTHROPIC_CATALOG,
        ),
    )
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)

    response = client.post(
        "/api/model/save",
        json={"provider_id": "local_anthropic", "model": "fixture-model", "api_key": SECRET_KEY},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "catalog_unsupported"
    assert stub.paths_of("POST") == []


def test_invalid_or_unknown_selection_makes_no_request(monkeypatch, endpoint, client):
    stub, base = endpoint
    _set_profiles(
        monkeypatch,
        _profile(
            "local_openai",
            protocol="openai_compat",
            base_url=f"{base}/v1",
            catalog="openai_models",
        ),
    )
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)

    for payload in (
        {"provider_id": "https://evil.example", "model": "m", "api_key": SECRET_KEY},
        {"provider_id": "missing_profile", "model": "m", "api_key": SECRET_KEY},
        {"provider_id": "local_openai", "model": "bad\nmodel", "api_key": SECRET_KEY},
    ):
        response = client.post("/api/model/save", json=payload)
        assert response.status_code == 422
    assert stub.paths == []


def test_staff_and_cross_tenant_are_refused_before_probe(monkeypatch, endpoint, client):
    stub, base = endpoint
    _set_profiles(
        monkeypatch,
        _profile(
            "local_anthropic",
            protocol=ANTHROPIC_PROTOCOL,
            base_url=base,
            catalog=ANTHROPIC_CATALOG,
        ),
    )
    _as_owner(monkeypatch, role="staff")
    response = client.post(
        "/api/model/save",
        json={"provider_id": "local_anthropic", "model": "fixture-model", "api_key": SECRET_KEY},
    )
    assert response.status_code == 403
    assert stub.paths == []

    _as_owner(monkeypatch, tenant=OTHER_TENANT)
    response = client.post(
        "/api/model/save",
        json={"provider_id": "local_anthropic", "model": "fixture-model", "api_key": SECRET_KEY},
    )
    assert response.status_code == 403
    assert stub.paths == []


def test_status_payload_never_exposes_endpoint_or_key(monkeypatch, endpoint):
    _stub, base = endpoint
    _set_profiles(
        monkeypatch,
        _profile(
            "local_anthropic",
            protocol=ANTHROPIC_PROTOCOL,
            base_url=base,
            catalog=ANTHROPIC_CATALOG,
        ),
    )
    config = model_config.EffectiveConfig(
        source="saved",
        base_url=base,
        api_key=SECRET_KEY,
        model="fixture-model",
        provider=ANTHROPIC_PROTOCOL,
        provider_id="local_anthropic",
        catalog=ANTHROPIC_CATALOG,
    )
    result = model_config.Readiness(
        state=model_config.STATE_VERIFIED,
        provider=ANTHROPIC_PROTOCOL,
        configured_model="fixture-model",
    )
    payload = model_config.readiness_json(config, result)
    rendered = json.dumps(payload)
    assert base not in rendered
    assert SECRET_KEY not in rendered
    assert all("base_url" not in preset for preset in payload["presets"])

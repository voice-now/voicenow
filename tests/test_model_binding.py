"""Destination-binding regression fixtures for reused custom profile IDs.

No external calls: each destination is a private 127.0.0.1 HTTP server.
A synthetic key is used throughout; no real credential is read.
"""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from src import install_checks, model_config, model_credentials
from src.contracts.d24 import ChannelInboundEvent
from src.model_binding import parse_stored_provider_id, saved_binding_state, stored_provider_id
from src.model_profiles import ANTHROPIC_CATALOG, ANTHROPIC_PROTOCOL
from src.pipeline.turn import run_turn
from src.providers.base import ProviderNotConfigured
from src.providers.registry import ProviderRegistry, reset_registry

TENANT = "11111111-1111-1111-1111-111111111111"
OWNER = "33333333-3333-3333-3333-333333333333"
OLD_KEY = "sk-binding-old-only-0001"
NEW_KEY = "sk-binding-new-only-0002"


class BindingStub:
    def __init__(self, *, reply: str = "binding fixture reply") -> None:
        self.reply = reply
        self.requests: list[dict] = []

    def handler(self):
        stub = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "BindingStub/1"

            def _record(self, method: str, body: dict | None = None) -> None:
                stub.requests.append(
                    {
                        "method": method,
                        "path": self.path,
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                        "body": body or {},
                    }
                )

            def do_GET(self) -> None:  # noqa: N802
                self._record("GET")
                if not self.path.endswith("/models"):
                    self.send_response(404)
                    self.end_headers()
                    return
                payload = json.dumps(
                    {"object": "list", "data": [{"id": "fixture-model"}]}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    body = {}
                self._record("POST", body)
                if self.path.endswith("/v1/messages"):
                    answer = {
                        "id": "msg_binding",
                        "type": "message",
                        "role": "assistant",
                        "model": body.get("model", "fixture-model"),
                        "content": [{"type": "text", "text": stub.reply}],
                        "stop_reason": "end_turn",
                        "stop_sequence": None,
                        "usage": {"input_tokens": 2, "output_tokens": 3},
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
                        "usage": {"prompt_tokens": 2, "completion_tokens": 3},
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

    def of(self, method: str, suffix: str = "") -> list[dict]:
        return [
            item
            for item in self.requests
            if item["method"] == method and item["path"].endswith(suffix)
        ]

    def headers(self) -> list[dict]:
        return [item["headers"] for item in self.requests]


@pytest.fixture()
def destinations():
    pairs = []
    for _ in range(2):
        stub = BindingStub()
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
def _clean_binding_env(monkeypatch):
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


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    import src.unified_server as us
    import src.unified_server_model_routes as routes

    routes.reset_rate_limits()
    yield TestClient(us.app)
    routes.reset_rate_limits()


def _profile(
    profile_id: str,
    *,
    protocol: str,
    base_url: str,
    catalog: str,
    requires_key: bool,
    api_version: str = "",
) -> dict:
    profile = {
        "id": profile_id,
        "label": profile_id,
        "protocol": protocol,
        "base_url": base_url,
        "catalog": catalog,
        "requires_key": requires_key,
        "allow_private_network": True,
    }
    if api_version:
        profile["api_version"] = api_version
    return profile


def _set_profiles(monkeypatch, *profiles: dict) -> None:
    monkeypatch.setenv("MODEL_ADVANCED_PROFILES", "1")
    monkeypatch.setenv("MODEL_PROFILES", json.dumps(list(profiles)))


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
        event_id="evt-binding-1",
        kind="message",
        sender="visitor-1",
        recipient="site-1",
        occurred_at=datetime.now(UTC),
        text="Halo",
    )


def _save(client, profile_id: str, key: str | None = None):
    body = {"provider_id": profile_id, "model": "fixture-model"}
    if key is not None:
        body["api_key"] = key
    return client.post("/api/model/save", json=body)


def _runtime_provider():
    reset_registry()
    return ProviderRegistry().resolve("llm")


def test_changed_keyed_destination_fails_closed_and_requires_new_key(
    monkeypatch, destinations, client
):
    (stub_a, base_a), (stub_b, base_b) = destinations
    _set_profiles(
        monkeypatch,
        _profile(
            "local_mix",
            protocol=ANTHROPIC_PROTOCOL,
            base_url=base_a,
            catalog=ANTHROPIC_CATALOG,
            requires_key=True,
            api_version="2026-10-21",
        ),
    )
    _as_owner(monkeypatch)
    state = _fake_store(monkeypatch)

    saved = _save(client, "local_mix", OLD_KEY)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["protocol"] == "anthropic_messages"
    assert body["adapter"] == "anthropic_messages"
    assert body["catalog"] == "anthropic_models"
    assert body["api_version"] == "2026-10-21"
    assert body["provider_id"] == "local_mix"
    assert state["row"] is not None
    assert state["row"].provider_id.startswith("local_mix@")
    assert body["provider_id"] == "local_mix"
    assert stub_a.of("GET", "/v1/models")[0]["headers"]["x-api-key"] == OLD_KEY

    _set_profiles(
        monkeypatch,
        _profile(
            "local_mix",
            protocol="openai_compat",
            base_url=f"{base_b}/v1",
            catalog="openai_models",
            requires_key=True,
        ),
    )

    status = client.get("/api/model/status")
    assert status.status_code == 200, status.text
    status_body = status.json()
    assert status_body["state"] == "destination_changed"
    assert status_body["protocol"] == "openai_compat"
    assert OLD_KEY not in status.text
    assert base_b not in status.text
    assert stub_b.requests == []

    tested = client.post(
        "/api/model/test", json={"provider_id": "local_mix", "model": "fixture-model"}
    )
    assert tested.status_code == 422
    assert tested.json()["detail"]["code"] == "destination_reselection_required"
    assert stub_b.requests == []

    refused_save = _save(client, "local_mix")
    assert refused_save.status_code == 422
    assert refused_save.json()["detail"]["code"] == "destination_reselection_required"
    assert stub_b.requests == []

    with pytest.raises(ProviderNotConfigured):
        _runtime_provider()
    blocked_turn = asyncio.run(run_turn("t1", _event()))
    assert blocked_turn.ok is False
    assert stub_b.requests == []

    tested_new_key = client.post(
        "/api/model/test",
        json={
            "provider_id": "local_mix",
            "model": "fixture-model",
            "api_key": NEW_KEY,
        },
    )
    assert tested_new_key.status_code == 200, tested_new_key.text
    assert tested_new_key.json()["protocol"] == "openai_compat"
    assert stub_b.of("GET", "/v1/models")[-1]["headers"]["authorization"] == (
        f"Bearer {NEW_KEY}"
    )
    assert all(OLD_KEY not in json.dumps(headers) for headers in stub_b.headers())

    rebound = _save(client, "local_mix", NEW_KEY)
    assert rebound.status_code == 200, rebound.text
    rebound_body = rebound.json()
    assert rebound_body["protocol"] == "openai_compat"
    assert rebound_body["adapter"] == "openai_compat"
    assert rebound_body["catalog"] == "openai_models"
    get = stub_b.of("GET", "/v1/models")
    assert get and get[-1]["headers"]["authorization"] == f"Bearer {NEW_KEY}"
    assert all(OLD_KEY not in json.dumps(headers) for headers in stub_b.headers())
    assert state["row"].provider_id.startswith("local_mix@")
    assert state["row"].provider_id != saved.json()["provider_id"]

    provider = _runtime_provider()
    result = asyncio.run(run_turn("t1", _event()))
    assert result.ok is True
    assert result.text == stub_b.reply
    assert stub_b.of("POST", "/v1/chat/completions")[-1]["headers"]["authorization"] == (
        f"Bearer {NEW_KEY}"
    )
    assert all(OLD_KEY not in json.dumps(headers) for headers in stub_b.headers())


def test_keyless_reused_id_never_redirects_runtime_and_test_without_key(
    monkeypatch, destinations, client
):
    (stub_a, base_a), (stub_b, base_b) = destinations
    _set_profiles(
        monkeypatch,
        _profile(
            "local_keyless",
            protocol="openai_compat",
            base_url=f"{base_a}/v1",
            catalog="openai_models",
            requires_key=False,
        ),
    )
    _as_owner(monkeypatch)
    state = _fake_store(monkeypatch)

    saved = _save(client, "local_keyless")
    assert saved.status_code == 200, saved.text
    assert state["row"] is not None and state["row"].provider_id.startswith("local_keyless@")
    assert stub_a.of("GET", "/v1/models")

    _set_profiles(
        monkeypatch,
        _profile(
            "local_keyless",
            protocol=ANTHROPIC_PROTOCOL,
            base_url=base_b,
            catalog=ANTHROPIC_CATALOG,
            requires_key=False,
        ),
    )

    status = client.get("/api/model/status")
    assert status.json()["state"] == "destination_changed"
    assert stub_b.requests == []

    tested = client.post(
        "/api/model/test", json={"provider_id": "local_keyless", "model": "fixture-model"}
    )
    assert tested.status_code == 422
    assert tested.json()["detail"]["code"] == "destination_reselection_required"
    assert stub_b.requests == []

    with pytest.raises(ProviderNotConfigured):
        _runtime_provider()
    blocked_turn = asyncio.run(run_turn("t1", _event()))
    assert blocked_turn.ok is False
    assert stub_b.requests == []

    rebound = _save(client, "local_keyless")
    assert rebound.status_code == 200, rebound.text
    assert rebound.json()["protocol"] == "anthropic_messages"
    assert rebound.json()["catalog"] == "anthropic_models"
    assert stub_b.of("GET", "/v1/models")
    assert all("authorization" not in headers for headers in stub_b.headers())

    provider = _runtime_provider()
    result = asyncio.run(run_turn("t1", _event()))
    assert result.ok is True
    assert result.text == stub_b.reply
    assert stub_b.of("POST", "/v1/messages")


def test_unpinned_custom_row_is_not_retroactively_approved(
    monkeypatch, destinations, client
):
    (stub, base) = destinations[0]
    _set_profiles(
        monkeypatch,
        _profile(
            "local_unpinned",
            protocol=ANTHROPIC_PROTOCOL,
            base_url=base,
            catalog=ANTHROPIC_CATALOG,
            requires_key=True,
        ),
    )
    _as_owner(monkeypatch)
    state = _fake_store(monkeypatch)
    state["row"] = model_config.SavedConfig(
        tenant_id=TENANT,
        provider_id="local_unpinned",
        model="fixture-model",
        api_key_ciphertext=model_credentials.encrypt_secret(OLD_KEY),
        verified_at="2026-12-13T00:00:00Z",
    )
    model_config.invalidate_config_cache()

    status = client.get("/api/model/status")
    assert status.status_code == 200
    assert status.json()["state"] == "destination_unpinned"
    assert stub.requests == []

    tested = client.post(
        "/api/model/test", json={"provider_id": "local_unpinned", "model": "fixture-model"}
    )
    assert tested.status_code == 422
    assert tested.json()["detail"]["code"] == "destination_reselection_required"
    assert stub.requests == []

    with pytest.raises(ProviderNotConfigured):
        _runtime_provider()
    blocked_turn = asyncio.run(run_turn("t1", _event()))
    assert blocked_turn.ok is False
    assert stub.requests == []

    refused = _save(client, "local_unpinned")
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "destination_reselection_required"
    assert stub.requests == []

    rebound = _save(client, "local_unpinned", NEW_KEY)
    assert rebound.status_code == 200, rebound.text
    assert state["row"].provider_id.startswith("local_unpinned@")
    assert stub.of("GET", "/v1/models")


def test_legacy_fixed_builtin_saved_row_remains_accepted(monkeypatch):
    state = _fake_store(monkeypatch)
    state["row"] = model_config.SavedConfig(
        tenant_id=TENANT,
        provider_id="openai",
        model="gpt-4o-mini",
        api_key_ciphertext=model_credentials.encrypt_secret(OLD_KEY),
        verified_at="2026-12-13T00:00:00Z",
    )
    model_config.invalidate_config_cache()
    config = model_config.effective_config()
    assert config.source == "saved"
    assert config.provider_id == "openai"
    assert config.provider == "openai_compat"


def test_custom_pin_fits_the_existing_provider_id_column():
    preset = model_config.ProviderPreset(
        id="x" * 23,
        label="Longest custom id",
        base_url="https://custom.example/v1",
        requires_key=True,
    )
    value = stored_provider_id(preset)
    assert len(value) <= 40
    profile_id, pin = parse_stored_provider_id(value)
    assert profile_id == preset.id
    assert pin is not None and len(pin) == 16

    fixed = model_config.ProviderPreset(
        id="openai",
        label="OpenAI",
        base_url="https://api.openai.com/v1",
        requires_key=True,
        is_fixed=True,
    )
    assert stored_provider_id(fixed) == "openai"


def test_pin_is_stable_across_equivalent_url_spellings():
    first = model_config.ProviderPreset(
        id="local_same",
        label="Same",
        base_url="https://Custom.Example:443/v1/",
        requires_key=True,
    )
    second = model_config.ProviderPreset(
        id="local_same",
        label="Same",
        base_url="https://custom.example/v1",
        requires_key=True,
    )
    value = stored_provider_id(first)
    assert saved_binding_state(value, second) == "valid"

    changed_path = model_config.ProviderPreset(
        id="local_same",
        label="Same",
        base_url="https://custom.example/v2",
        requires_key=True,
    )
    assert saved_binding_state(value, changed_path) == "changed"

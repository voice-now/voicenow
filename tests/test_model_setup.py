"""Optional in-app model setup: readiness alias, precedence, storage, owner routes.

Every endpoint here is a local stub fixture on 127.0.0.1 — no test reaches a
model provider. The one exception is the explicit "a live destination is never
called" assertions, which monkeypatch the probe to fail if it runs.
"""

from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from src import install_checks, model_config, model_credentials

TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "22222222-2222-2222-2222-222222222222"
OWNER = "33333333-3333-3333-3333-333333333333"
SECRET_KEY = "sk-test-only-not-a-real-key-0001"


class StubCatalog:
    """What the stub ``/models`` endpoint answers, and what it saw."""

    def __init__(self, models: list[str] | None = None, status: int = 200) -> None:
        self.models = ["llama3.2"] if models is None else models
        self.status = status
        self.paths: list[str] = []
        self.auth_headers: list[str | None] = []
        self.bodies: list[bytes] = []
        self.chat_requests: list[dict] = []
        self.reply = "Halo, ini balasan dari model lokal uji."

    def handler(self):
        stub = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "StubCatalog/1"

            def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler contract
                stub.paths.append(self.path)
                stub.auth_headers.append(self.headers.get("Authorization"))
                body = json.dumps(
                    {"object": "list", "data": [{"id": name} for name in stub.models]}
                ).encode()
                self.send_response(stub.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self) -> None:  # noqa: N802 - chat completions fixture
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                stub.bodies.append(body)
                stub.paths.append(self.path)
                stub.auth_headers.append(self.headers.get("Authorization"))
                try:
                    stub.chat_requests.append(json.loads(body or b"{}"))
                except ValueError:
                    stub.chat_requests.append({})
                answer = json.dumps(
                    {
                        "model": stub.chat_requests[-1].get("model", ""),
                        "choices": [
                            {
                                "message": {"role": "assistant", "content": stub.reply},
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 3, "completion_tokens": 5},
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *args: object) -> None:
                """Keep pytest output clean."""

        return Handler


@pytest.fixture()
def catalog():
    """A local ``/v1/models`` stub; yields ``(stub, base_url)``."""
    stub = StubCatalog()
    server = ThreadingHTTPServer(("127.0.0.1", 0), stub.handler())
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield stub, f"http://127.0.0.1:{server.server_address[1]}/v1"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.fixture(autouse=True)
def _clean_model_env(monkeypatch):
    """No inherited LLM configuration and a deterministic credential cipher."""
    for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "LLM_PROVIDER", "LLM_CONFIG_ORIGIN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("JWT_SECRET", "test-only-jwt-secret-for-derivation")
    monkeypatch.delenv(model_credentials.ENV_KEY, raising=False)
    install_checks.reset_model_check_cache()
    model_config.invalidate_config_cache()
    model_config.reset_probe_cache()
    yield
    install_checks.reset_model_check_cache()
    model_config.invalidate_config_cache()
    model_config.reset_probe_cache()


@pytest.fixture()
def local_preset(monkeypatch, catalog):
    """A server-defined preset that points at the fixture instead of the internet."""
    _stub, base_url = catalog
    preset = model_config.ProviderPreset(
        id="test_local",
        label="Local test provider",
        base_url=base_url,
        requires_key=True,
        default_model="llama3.2",
        is_fixed=True,
    )
    monkeypatch.setattr(
        model_config,
        "PRESETS",
        {**model_config.PRESETS, preset.id: preset},
    )
    return preset


def _closed_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


# ---------------------------------------------------------------------------
# Ollama alias and exact matching
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [
        ("http://ollama:11434/v1", True),
        ("http://127.0.0.1:11434/v1", True),
        ("https://llm.test/v1", False),
        ("http://localhost:8000/v1", False),
        ("", False),
    ],
)
def test_ollama_target_is_positively_identified(base_url: str, expected: bool) -> None:
    assert model_config.is_ollama_target(base_url) is expected


def test_bundled_ollama_missing_tag_matches_latest() -> None:
    assert model_config.model_matches("llama3.2", ["llama3.2:latest"], ollama=True) == "llama3.2:latest"


def test_the_reported_ollama_false_negative_is_fixed(monkeypatch, catalog):
    """RC: configured llama3.2, /models answers llama3.2:latest, check said no."""
    stub, base_url = catalog
    stub.models = ["llama3.2:latest"]
    monkeypatch.setattr(model_config, "is_ollama_target", lambda url: True)
    monkeypatch.setenv("LLM_BASE_URL", base_url)
    monkeypatch.setenv("LLM_MODEL", "llama3.2")

    readiness = model_config.probe(base_url, "ollama", "llama3.2")
    assert readiness.state == model_config.STATE_VERIFIED
    assert readiness.resolved_model == "llama3.2:latest"

    checked = install_checks.model_check()
    assert checked == {"configured": True, "provider": "openai_compat", "model": "llama3.2"}


def test_the_same_alias_is_a_false_positive_off_ollama(monkeypatch, catalog):
    stub, base_url = catalog
    stub.models = ["llama3.2:latest"]
    monkeypatch.setenv("LLM_BASE_URL", base_url)
    monkeypatch.setenv("LLM_MODEL", "llama3.2")

    checked = install_checks.model_check()
    assert checked["configured"] is False
    assert checked["reason"] == "model not listed"


def test_explicit_tag_is_never_rewritten() -> None:
    assert model_config.model_matches("llama3.2:7b", ["llama3.2:latest"], ollama=True) is None
    assert model_config.model_matches("llama3.2:7b", ["llama3.2:7b"], ollama=True) == "llama3.2:7b"


def test_non_ollama_endpoint_keeps_exact_matching() -> None:
    assert model_config.model_matches("llama3.2", ["llama3.2:latest"], ollama=False) is None
    assert model_config.model_matches("qwen2.5:7b", ["qwen2.5:7b"], ollama=False) == "qwen2.5:7b"


def test_catalog_probe_distinguishes_the_states(catalog):
    stub, base_url = catalog
    stub.models = ["llama3.2:latest"]
    assert model_config.probe(base_url, "k", "llama3.2").state == model_config.STATE_MODEL_MISSING

    stub.models = ["llama3.2"]
    assert model_config.probe(base_url, "k", "llama3.2").state == model_config.STATE_VERIFIED

    stub.status = 401
    assert model_config.probe(base_url, "k", "llama3.2").state == model_config.STATE_INVALID_KEY

    stub.status = 503
    assert model_config.probe(base_url, "k", "llama3.2").state == model_config.STATE_LOADING

    stub.status = 500
    assert model_config.probe(base_url, "k", "llama3.2").state == model_config.STATE_UNREACHABLE

    assert (
        model_config.probe(f"http://127.0.0.1:{_closed_port()}/v1", "k", "m").state
        == model_config.STATE_UNREACHABLE
    )


def test_the_catalog_read_is_a_get_with_a_bounded_key_and_no_body(catalog):
    stub, base_url = catalog
    model_config.probe(base_url, SECRET_KEY, "llama3.2")
    assert stub.paths == ["/v1/models"]
    assert stub.auth_headers == [f"Bearer {SECRET_KEY}"]
    assert stub.bodies == []


def test_redirects_are_refused_so_a_saved_key_is_not_forwarded(catalog):
    class _Redirect(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            self.send_response(302)
            self.send_header("Location", "http://example.invalid/steal")
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Redirect)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}/v1"
        result = model_config.probe(base, "secret", "m")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    assert result.state == model_config.STATE_UNREACHABLE


# ---------------------------------------------------------------------------
# Precedence: operator → saved → bundled → none
# ---------------------------------------------------------------------------


def test_environment_is_classified_as_bundled_exactly_at_the_compose_defaults():
    env = {
        "LLM_BASE_URL": model_config.BUNDLED_BASE_URL,
        "LLM_API_KEY": model_config.BUNDLED_API_KEY,
        "LLM_MODEL": model_config.BUNDLED_MODEL,
    }
    assert model_config.env_source(env) == "bundled"
    # A different model or key on the bundled container is still the bundled
    # fallback, so the in-app form remains usable there.
    assert model_config.env_source({**env, "LLM_MODEL": "llama3.1"}) == "bundled"
    assert model_config.env_source({**env, "LLM_API_KEY": "sk-local-placeholder"}) == "bundled"
    # A remote Ollama host is operator-managed, not the bundled fallback.
    assert model_config.env_source({**env, "LLM_BASE_URL": "http://192.168.1.5:11434/v1"}) == "operator"
    assert model_config.env_source({**env, "LLM_BASE_URL": "https://api.example/v1"}) == "operator"
    assert model_config.env_source({}) == "none"
    assert model_config.env_source({"LLM_MODEL": "only-a-model"}) == "operator"
    assert model_config.env_source({"LLM_BASE_URL": "http://ollama:8080/v1"}) == "operator"


def test_origin_marker_overrides_the_heuristic():
    env = {"LLM_BASE_URL": model_config.BUNDLED_BASE_URL, "LLM_CONFIG_ORIGIN": "operator"}
    assert model_config.env_source(env) == "operator"
    env["LLM_BASE_URL"] = "https://api.example/v1"
    env["LLM_CONFIG_ORIGIN"] = "bundled"
    assert model_config.env_source(env) == "bundled"


def test_operator_env_wins_over_a_saved_row(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://operator.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "operator-key")
    monkeypatch.setenv("LLM_MODEL", "operator-model")
    monkeypatch.setattr(
        model_config, "load_saved_config", lambda **kwargs: _saved_row()
    )
    config = model_config.effective_config()
    assert config.source == "operator"
    assert config.base_url == "https://operator.example/v1"
    assert config.model == "operator-model"


def test_saved_row_wins_over_the_bundled_default(monkeypatch, catalog):
    _stub, base_url = catalog
    monkeypatch.setenv("LLM_BASE_URL", model_config.BUNDLED_BASE_URL)
    monkeypatch.setenv("LLM_API_KEY", model_config.BUNDLED_API_KEY)
    monkeypatch.setattr(
        model_config,
        "PRESETS",
        {
            **model_config.PRESETS,
            "test_local": model_config.ProviderPreset(
                id="test_local",
                label="Test",
                base_url=base_url,
                requires_key=True,
                is_fixed=True,
            ),
        },
    )
    monkeypatch.setattr(
        model_config,
        "load_saved_config",
        lambda **kwargs: _saved_row(provider_id="test_local", model="saved-model"),
    )
    config = model_config.effective_config()
    assert config.source == "saved"
    assert config.base_url == base_url
    assert config.model == "saved-model"
    assert config.api_key == SECRET_KEY


def test_unconfigured_install_resolves_to_none(monkeypatch):
    monkeypatch.setattr(model_config, "load_saved_config", lambda **kwargs: None)
    assert model_config.effective_config().source == "none"


def test_effective_llm_env_leaves_existing_installs_untouched(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", model_config.BUNDLED_BASE_URL)
    monkeypatch.setenv("LLM_MODEL", model_config.BUNDLED_MODEL)
    env = {"LLM_BASE_URL": model_config.BUNDLED_BASE_URL, "LLM_MODEL": "llama3.2"}
    assert model_config.effective_llm_env(env) is env

    operator = {"LLM_BASE_URL": "https://operator.example/v1", "LLM_API_KEY": "k"}
    assert model_config.effective_llm_env(operator) is operator


def test_effective_llm_env_overlays_only_a_saved_destination(monkeypatch, catalog):
    _stub, base_url = catalog
    monkeypatch.setattr(
        model_config,
        "PRESETS",
        {
            **model_config.PRESETS,
            "test_local": model_config.ProviderPreset(
                id="test_local",
                label="Test",
                base_url=base_url,
                requires_key=True,
                is_fixed=True,
            ),
        },
    )
    monkeypatch.setattr(
        model_config,
        "load_saved_config",
        lambda **kwargs: _saved_row(provider_id="test_local", model="saved-model"),
    )
    overlay = model_config.effective_llm_env({"LLM_BASE_URL": model_config.BUNDLED_BASE_URL})
    assert overlay["LLM_BASE_URL"] == base_url
    assert overlay["LLM_MODEL"] == "saved-model"
    assert overlay["LLM_API_KEY"] == SECRET_KEY
    assert overlay["LLM_PROVIDER"] == model_config.ADAPTER


def test_the_live_registry_consumes_the_saved_row_and_survives_a_restart(monkeypatch, catalog):
    """Not a parallel store: the provider adapter is built from the saved row."""
    from src.providers.openai_compat import OpenAICompatProvider
    from src.providers.registry import ProviderRegistry

    _stub, base_url = catalog
    monkeypatch.setenv("LLM_BASE_URL", model_config.BUNDLED_BASE_URL)
    monkeypatch.setattr(
        model_config,
        "PRESETS",
        {
            **model_config.PRESETS,
            "test_local": model_config.ProviderPreset(
                id="test_local",
                label="Test",
                base_url=base_url,
                requires_key=True,
                is_fixed=True,
            ),
        },
    )
    monkeypatch.setattr(
        model_config,
        "load_saved_config",
        lambda **kwargs: _saved_row(provider_id="test_local", model="saved-model"),
    )

    provider = ProviderRegistry().resolve("llm")
    assert isinstance(provider, OpenAICompatProvider)
    config = provider.config()
    assert config.base_url == base_url
    assert config.model == "saved-model"
    assert config.api_key == SECRET_KEY

    # A restart has no in-memory authoring state: the row alone rebuilds it.
    model_config.invalidate_config_cache()
    again = ProviderRegistry().resolve("llm")
    assert again.config().model == "saved-model"


def test_public_readiness_never_reads_the_saved_row(monkeypatch):
    """An anonymous page load must not probe form-supplied credentials."""
    called: list[int] = []

    def _must_not_run(**kwargs):
        called.append(1)
        raise AssertionError("public readiness read the saved row")

    monkeypatch.setattr(model_config, "load_saved_config", _must_not_run)
    monkeypatch.setenv("LLM_BASE_URL", f"http://127.0.0.1:{_closed_port()}/v1")
    monkeypatch.setenv("LLM_MODEL", "llama3.2")
    assert install_checks.model_check()["configured"] is False
    assert called == []


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


def test_credentials_are_ciphertext_and_never_plaintext():
    ciphertext = model_credentials.encrypt_secret(SECRET_KEY)
    assert SECRET_KEY not in ciphertext
    assert model_credentials.decrypt_secret(ciphertext) == SECRET_KEY
    assert model_credentials.key_hint(SECRET_KEY) == "…0001"
    assert model_credentials.storage_key_source() == "derived"


def test_a_dedicated_key_is_preferred_and_validated(monkeypatch):
    from cryptography.fernet import Fernet

    dedicated = Fernet.generate_key().decode()
    monkeypatch.setenv(model_credentials.ENV_KEY, dedicated)
    assert model_credentials.storage_key_source() == "dedicated"
    ciphertext = model_credentials.encrypt_secret(SECRET_KEY)
    assert model_credentials.decrypt_secret(ciphertext) == SECRET_KEY

    monkeypatch.setenv(model_credentials.ENV_KEY, "not-a-fernet-key")
    assert model_credentials.storage_ready() is False
    with pytest.raises(model_credentials.CredentialStorageError):
        model_credentials.encrypt_secret("x")


def test_missing_server_secret_fails_closed(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    assert model_credentials.storage_key_source() == "missing"
    assert model_credentials.storage_ready() is False
    with pytest.raises(model_credentials.CredentialStorageError):
        model_credentials.encrypt_secret(SECRET_KEY)


def _saved_row(provider_id: str = "test_local", model: str = "llama3.2") -> model_config.SavedConfig:
    return model_config.SavedConfig(
        tenant_id=TENANT,
        provider_id=provider_id,
        model=model,
        api_key_ciphertext=model_credentials.encrypt_secret(SECRET_KEY),
        verified_at="2026-12-13T00:00:00Z",
    )


# ---------------------------------------------------------------------------
# Owner routes
# ---------------------------------------------------------------------------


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
    """Swap the DB boundary for an in-memory row used by both save and runtime."""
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


def test_staff_and_cross_tenant_callers_are_refused_before_any_probe(monkeypatch, client, local_preset):
    probed: list[int] = []
    monkeypatch.setattr(
        model_config, "probe", lambda *a, **k: probed.append(1) or model_config.Readiness("unreachable")
    )
    _as_owner(monkeypatch, role="staff")
    assert client.get("/api/model/status").status_code == 403

    _as_owner(monkeypatch, tenant=OTHER_TENANT)
    assert client.get("/api/model/status").status_code == 403
    response = client.post(
        "/api/model/save",
        json={"provider_id": local_preset.id, "model": "llama3.2", "api_key": SECRET_KEY},
    )
    assert response.status_code == 403
    assert probed == []


def test_authorized_owner_saves_and_reloads_a_verified_destination(
    monkeypatch, client, local_preset
):
    _as_owner(monkeypatch)
    state = _fake_store(monkeypatch)

    response = client.post(
        "/api/model/save",
        json={"provider_id": local_preset.id, "model": "llama3.2", "api_key": SECRET_KEY},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["saved"] is True
    assert body["state"] == "verified"
    assert body["source"] == "saved"
    assert body["model"] == "llama3.2"
    assert body["key_hint"] == "…0001"
    assert SECRET_KEY not in response.text
    assert local_preset.base_url not in response.text
    assert state["row"] is not None
    assert state["row"].api_key_ciphertext
    assert SECRET_KEY not in state["row"].api_key_ciphertext

    status = client.get("/api/model/status")
    assert status.status_code == 200
    assert status.json()["state"] == "verified"
    assert status.json()["model"] == "llama3.2"
    assert SECRET_KEY not in status.text
    assert local_preset.base_url not in status.text


def test_save_rotates_the_key_and_keeps_the_previous_row_on_failure(
    monkeypatch, client, local_preset
):
    _as_owner(monkeypatch)
    state = _fake_store(monkeypatch)
    first = client.post(
        "/api/model/save",
        json={"provider_id": local_preset.id, "model": "llama3.2", "api_key": SECRET_KEY},
    )
    assert first.status_code == 200
    previous = state["row"]

    rotated = client.post(
        "/api/model/save",
        json={"provider_id": local_preset.id, "model": "llama3.2", "api_key": "sk-rotated-key-0002"},
    )
    assert rotated.status_code == 200
    assert state["row"] is not None
    assert state["row"].api_key_ciphertext != previous.api_key_ciphertext

    import src.unified_server_model_routes as routes

    monkeypatch.setattr(
        routes.model_config,
        "probe",
        lambda *a, **k: model_config.Readiness(
            model_config.STATE_LOADING, reason=model_config.REASON_LOADING
        ),
    )
    failed = client.post(
        "/api/model/save",
        json={"provider_id": local_preset.id, "model": "llama3.2", "api_key": "sk-third-key-0003"},
    )
    assert failed.status_code == 409
    assert failed.json()["detail"]["code"] == "loading"
    assert state["row"].model == "llama3.2"
    # The last verified key is still the rotated one, not the rejected third.
    assert model_credentials.decrypt_secret(state["row"].api_key_ciphertext) == "sk-rotated-key-0002"


def test_unknown_destination_and_bad_model_are_refused_before_any_request(monkeypatch, client, local_preset):
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)

    import src.unified_server_model_routes as routes

    def _must_not_probe(*args, **kwargs):
        raise AssertionError("an unvalidated destination reached the network")

    monkeypatch.setattr(routes.model_config, "probe", _must_not_probe)

    unknown = client.post(
        "/api/model/save",
        json={"provider_id": "https://evil.example", "model": "m", "api_key": SECRET_KEY},
    )
    assert unknown.status_code == 422
    assert unknown.json()["detail"]["code"] == "unknown_provider"

    bad_model = client.post(
        "/api/model/save",
        json={"provider_id": local_preset.id, "model": "bad\nmodel", "api_key": SECRET_KEY},
    )
    assert bad_model.status_code == 422
    assert bad_model.json()["detail"]["code"] == "invalid_model"

    bad_key = client.post(
        "/api/model/save",
        json={"provider_id": local_preset.id, "model": "m", "api_key": "key\r\nInjected: 1"},
    )
    assert bad_key.status_code == 422
    assert bad_key.json()["detail"]["code"] == "invalid_key_format"


def test_operator_managed_install_is_read_only(monkeypatch, client, local_preset):
    _as_owner(monkeypatch)
    monkeypatch.setenv("LLM_BASE_URL", "https://operator.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "operator-key")
    monkeypatch.setenv("LLM_MODEL", "operator-model")

    called: list[int] = []
    monkeypatch.setattr(model_config, "probe", lambda *a, **k: called.append(1) or None)
    response = client.post(
        "/api/model/save",
        json={"provider_id": local_preset.id, "model": "m", "api_key": SECRET_KEY},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "operator_managed"
    assert called == []


def test_framework_422_does_not_echo_the_submitted_key(monkeypatch, client):
    _as_owner(monkeypatch)
    response = client.post(
        "/api/model/save",
        json={
            "provider_id": "openai",
            "model": "m",
            "api_key": SECRET_KEY,
            "tenant_id": TENANT,
            "base_url": "https://evil.example",
        },
    )
    assert response.status_code == 422
    assert SECRET_KEY not in response.text
    assert "evil.example" not in response.text
    assert "tenant_id" not in response.text
    assert response.json()["detail"]["code"] == "invalid_request"


def test_test_endpoint_writes_nothing_and_reports_the_catalog_state(monkeypatch, client, local_preset):
    _as_owner(monkeypatch)
    state = _fake_store(monkeypatch)
    response = client.post(
        "/api/model/test",
        json={"provider_id": local_preset.id, "model": "llama3.2", "api_key": SECRET_KEY},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["saved"] is False
    assert body["state"] == "verified"
    assert body["checked"] == "models_catalog"
    assert state["row"] is None


def test_test_and_save_are_rate_limited(monkeypatch, client, local_preset):
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)
    payload = {"provider_id": local_preset.id, "model": "llama3.2", "api_key": SECRET_KEY}
    codes = [client.post("/api/model/test", json=payload).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10
    assert codes[10] == 429


def test_a_saved_destination_drives_a_real_chat_completion_after_restart(
    monkeypatch, client, local_preset, catalog
):
    """The row saved through the route is what the live LLM adapter uses.

    The provider fixture answers both `/v1/models` and `/v1/chat/completions`,
    so this is the real `OpenAICompatProvider.complete` path, not a parallel
    simulation. `reset_registry()` plus a cold config cache stands in for an API
    restart: the row is the only state carried across it.
    """
    import asyncio

    from src.providers.llm import LLMMessage, LLMRequest
    from src.providers.registry import ProviderRegistry, reset_registry

    stub, base_url = catalog
    assert base_url.startswith("http://127.0.0.1:")
    _as_owner(monkeypatch)
    _fake_store(monkeypatch)
    monkeypatch.setenv("LLM_BASE_URL", model_config.BUNDLED_BASE_URL)

    saved = client.post(
        "/api/model/save",
        json={"provider_id": local_preset.id, "model": "llama3.2", "api_key": SECRET_KEY},
    )
    assert saved.status_code == 200, saved.text

    provider = ProviderRegistry().resolve("llm")
    config = provider.config()
    assert config.base_url == base_url
    assert config.model == "llama3.2"
    assert config.api_key == SECRET_KEY

    answer = asyncio.run(
        provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="Halo")]))
    )
    assert answer.text == stub.reply
    assert stub.chat_requests[-1]["model"] == "llama3.2"
    assert stub.auth_headers[-1] == f"Bearer {SECRET_KEY}"

    # Restart: no registry singleton, no config cache, same row -> same model.
    reset_registry()
    model_config.invalidate_config_cache()
    after = ProviderRegistry().resolve("llm")
    second = asyncio.run(
        after.complete(LLMRequest(messages=[LLMMessage(role="user", content="Lagi")]))
    )
    assert second.text == stub.reply
    reset_registry()


def test_readiness_cache_is_scoped_to_the_destination(monkeypatch, catalog):
    stub, base_url = catalog
    stub.models = ["m"]
    config = model_config.EffectiveConfig(
        source="saved", base_url=base_url, api_key="key-one", model="m", provider_id="test_local"
    )
    assert model_config.readiness(config).state == model_config.STATE_VERIFIED
    assert len(stub.paths) == 1
    # Same endpoint/model, rotated key: the cached answer must not be reused.
    rotated = model_config.EffectiveConfig(
        source="saved", base_url=base_url, api_key="key-two", model="m", provider_id="test_local"
    )
    model_config.readiness(rotated)
    assert len(stub.paths) == 2


def test_migration_is_additive_and_grants_only_service_role():
    sql = (Path(__file__).resolve().parent.parent / "migrations" / "0012_model_provider_config.sql").read_text()
    assert "create table if not exists public.tenant_model_config" in sql
    assert "enable row level security" in sql
    assert "grant select, insert, update, delete on public.tenant_model_config to service_role" in sql
    assert "revoke all on public.tenant_model_config from anon" in sql
    assert "schema_migrations" not in sql

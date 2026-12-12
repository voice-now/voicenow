"""The first-run "Model endpoint" row must be a real probe, not adapter construction.

Every endpoint here is a local stub: no test reaches a model provider. The probe
is driven through ``src.install_checks`` (and once through the public route) so
the tests also pin the non-secret payload: neither the URL nor the key may leak.
"""

from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from src import install_checks

MODEL = "qwen2.5:7b"
SECRET_KEY = "sk-test-only-not-a-real-key"


class StubModels:
    """What the stub ``/models`` endpoint should answer, and what it saw."""

    def __init__(self, models: list[str] | None = None, status: int = 200) -> None:
        self.models = [MODEL] if models is None else models
        self.status = status
        self.paths: list[str] = []
        self.auth_headers: list[str | None] = []


class _ModelsHandler(BaseHTTPRequestHandler):
    server_version = "StubModels/1"

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler contract
        stub: StubModels = self.server.stub  # type: ignore[attr-defined]
        stub.paths.append(self.path)
        stub.auth_headers.append(self.headers.get("Authorization"))
        body = json.dumps(
            {"object": "list", "data": [{"id": name, "object": "model"} for name in stub.models]}
        ).encode()
        self.send_response(stub.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        """Keep pytest output clean."""


@pytest.fixture()
def model_endpoint():
    """A local ``/v1/models`` stub; yields ``(stub, base_url)``."""
    stub = StubModels()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ModelsHandler)
    server.stub = stub  # type: ignore[attr-defined]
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
def _fresh_probe_cache():
    install_checks.reset_model_check_cache()
    yield
    install_checks.reset_model_check_cache()


@pytest.fixture()
def llm_env(monkeypatch):
    """Start every probe test from "no LLM configured"."""
    for var in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "LLM_PROVIDER"):
        monkeypatch.delenv(var, raising=False)
    return monkeypatch


def test_no_base_url_is_not_configured_without_calling_anything(llm_env):
    result = install_checks.model_check()

    assert result == {"configured": False, "provider": None, "reason": "no endpoint configured"}


def test_no_base_url_keeps_a_selected_provider_but_stays_unconfigured(llm_env):
    llm_env.setenv("LLM_PROVIDER", "openai_compat")

    result = install_checks.model_check()

    assert result["configured"] is False
    assert result["provider"] == "openai_compat"
    assert result["reason"] == "no endpoint configured"


def test_an_endpoint_listing_the_model_is_configured(llm_env, model_endpoint):
    stub, base_url = model_endpoint
    llm_env.setenv("LLM_BASE_URL", base_url)
    llm_env.setenv("LLM_MODEL", MODEL)

    result = install_checks.model_check()

    assert result == {"configured": True, "provider": "openai_compat", "model": MODEL}
    assert stub.paths == ["/v1/models"]


def test_an_endpoint_listing_other_models_only_is_not_configured(llm_env, model_endpoint):
    stub, base_url = model_endpoint
    stub.models = ["some-other-model"]
    llm_env.setenv("LLM_BASE_URL", base_url)
    llm_env.setenv("LLM_MODEL", MODEL)

    result = install_checks.model_check()

    assert result == {
        "configured": False,
        "provider": "openai_compat",
        "reason": "model not listed",
    }


def test_an_empty_llm_model_accepts_any_listed_model(llm_env, model_endpoint):
    _stub, base_url = model_endpoint
    llm_env.setenv("LLM_BASE_URL", base_url)

    result = install_checks.model_check()

    assert result == {"configured": True, "provider": "openai_compat", "model": MODEL}


def test_a_refused_connection_is_unreachable_not_an_exception(llm_env):
    llm_env.setenv("LLM_BASE_URL", f"http://127.0.0.1:{_closed_port()}/v1")

    result = install_checks.model_check()

    assert result["configured"] is False
    assert result["reason"] == "endpoint unreachable"


def test_a_non_200_answer_is_unreachable(llm_env, model_endpoint):
    stub, base_url = model_endpoint
    stub.status = 500
    llm_env.setenv("LLM_BASE_URL", base_url)

    result = install_checks.model_check()

    assert result["configured"] is False
    assert result["reason"] == "endpoint unreachable"


def test_the_bearer_key_is_sent_only_when_set(llm_env, model_endpoint):
    stub, base_url = model_endpoint
    llm_env.setenv("LLM_BASE_URL", base_url)

    install_checks.model_check()
    llm_env.setenv("LLM_API_KEY", SECRET_KEY)
    install_checks.reset_model_check_cache()
    install_checks.model_check()

    assert stub.auth_headers == [None, f"Bearer {SECRET_KEY}"]


def test_the_probe_is_cached_for_ten_seconds_and_can_be_reset(llm_env, model_endpoint):
    stub, base_url = model_endpoint
    llm_env.setenv("LLM_BASE_URL", base_url)

    first = install_checks.model_check()
    second = install_checks.model_check()
    install_checks.reset_model_check_cache()
    third = install_checks.model_check()

    assert first == second == third
    assert len(stub.paths) == 2, "one probe inside the cache window, one after reset"
    assert install_checks.PROBE_TIMEOUT_SECONDS == 2.5
    assert install_checks.CACHE_TTL_SECONDS == 10.0


def test_install_state_route_returns_the_probe_without_any_secret(llm_env, model_endpoint):
    from fastapi.testclient import TestClient

    import src.unified_server as us
    import src.unified_server_install_routes as routes

    stub, base_url = model_endpoint
    llm_env.setenv("LLM_BASE_URL", base_url)
    llm_env.setenv("LLM_API_KEY", SECRET_KEY)
    llm_env.setenv("LLM_MODEL", MODEL)
    llm_env.setattr(
        routes.install,
        "install_state",
        lambda: routes.install.InstallState(
            claimed=False,
            business_name=None,
            tenant_id=None,
            tenant_count=0,
            signup_mode="owner_only",
            allow_additional_tenants=False,
            signup_open=True,
        ),
    )

    response = TestClient(us.app).get("/api/install/state")

    assert response.status_code == 200, response.text
    assert response.json()["checks"] == {
        "database": True,
        "model": {"configured": True, "provider": "openai_compat", "model": MODEL},
    }
    assert base_url not in response.text
    assert SECRET_KEY not in response.text
    assert stub.paths == ["/v1/models"]


def test_the_route_says_model_not_listed_without_leaking_the_endpoint(llm_env, model_endpoint):
    from fastapi.testclient import TestClient

    import src.unified_server as us
    import src.unified_server_install_routes as routes

    stub, base_url = model_endpoint
    stub.models = ["unrelated-model"]
    llm_env.setenv("LLM_BASE_URL", base_url)
    llm_env.setenv("LLM_MODEL", MODEL)
    llm_env.setattr(
        routes.install,
        "install_state",
        lambda: routes.install.InstallState(
            claimed=False,
            business_name=None,
            tenant_id=None,
            tenant_count=0,
            signup_mode="owner_only",
            allow_additional_tenants=False,
            signup_open=True,
        ),
    )

    response = TestClient(us.app).get("/api/install/state")

    assert response.status_code == 200, response.text
    model = response.json()["checks"]["model"]
    assert model == {
        "configured": False,
        "provider": "openai_compat",
        "reason": "model not listed",
    }
    assert base_url not in response.text


def _closed_port() -> int:
    """A port nothing listens on, so the connect is refused immediately."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])

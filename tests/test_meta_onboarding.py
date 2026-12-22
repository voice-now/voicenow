"""Tests for the one-paste WhatsApp onboarding package.

No live Meta call is made anywhere: every Graph interaction runs through
``httpx.MockTransport`` with a recorded payload. The state store is patched at
the two functions the service uses, so the transition rules are exercised
without a database.
"""

from __future__ import annotations

import errno
import logging
import socket
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from src.meta_graph_setup import (
    MetaGraphClient,
    problem_for_payload,
    verify_setup,
)
from src.meta_onboarding import discover as discover_mod
from src.meta_onboarding import service, state as state_mod, subscribe as subscribe_mod
from src.meta_onboarding import steps as service_steps, store as onboarding_store
from src.meta_onboarding import verify as verify_mod
from src.meta_onboarding import webhook as webhook_mod
from src.providers.base import ProviderUnavailable

GRAPH = "https://graph.facebook.com/v21.0"


def _client(handler, token: str = "EAA" + "x" * 160) -> MetaGraphClient:
    return MetaGraphClient(token, transport=httpx.MockTransport(handler), sleep=lambda _s: None)


def _json(request: httpx.Request) -> dict:
    return dict(request.url.params)


# ---------------------------------------------------------------------------
# Shape validation
# ---------------------------------------------------------------------------


def test_shape_validation_accepts_a_real_looking_triple():
    credentials = verify_mod.validate_credentials("1234567890", "a" * 32, "EAA" + "b" * 160)
    assert credentials.app_id == "1234567890"
    assert credentials.app_secret == "a" * 32
    eag = verify_mod.validate_credentials("1234567890", "a" * 32, "EAG" + "c" * 160)
    assert eag.token == "EAG" + "c" * 160
    other = verify_mod.validate_credentials("1234567890", "a" * 32, "EAZ" + "d" * 160)
    assert other.token == "EAZ" + "d" * 160


@pytest.mark.parametrize(
    ("app_id", "secret", "token", "field"),
    [
        ("12ab", "a" * 32, "EAA" + "b" * 160, "app_id"),
        ("1234567890", "not-hex", "EAA" + "b" * 160, "app_secret"),
        ("1234567890", "a" * 32, "short", "token"),
        ("1234567890", "a" * 32, "b" * 200, "token"),
        ("1234567890", "a" * 32, "EAA" + "b" * 97, "token"),
        ("1234567890", "a" * 32, "eaa" + "b" * 160, "token"),
        ("1234567890", "a" * 32, "Eaa" + "b" * 160, "token"),
        ("1234567890", "a" * 32, "EAA" + "b" * 80 + " " + "b" * 80, "token"),
        ("1234567890", "a" * 32, "deadbeef" * 4, "token"),
    ],
)
def test_shape_validation_rejects_with_the_exact_sentence(app_id, secret, token, field):
    with pytest.raises(verify_mod.InvalidCredential) as caught:
        verify_mod.validate_credentials(app_id, secret, token)
    assert caught.value.field == field
    assert caught.value.message == verify_mod.MESSAGES[field]


# ---------------------------------------------------------------------------
# Error mapping
# ---------------------------------------------------------------------------


def test_error_190_expired_token_names_the_next_action():
    problem = problem_for_payload({"error": {"code": 190, "message": "Session has expired"}})
    assert problem.kind == "token_expired"
    assert problem.graph_code == 190
    assert "System User" in problem.next_step


def test_error_190_unparseable_value_is_a_shape_problem_not_an_expiry():
    problem = problem_for_payload(
        {"error": {"code": 190, "message": "Cannot parse access token"}}
    )
    assert problem.kind == "invalid_token_format"


def test_error_200_names_the_missing_permission():
    problem = problem_for_payload({"error": {"code": 200, "message": "Permissions error"}})
    assert problem.kind == "missing_permission"
    assert "whatsapp_business_management" in problem.message
    assert "whatsapp_business_management" in problem.next_step


def test_error_100_quotes_meta_but_never_the_token():
    problem = problem_for_payload(
        {"error": {"code": 100, "message": "Invalid parameter phone_number_id value EAAsecret"}},
        redact=lambda text: text.replace("EAAsecret", "[redacted]"),
    )
    assert problem.kind == "invalid_parameter"
    assert "phone_number_id" in problem.message
    assert "EAAsecret" not in problem.message


@pytest.mark.parametrize("code", [4, 613])
def test_rate_limit_codes_say_when_to_retry(code):
    problem = problem_for_payload({"error": {"code": code, "message": "Application request limit reached"}})
    assert problem.kind == "rate_limited"
    assert "Wait" in problem.next_step


def _unreachable(request: httpx.Request) -> httpx.Response:
    # The same shape httpx produces on a host with no IPv6 route: a
    # ConnectError whose cause is ENETUNREACH.
    raise httpx.ConnectError("Network is unreachable", request=request) from OSError(
        errno.ENETUNREACH, "Network is unreachable"
    )


def test_ipv4_fallback_is_reported_separately_from_a_meta_outage():
    report = verify_setup(
        waba_id="1",
        phone_number_id="2",
        token="EAA" + "x" * 160,
        base_url="https://graph.facebook.com",
        transport=httpx.MockTransport(_unreachable),
    )
    assert report["network"]["ok"] is False
    assert report["network"]["ipv4_retry"] is True
    assert "IPv4 retry failed" in report["network"]["detail"]


def test_ipv4_fallback_failure_message_distinguishes_the_host_network():
    client = _client(_unreachable)
    original = socket.getaddrinfo

    def no_route(*_args, **_kwargs):
        raise OSError(errno.ENETUNREACH, "Network is unreachable")

    socket.getaddrinfo = no_route
    try:
        with pytest.raises(ProviderUnavailable):
            client.request("GET", "me")
    finally:
        socket.getaddrinfo = original
    assert client.ipv4_retry_used is True
    mapped = service._map(ProviderUnavailable("unreachable over IPv4"), client)
    assert "IPv6" in mapped.problem.message
    assert "IPv4" in mapped.problem.message


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def test_discovery_prefers_the_business_edges(monkeypatch):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        path = request.url.path
        if path.endswith("/me/businesses"):
            return httpx.Response(200, json={"data": [{"id": "900", "name": "Acme"}]})
        if path.endswith("/900/owned_whatsapp_business_accounts"):
            return httpx.Response(200, json={"data": [{"id": "111", "name": "Acme WABA"}]})
        if path.endswith("/900/client_whatsapp_business_accounts"):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(404, json={"error": {"code": 100, "message": "unknown edge"}})

    found = discover_mod.discover(_client(handler))
    assert found.path_used == discover_mod.PATH_BUSINESSES
    assert [candidate.waba_id for candidate in found.candidates] == ["111"]
    assert found.manual_required is False


def test_discovery_falls_back_to_assigned_accounts():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/me/businesses"):
            return httpx.Response(200, json={"data": []})
        if path.endswith("/me/assigned_whatsapp_business_accounts"):
            return httpx.Response(200, json={"data": [{"id": "222", "name": "Assigned"}]})
        return httpx.Response(404, json={"error": {"code": 100, "message": "no"}})

    found = discover_mod.discover(_client(handler))
    assert found.path_used == discover_mod.PATH_ASSIGNED
    assert [candidate.waba_id for candidate in found.candidates] == ["222"]


def test_discovery_matches_the_phone_number_on_a_candidate():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/me/businesses"):
            return httpx.Response(200, json={"data": [{"id": "900", "name": "Acme"}]})
        if "owned_whatsapp_business_accounts" in path:
            return httpx.Response(200, json={"data": [{"id": "111", "name": "One"}, {"id": "222", "name": "Two"}]})
        if "client_whatsapp_business_accounts" in path:
            return httpx.Response(200, json={"data": []})
        if path.endswith("/111/phone_numbers"):
            return httpx.Response(200, json={"data": [{"id": "555"}]})
        if path.endswith("/222/phone_numbers"):
            return httpx.Response(200, json={"data": [{"id": "777"}]})
        return httpx.Response(404, json={"error": {"code": 100, "message": "no"}})

    found = discover_mod.discover(_client(handler), phone_number_id="777")
    assert found.path_used == discover_mod.PATH_PHONE_MATCH
    assert found.matched_waba_id == "222"


def test_discovery_returns_the_manual_path_when_every_edge_is_empty():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": []})

    found = discover_mod.discover(_client(handler))
    assert found.candidates == []
    assert found.manual_required is True
    assert found.path_used == discover_mod.PATH_MANUAL


def test_discovery_stops_on_an_expired_token():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"code": 190, "message": "Session has expired"}})

    with pytest.raises(discover_mod.DiscoveryBlocked) as caught:
        discover_mod.discover(_client(handler))
    assert caught.value.problem.kind == "token_expired"


# ---------------------------------------------------------------------------
# Webhook payload and read-back
# ---------------------------------------------------------------------------


def test_subscription_payload_has_the_four_required_fields():
    params = webhook_mod.subscription_params(
        "123", callback="https://voice.example/api/meta/webhook", verify_token="vn-verify-abc"
    )
    assert params == {
        "object": "whatsapp_business_account",
        "callback_url": "https://voice.example/api/meta/webhook",
        "verify_token": "vn-verify-abc",
        "fields": "messages",
    }


def test_register_sends_the_payload_and_reads_it_back():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = _json(request)
        if request.method == "POST":
            seen.append(params)
            return httpx.Response(200, json={"success": True})
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "object": "whatsapp_business_account",
                        "callback_url": "https://voice.example/api/meta/webhook",
                        "fields": ["messages"],
                    }
                ]
            },
        )

    result = webhook_mod.register(
        _client(handler),
        "123",
        callback="https://voice.example/api/meta/webhook",
        verify_token="vn-verify-abc",
    )
    assert result.registered is True
    assert seen and seen[0]["fields"] == "messages"
    assert seen[0]["object"] == "whatsapp_business_account"
    assert seen[0]["verify_token"] == "vn-verify-abc"


def test_register_reports_a_callback_that_does_not_match():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"success": True})
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "object": "whatsapp_business_account",
                        "callback_url": "https://old.example/api/meta/webhook",
                        "fields": ["messages"],
                    }
                ]
            },
        )

    result = webhook_mod.register(
        _client(handler), "123", callback="https://voice.example/api/meta/webhook", verify_token="x"
    )
    assert result.registered is False
    assert result.problem is not None
    assert result.problem.kind == "webhook_mismatch"


# ---------------------------------------------------------------------------
# Public URL probe
# ---------------------------------------------------------------------------


def test_probe_accepts_the_challenge_only_when_the_body_matches():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=request.url.params["hub.challenge"])

    status = verify_mod.probe_handshake(
        "https://voice.example", "vn-verify-abc", transport=httpx.MockTransport(handler)
    )
    assert status.ok is True
    assert status.callback_url == "https://voice.example/api/meta/webhook"


def test_probe_reports_local_and_rejected_without_a_toast():
    local = verify_mod.probe_handshake("http://localhost:3001", "vn-verify-abc")
    assert local.ok is False and local.reason == "local"

    def rejected(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="nope")

    status = verify_mod.probe_handshake(
        "https://voice.example", "wrong", transport=httpx.MockTransport(rejected)
    )
    assert status.ok is False and status.reason == "rejected"
    report = verify_mod.public_report(status, "https://voice.example")
    assert report["blocked"] is True
    assert report["options"] == ["cloudflared", "tailscale_funnel"]


def test_probe_without_public_base_url_is_the_open_access_step():
    status = verify_mod.probe_handshake("", "vn-verify-abc")
    assert status.ok is False and status.reason == "empty"


# ---------------------------------------------------------------------------
# Token expiry (D4)
# ---------------------------------------------------------------------------


def test_expiry_warns_under_seven_days_and_understands_a_permanent_token():
    now = datetime(2026, 12, 9, tzinfo=timezone.utc)
    assert verify_mod.expiry_status(None, now=now)["never_expires"] is True
    assert verify_mod.expiry_status(now + timedelta(hours=3), now=now) == {
        "state": "expiring",
        "never_expires": False,
        "hours_remaining": 3,
    }
    assert verify_mod.expiry_status(now - timedelta(hours=1), now=now)["state"] == "expired"
    assert verify_mod.expiry_status(now + timedelta(days=30), now=now)["state"] == "ok"


def test_debug_token_reads_expiry_from_meta(monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url.copy_with(query=None))
        captured["params"] = _json(request)
        captured["auth"] = request.headers["Authorization"]
        return httpx.Response(200, json={"data": {"is_valid": True, "expires_at": 0, "scopes": ["whatsapp_business_management"]}})

    info = verify_mod.debug_token(
        "123", "a" * 32, "EAA" + "x" * 160, transport=httpx.MockTransport(handler)
    )
    assert info.is_valid is True and info.never_expires is True
    assert captured["params"]["input_token"].startswith("EAA")
    assert captured["auth"] == "Bearer 123|" + "a" * 32


# ---------------------------------------------------------------------------
# State machine and idempotency
# ---------------------------------------------------------------------------


def test_stages_advance_one_step_at_a_time():
    assert state_mod.can_advance("idle", "secrets_saved")
    assert state_mod.can_advance("number_ready", "inbound_proven")
    assert not state_mod.can_advance("idle", "token_verified")
    assert not state_mod.can_advance("idle", "inbound_proven")
    with pytest.raises(state_mod.StateError):
        state_mod.require_transition("idle", "app_linked")


def test_rerunning_a_finished_stage_reports_truth_instead_of_an_error():
    state_mod.require_transition("app_linked", "waba_resolved")  # earlier stage: no-op


def test_ids_are_masked_and_keys_are_stable():
    assert state_mod.mask_id("1234567890") == "…7890"
    assert state_mod.mask_id("") == ""
    assert state_mod.idempotency_key("a", 1) == state_mod.idempotency_key("a", 1)
    assert state_mod.idempotency_key("a", 1) != state_mod.idempotency_key("a", 2)


class _FakeState:
    """Minimal in-memory stand-in for the state store used by the service."""

    def __init__(self, stage: str = "token_verified", payload: dict | None = None):
        self.current = state_mod.OnboardingState(
            tenant_id="11111111-1111-1111-1111-111111111111",
            stage=stage,
            payload=payload or {},
        )
        self.writes: list[dict] = []

    def load(self, _tenant: str):
        return self.current

    def save(self, _tenant: str, *, stage=None, payload=None, skipped_at=None):
        self.writes.append({"stage": stage, "payload": payload or {}})
        next_payload = {**self.current.payload, **(payload or {})}
        next_stage = self.current.stage
        if stage and state_mod.RANK.get(stage, 0) > state_mod.RANK.get(self.current.stage, 0):
            next_stage = stage
        self.current = state_mod.OnboardingState(
            tenant_id=self.current.tenant_id, stage=next_stage, payload=next_payload
        )
        return self.current

    def advance(self, tenant: str, target: str, *, payload=None):
        self.writes.append({"stage": target, "payload": payload or {}})
        self.current = state_mod.OnboardingState(
            tenant_id=self.current.tenant_id,
            stage=target,
            payload={**self.current.payload, **(payload or {})},
        )
        return self.current

    def reset(self, _tenant: str):
        self.current = state_mod.OnboardingState(tenant_id=self.current.tenant_id)
        return self.current

    def skip(self, _tenant: str, scope: str):
        self.writes.append({"skip": scope})
        return self.current

    def record_event(self, *_args, **_kwargs):
        return None


def _patch_state(monkeypatch, fake: _FakeState) -> None:
    monkeypatch.setattr(state_mod, "load", fake.load)
    monkeypatch.setattr(state_mod, "save", fake.save)
    monkeypatch.setattr(state_mod, "advance", fake.advance)
    monkeypatch.setattr(state_mod, "reset", fake.reset)
    monkeypatch.setattr(state_mod, "skip", fake.skip)
    monkeypatch.setattr(state_mod, "record_event", fake.record_event)
    monkeypatch.setattr(onboarding_store, "verify_token_for", lambda tenant: "vn-verify-test")


def test_bind_twice_writes_one_binding(monkeypatch):
    fake = _FakeState(stage="token_verified")
    _patch_state(monkeypatch, fake)
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/phone_numbers"):
            return httpx.Response(
                200,
                json={"data": [{"id": "555", "display_phone_number": "+62 812", "status": "CONNECTED"}]},
            )
        return httpx.Response(404, json={"error": {"code": 100, "message": "no"}})

    monkeypatch.setattr(service_steps, "graph_client", lambda token: _client(handler, token))
    monkeypatch.setattr(onboarding_store, "token_for", lambda tenant: "EAA" + "x" * 160)
    monkeypatch.setattr(onboarding_store, "credentials", lambda tenant: {"app_id": "123"})
    monkeypatch.setattr(onboarding_store, "query", lambda sql: "")
    monkeypatch.setattr(onboarding_store, "binding_for", lambda tenant: fake.current.payload.get("binding"))
    monkeypatch.setattr(
        service_steps.meta_channel,
        "save_byo_binding",
        lambda *a, **k: calls.append(k) or {"connected": True},
    )
    verified_calls: list[bool] = []
    monkeypatch.setattr(
        service_steps.meta_channel,
        "mark_binding_verified",
        lambda tenant, *, verified: verified_calls.append(verified),
    )

    first = service.bind(fake.current.tenant_id, "111", "555")
    assert first["ok"] is True and first["stage"] == "waba_resolved"
    assert len(calls) == 1
    # Make the stored binding visible, as the database would.
    fake.current = state_mod.OnboardingState(
        tenant_id=fake.current.tenant_id,
        stage="waba_resolved",
        payload={**fake.current.payload, "binding": {"waba_id": "111", "phone_number_id": "555"}},
    )
    second = service.bind(fake.current.tenant_id, "111", "555")
    assert second.get("reused") is True
    assert len(calls) == 1, "a repeated bind must not write a second binding"
    assert verified_calls == [True]


# ---------------------------------------------------------------------------
# Secrets never reach a log line
# ---------------------------------------------------------------------------


def test_saved_secret_and_token_never_appear_in_a_log_line(monkeypatch, caplog):
    fake = _FakeState(stage="idle")
    _patch_state(monkeypatch, fake)
    token = "EAA" + "t" * 160
    secret = "a" * 32
    from cryptography.fernet import Fernet

    monkeypatch.setenv("META_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(verify_mod, "me_profile", lambda client: {"id": "1", "name": "Acme"})
    monkeypatch.setattr(
        verify_mod,
        "debug_token",
        lambda *a, **k: verify_mod.TokenInfo(is_valid=True),
    )
    monkeypatch.setattr(onboarding_store, "write_credentials", lambda *a, **k: None)
    monkeypatch.setattr(onboarding_store, "register_handshake_token", lambda *a, **k: None)

    with caplog.at_level(logging.DEBUG):
        service.save_secrets(fake.current.tenant_id, "123", secret, token)

    assert token not in caplog.text
    assert secret not in caplog.text


def test_the_pin_is_never_logged_and_is_validated(monkeypatch, caplog):
    fake = _FakeState(stage="webhook_registered")
    _patch_state(monkeypatch, fake)
    monkeypatch.setattr(onboarding_store, "binding_for", lambda tenant: {"phone_number_id": "555"})
    monkeypatch.setattr(onboarding_store, "token_for", lambda tenant: "EAA" + "x" * 160)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"success": True})

    monkeypatch.setattr(service_steps, "graph_client", lambda token: _client(handler, token))

    with pytest.raises(service.ServiceError) as caught:
        service.register_number(fake.current.tenant_id, "12345")
    assert caught.value.problem.kind == "invalid_pin"

    with caplog.at_level(logging.DEBUG):
        result = service.register_number(fake.current.tenant_id, "123456")

    assert result["stage"] == "number_ready"
    assert "123456" not in caplog.text
    # The PIN travels in the JSON body, never the URL.
    import json as _json

    assert "/register" in sent[0].url.path
    assert "123456" not in str(sent[0].url)
    assert _json.loads(sent[0].content) == {"messaging_product": "whatsapp", "pin": "123456"}


def test_status_card_reports_the_three_states(monkeypatch):
    from src import meta_channel

    fake = _FakeState(stage="number_ready", payload={"token_expiry": {"state": "ok"}})
    _patch_state(monkeypatch, fake)
    monkeypatch.setattr(onboarding_store, "binding_for", lambda tenant: {"waba_id": "111", "phone_number_id": "555"})
    monkeypatch.setattr(meta_channel, "public_status", lambda tenant: {"connected": True, "verified": True})
    assert service.status(fake.current.tenant_id)["state"] == "connected"

    # Saved credentials that have not passed Verify connection must not show Connected.
    monkeypatch.setattr(meta_channel, "public_status", lambda tenant: {"connected": True, "verified": False})
    assert service.status(fake.current.tenant_id)["state"] == "not_connected"
    assert service.status(fake.current.tenant_id)["connected"] is False

    monkeypatch.setattr(meta_channel, "public_status", lambda tenant: {"connected": True, "verified": True})

    fake.current = state_mod.OnboardingState(
        tenant_id=fake.current.tenant_id,
        stage="number_ready",
        payload={"token_expiry": {"state": "expiring", "hours_remaining": 5}},
    )
    assert service.status(fake.current.tenant_id)["state"] == "token_expiring"

    fake.current = state_mod.OnboardingState(tenant_id=fake.current.tenant_id, stage="idle")
    monkeypatch.setattr(onboarding_store, "binding_for", lambda tenant: None)
    assert service.status(fake.current.tenant_id)["state"] == "not_connected"

    # A binding saved before this wizard (or kept after a reset) is live.
    monkeypatch.setattr(onboarding_store, "binding_for", lambda tenant: {"waba_id": "111", "phone_number_id": "555"})
    assert service.status(fake.current.tenant_id)["state"] == "connected"


# ---------------------------------------------------------------------------
# Subscribe idempotency at the HTTP level
# ---------------------------------------------------------------------------


def test_link_reads_back_the_subscription_and_detects_another_app():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"success": True})
        return httpx.Response(
            200,
            json={"data": [{"whatsapp_business_api_data": {"id": "999", "name": "Other"}}]},
        )

    result = subscribe_mod.link(_client(handler), "111", "123")
    assert result.linked is False
    assert result.problem is not None and result.problem.kind == "wrong_app"


def test_link_succeeds_when_meta_lists_our_app():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"success": True})
        return httpx.Response(
            200,
            json={"data": [{"whatsapp_business_api_data": {"id": "123", "name": "Ours"}}]},
        )

    result = subscribe_mod.link(_client(handler), "111", "123")
    assert result.linked is True
    assert result.public()["apps"][0]["app_id"] == "123"


# ---------------------------------------------------------------------------
# Migration
# ---------------------------------------------------------------------------

MIGRATION = __import__("pathlib").Path(__file__).resolve().parent.parent / "migrations" / "0010_meta_onboarding.sql"


def test_migration_is_additive_and_safe_to_rerun():
    sql = MIGRATION.read_text()
    lowered = sql.lower()
    # Every create is guarded, so applying the file twice converges.
    assert lowered.count("create table if not exists") == 3
    assert "create index if not exists" in lowered
    assert "drop trigger if exists" in lowered
    assert "meta_onboarding_state" in lowered
    assert "meta_onboarding_secrets" in lowered
    assert "app_secret_encrypted" in lowered
    assert "skipped_at" in lowered
    # Stage names are pinned by the CHECK constraint, so a typo fails here.
    for stage in state_mod.STAGES:
        assert f"'{stage}'" in lowered


# ---------------------------------------------------------------------------
# App secret: environment first, wizard value second (D8)
# ---------------------------------------------------------------------------


def test_the_webhook_prefers_the_environment_secret_and_falls_back_to_the_saved_one(monkeypatch):
    from src import unified_server_meta_routes as routes
    from src.meta_onboarding import service as onboarding

    monkeypatch.setenv("META_APP_SECRET", "env-secret")
    assert routes._webhook_secret("tenant") == "env-secret"
    assert routes._app_secret_configured("tenant") is True

    monkeypatch.delenv("META_APP_SECRET", raising=False)
    monkeypatch.setattr(onboarding, "app_secret_for_tenant", lambda tenant: "db-secret")
    assert routes._webhook_secret("tenant") == "db-secret"
    assert routes._app_secret_configured("tenant") is True


def test_an_unknown_number_leaves_the_webhook_on_the_env_path(monkeypatch):
    from src import unified_server_meta_routes as routes

    monkeypatch.setattr(routes.meta_channel, "tenant_for_phone_number_id", lambda phone: None)
    payload = {
        "entry": [
            {"changes": [{"value": {"metadata": {"phone_number_id": "999"}}}]}
        ]
    }
    assert routes._webhook_tenant(payload) is None
    assert routes._webhook_secret(None) == ""

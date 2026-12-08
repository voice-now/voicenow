"""Public web chat routes: origin checks, limits, duplicate/gate handling, SSE."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import webchat
from src import unified_server_webchat_routes as routes
from src.meta_runtime import EventOutcome

TENANT = "11111111-1111-1111-1111-111111111111"
ORIGIN = "https://shop.example"
SESSION = "b" * 20
MESSAGE_ID = "msg-00000002"


@pytest.fixture()
def app(monkeypatch):
    monkeypatch.setenv("WEBCHAT_SITE_KEY", "test-site")
    monkeypatch.setenv("WEBCHAT_ALLOWED_ORIGINS", ORIGIN)
    monkeypatch.setenv("WEBCHAT_RATE_LIMIT_PER_MINUTE", "20")
    monkeypatch.setenv("WEBCHAT_RATE_LIMIT_PER_IP_PER_MINUTE", "100")
    monkeypatch.setenv("WEBCHAT_MAX_MESSAGE_CHARS", "500")
    webchat.BROKER.reset()
    webchat.reset_rate_limits()
    monkeypatch.setattr(webchat, "tenant_for_site", lambda site: TENANT)
    app = FastAPI()
    app.include_router(routes.router)
    yield app


@pytest.fixture()
def client(app):
    return TestClient(app)


def _body(**overrides):
    body = {
        "site_key": "test-site",
        "session_id": SESSION,
        "message_id": MESSAGE_ID,
        "text": "hello",
    }
    body.update(overrides)
    return body


def test_config_requires_an_allowed_origin(client):
    ok = client.get(
        "/api/webchat/config", params={"site_key": "test-site"}, headers={"Origin": ORIGIN}
    )
    assert ok.status_code == 200
    assert ok.json()["site_key"] == "test-site"
    assert "tenant" not in json.dumps(ok.json()).lower()

    denied = client.get(
        "/api/webchat/config",
        params={"site_key": "test-site"},
        headers={"Origin": "https://evil.example"},
    )
    assert denied.status_code == 403

    unknown = client.get(
        "/api/webchat/config", params={"site_key": "no-such-site"}, headers={"Origin": ORIGIN}
    )
    assert unknown.status_code == 404
    assert TENANT not in unknown.text


def _fake_pipeline(monkeypatch, outcome):
    seen: list[dict] = []

    async def process_events(tenant_id, events):
        seen.append({"tenant_id": tenant_id, "events": list(events)})
        return [outcome]

    monkeypatch.setattr(routes.meta_runtime, "process_events", process_events)
    return seen


def test_message_runs_the_shared_pipeline_and_leaks_nothing(client, monkeypatch):
    outcome = EventOutcome("test-site:" + MESSAGE_ID, "message", "ai_replied", "sent", 1, "web-1")
    seen = _fake_pipeline(monkeypatch, outcome)
    response = client.post("/api/webchat/message", json=_body(), headers={"Origin": ORIGIN})
    assert response.status_code == 200
    payload = response.json()
    assert payload == {"ok": True, "duplicate": False, "ai_replied": True, "handoff": False}
    assert TENANT not in response.text
    assert seen[0]["tenant_id"] == TENANT
    event = seen[0]["events"][0]
    assert event.channel == "webchat"
    assert event.event_id == "test-site:" + MESSAGE_ID


def test_message_marks_a_slow_model_handoff_retryable_without_leaking_the_reason(
    client, monkeypatch
):
    outcome = EventOutcome(
        "test-site:" + MESSAGE_ID, "message", "human_inbox", "llm_timeout", retryable=True
    )
    _fake_pipeline(monkeypatch, outcome)
    monkeypatch.setattr(
        webchat, "deliver_blocked", lambda tenant, conversation, event_id, reason: None
    )
    response = client.post("/api/webchat/message", json=_body(), headers={"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "duplicate": False,
        "ai_replied": False,
        "handoff": True,
        "retryable": True,
    }
    # The internal reason code still never reaches the browser.
    assert "llm_timeout" not in response.text
    assert TENANT not in response.text


def test_message_does_not_mark_an_ordinary_handoff_retryable(client, monkeypatch):
    outcome = EventOutcome("test-site:" + MESSAGE_ID, "message", "human_inbox", "consent_unverified")
    _fake_pipeline(monkeypatch, outcome)
    monkeypatch.setattr(
        webchat, "deliver_blocked", lambda tenant, conversation, event_id, reason: None
    )
    response = client.post("/api/webchat/message", json=_body(), headers={"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json()["retryable"] is False


def test_message_rejects_a_bad_origin_and_an_unknown_site(client, monkeypatch):
    _fake_pipeline(monkeypatch, EventOutcome("x", "message", "ai_replied", "sent"))
    bad_origin = client.post(
        "/api/webchat/message", json=_body(), headers={"Origin": "https://evil.example"}
    )
    assert bad_origin.status_code == 403
    unknown = client.post(
        "/api/webchat/message", json=_body(site_key="other"), headers={"Origin": ORIGIN}
    )
    assert unknown.status_code == 404
    assert TENANT not in unknown.text


def test_message_caps_the_body_and_the_text_size(client, monkeypatch):
    _fake_pipeline(monkeypatch, EventOutcome("x", "message", "ai_replied", "sent"))
    huge = client.post(
        "/api/webchat/message",
        json=_body(text="x" * 501),
        headers={"Origin": ORIGIN},
    )
    assert huge.status_code == 413
    empty = client.post(
        "/api/webchat/message", json=_body(text="  "), headers={"Origin": ORIGIN}
    )
    assert empty.status_code == 422
    broken_json = client.post(
        "/api/webchat/message",
        content=b"{not json",
        headers={"Origin": ORIGIN, "Content-Type": "application/json"},
    )
    assert broken_json.status_code == 422


def test_message_rate_limits_per_session(client, monkeypatch):
    monkeypatch.setenv("WEBCHAT_RATE_LIMIT_PER_MINUTE", "1")
    _fake_pipeline(monkeypatch, EventOutcome("x", "message", "ai_replied", "sent"))
    first = client.post("/api/webchat/message", json=_body(), headers={"Origin": ORIGIN})
    second = client.post(
        "/api/webchat/message",
        json=_body(message_id="msg-00000003"),
        headers={"Origin": ORIGIN},
    )
    assert first.status_code == 200
    assert second.status_code == 429


def test_message_reports_a_duplicate_without_a_second_reply(client, monkeypatch):
    outcome = EventOutcome("test-site:" + MESSAGE_ID, "message", "stored", "already_recorded")
    _fake_pipeline(monkeypatch, outcome)
    response = client.post("/api/webchat/message", json=_body(), headers={"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json()["duplicate"] is True
    assert response.json()["ai_replied"] is False


def test_gate_block_delivers_a_neutral_message_and_keeps_the_reason_internal(
    client, monkeypatch
):
    outcome = EventOutcome(
        "test-site:" + MESSAGE_ID, "message", "human_inbox", "ai_paused_usage_limit"
    )
    _fake_pipeline(monkeypatch, outcome)
    calls: list[tuple] = []
    monkeypatch.setattr(
        webchat, "deliver_blocked", lambda tenant, conversation, event_id, reason: calls.append(
            (tenant, conversation, event_id, reason)
        )
    )
    response = client.post("/api/webchat/message", json=_body(), headers={"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json()["handoff"] is True
    assert "ai_paused" not in response.text
    assert calls == [
        (
            TENANT,
            "test-site:" + SESSION,
            "test-site:" + MESSAGE_ID,
            "ai_paused_usage_limit",
        )
    ]


def test_stream_validates_site_session_and_origin(client):
    url = "/api/webchat/stream"
    unknown = client.get(url, params={"site_key": "other", "session_id": SESSION})
    assert unknown.status_code == 404
    invalid = client.get(
        url,
        params={"site_key": "test-site", "session_id": "short"},
        headers={"Origin": ORIGIN},
    )
    assert invalid.status_code == 422
    denied = client.get(
        url,
        params={"site_key": "test-site", "session_id": SESSION},
        headers={"Origin": "https://evil.example"},
    )
    assert denied.status_code == 403


def test_stream_delivers_the_brokered_reply():
    conversation = "test-site:" + SESSION

    async def collect():
        stream = routes._stream(conversation, None)
        first = await anext(stream)
        webchat.deliver(conversation, "The reply", sender="ai")
        second = await anext(stream)
        await stream.aclose()
        return first, second

    first, second = asyncio.run(collect())
    assert first.startswith(": connected")
    assert "data: " in second
    payload = json.loads(second.split("data: ", 1)[1].strip())
    assert payload["text"] == "The reply"
    assert payload["sender"] == "ai"


def test_stream_replays_buffered_events_after_an_id():
    conversation = "test-site:" + SESSION
    first = webchat.deliver(conversation, "one")
    second = webchat.deliver(conversation, "two")

    async def collect():
        stream = routes._stream(conversation, first["id"])
        connected = await anext(stream)
        replayed = await anext(stream)
        await stream.aclose()
        return connected, replayed

    _, replayed = asyncio.run(collect())
    payload = json.loads(replayed.split("data: ", 1)[1].strip())
    assert payload["text"] == "two"
    assert second["id"] > first["id"]


def test_site_settings_are_owner_only(monkeypatch):
    monkeypatch.setattr(routes, "resolve_tenant_strict", lambda request: TENANT)
    monkeypatch.setattr(routes, "_sub_from_request", lambda request: None)
    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    response = client.get("/api/webchat/site", headers={"Origin": ORIGIN})
    assert response.status_code == 401


def test_site_settings_expose_key_origins_and_snippet(monkeypatch):
    monkeypatch.setenv("WEBCHAT_SITE_KEY", "test-site")
    monkeypatch.setenv("WEBCHAT_ALLOWED_ORIGINS", ORIGIN)
    monkeypatch.setattr(routes, "resolve_tenant_strict", lambda request: TENANT)
    monkeypatch.setattr(routes, "_sub_from_request", lambda request: "owner-1")
    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    response = client.get("/api/webchat/site", headers={"Origin": ORIGIN})
    assert response.status_code == 200
    data = response.json()
    assert data["site_key"] == "test-site"
    assert data["allowed_origins"] == [ORIGIN]
    # The widget is served by the dashboard, so the snippet points at the
    # browser origin, not at the internal API base URL.
    assert data["embed_snippet"].startswith(f'<script src="{ORIGIN}/webchat.js"')
    assert 'data-site-key="test-site"' in data["embed_snippet"]


def test_dynamic_cors_preflight_for_an_embed_site(monkeypatch):
    monkeypatch.setenv("WEBCHAT_SITE_KEY", "test-site")
    monkeypatch.setenv("WEBCHAT_ALLOWED_ORIGINS", ORIGIN)
    app = FastAPI()
    app.add_middleware(routes.WebchatCorsMiddleware)
    app.include_router(routes.router)
    client = TestClient(app)
    allowed = client.options(
        "/api/webchat/message",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert allowed.status_code == 204
    assert allowed.headers["access-control-allow-origin"] == ORIGIN
    denied = client.options(
        "/api/webchat/message",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert denied.status_code == 403

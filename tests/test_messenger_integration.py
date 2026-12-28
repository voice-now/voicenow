"""Messenger integration: runtime, webhook route, Human Inbox and setup routes."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import (
    inbox_wa,
    meta_channel,
    meta_runtime,
    meta_social_channel,
    meta_voice,
    unified_server_inbox_routes as inbox_routes,
    unified_server_meta_routes as meta_routes,
)
from src.channels import gate, messenger
from src.channels.base import ChannelSendResult
from src.channels.messenger import parse_webhook
from src.contracts.d24 import UsageState
from src.meta_runtime_parts.contracts import EventOutcome

TENANT = "11111111-1111-1111-1111-111111111111"
PAGE = "123456789012345"
PSID = "987654321098765"
TOKEN = "EAG" + "a" * 150
SECRET = "0123456789abcdef0123456789abcdef"
VERIFY = "vn-verify-0123456789abcdef"
PER_TENANT_VERIFY = "AbCdEfGhIjKlMnOpQrStUvWxYz012345"
CONVERSATION = f"messenger:{PAGE}:{PSID}"


def _sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _payload(*messaging: dict) -> dict:
    return {
        "object": "page",
        "entry": [{"id": PAGE, "time": 1_700_000_000_000, "messaging": list(messaging)}],
    }


def _message(mid: str = "m_1", text: str = "halo") -> dict:
    return {
        "sender": {"id": PSID},
        "recipient": {"id": PAGE},
        "timestamp": 1_700_000_000_000,
        "message": {"mid": mid, "text": text},
    }


def _usage() -> UsageState:
    return UsageState(
        tenant_id=TENANT,
        balance=1500,
        limit_units=1500,
        used_units=0,
        concurrency_active=0,
        concurrency_cap=2,
    )


class _FakeAdapter:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.result = ChannelSendResult.sent("m_out_1")

    async def send_text(self, binding, to, text, *, last_inbound_at=None, idempotency_key=None):
        self.sent.append(
            {"binding": dict(binding), "to": to, "text": text, "key": idempotency_key}
        )
        return self.result


@pytest.fixture()
def runtime(monkeypatch):
    state = {
        "stored": [],
        "seen": set(),
        "records": [],
        "handoffs": [],
        "replies": 0,
        "adapter": _FakeAdapter(),
        "record_inbound_calls": 0,
    }

    def record_inbound(tenant, *, event_id, sender, text, occurred_at=None, media=(), channel="whatsapp"):
        state["record_inbound_calls"] += 1
        state["stored"].append(
            {"event_id": event_id, "sender": sender, "text": text, "channel": channel}
        )
        duplicate = event_id in state["seen"]
        state["seen"].add(event_id)
        return inbox_wa.InboundRecord(
            stored=not duplicate,
            duplicate=duplicate,
            motif="duplicate" if duplicate else "stored",
            mode="ai",
            generation=0,
            opted_out=False,
        )

    def record_ai_reply(tenant, **kwargs):
        state["records"].append(kwargs)
        return {"id": "m1"}

    async def reply_to_message(tenant, event):
        state["replies"] += 1
        return meta_voice.AgentReply(True, text="Halo dari agen")

    monkeypatch.setattr(inbox_wa, "record_inbound", record_inbound)
    monkeypatch.setattr(inbox_wa, "record_ai_reply", record_ai_reply)
    monkeypatch.setattr(inbox_wa, "has_ai_reply", lambda *a, **k: False)
    monkeypatch.setattr(
        inbox_wa,
        "ai_allowed",
        lambda *a, **k: {"allowed": True, "reason": "ok", "window_open": True},
    )
    monkeypatch.setattr(inbox_wa, "last_inbound_at", lambda *a, **k: datetime.now(timezone.utc))
    monkeypatch.setattr(inbox_wa, "handoff", lambda tenant, conversation, reason, **k: state["handoffs"].append(reason))
    monkeypatch.setattr(meta_voice, "reply_to_message", reply_to_message)
    monkeypatch.setattr("src.booking_inbox.booking_reply", lambda *a, **k: None)

    from src.control_plane import usage_limits as ledger

    monkeypatch.setattr(ledger, "record_chat_reply", lambda *a, **k: {"units": 1})
    monkeypatch.setattr(
        gate,
        "preflight",
        lambda tenant, call_id, **kwargs: gate.GateDecision(
            True, "ok", _usage(), channel="messenger", alerts=()
        ),
    )
    monkeypatch.setattr(
        meta_runtime,
        "_binding",
        lambda tenant, channel="whatsapp": {
            "tenant_id": TENANT,
            "channel": "messenger",
            "external_id": PAGE,
            "page_id": PAGE,
        },
    )
    monkeypatch.setattr(meta_runtime, "get_adapter", lambda kind: state["adapter"])
    monkeypatch.setattr(meta_runtime, "_chat_access_denial", lambda tenant, channel="whatsapp": None)
    return state


def test_runtime_stores_messenger_inbound_under_asset_scoped_identity(runtime):
    parsed = parse_webhook(_payload(_message("m_1", "halo")), tenant_id=TENANT)
    outcome = asyncio.run(meta_runtime.process_event(TENANT, parsed.events[0]))
    assert outcome.action == "ai_replied"
    assert outcome.units_charged == 1
    assert runtime["stored"][0]["sender"] == CONVERSATION
    assert runtime["stored"][0]["channel"] == "messenger"
    assert runtime["adapter"].sent[0]["to"] == CONVERSATION
    assert runtime["adapter"].sent[0]["key"] == f"{PAGE}:m_1"
    assert runtime["records"][0]["conversation"] == CONVERSATION
    assert runtime["records"][0]["channel"] == "messenger"


def test_runtime_dedupes_repeated_webhook_mid(runtime):
    event = parse_webhook(_payload(_message("m_dup", "halo")), tenant_id=TENANT).events[0]
    first = asyncio.run(meta_runtime.process_event(TENANT, event))
    second = asyncio.run(meta_runtime.process_event(TENANT, event))
    assert first.action == "ai_replied"
    assert second.action == "stored" and second.reason == "already_recorded"
    assert len(runtime["adapter"].sent) == 1
    assert runtime["replies"] == 1


def test_runtime_never_sends_or_stores_ai_for_staff_echo(runtime):
    echo = _message("m_echo", "page reply")
    echo["sender"], echo["recipient"] = {"id": PAGE}, {"id": PSID}
    echo["message"]["is_echo"] = True
    parsed = parse_webhook(_payload(echo), tenant_id=TENANT)
    assert len(parsed.events) == 1 and parsed.events[0].kind == "unknown"
    outcome = asyncio.run(meta_runtime.process_event(TENANT, parsed.events[0]))
    assert outcome.action == "noted" and outcome.reason == "echo"
    assert runtime["record_inbound_calls"] == 0
    assert runtime["replies"] == 0
    assert runtime["adapter"].sent == []


# ---------------------------------------------------------------------------
# Webhook route: signature fail-closed + page dispatch
# ---------------------------------------------------------------------------


def test_webhook_route_rejects_missing_and_invalid_signature(monkeypatch):
    monkeypatch.setenv("META_APP_SECRET", SECRET)
    app = FastAPI()
    app.include_router(meta_routes.router)
    client = TestClient(app)
    body = json.dumps(_payload(_message())).encode()
    called: list[dict] = []

    async def process(tenant, events):
        called.append({"tenant": tenant, "events": list(events)})
        return [EventOutcome("m_1", "message", "ai_replied", "ok")]

    monkeypatch.setattr(meta_runtime, "process_events", process)
    monkeypatch.setattr(meta_social_channel, "tenant_for_asset", lambda channel, asset: TENANT)

    assert client.post("/api/meta/webhook", content=body).status_code == 403
    assert (
        client.post(
            "/api/meta/webhook",
            content=body,
            headers={"X-Hub-Signature-256": "sha256=" + "0" * 64},
        ).status_code
        == 403
    )
    assert called == []


def test_webhook_route_accepts_signed_page_event_and_dispatches_to_runtime(monkeypatch):
    monkeypatch.setenv("META_APP_SECRET", SECRET)
    app = FastAPI()
    app.include_router(meta_routes.router)
    client = TestClient(app)
    body = json.dumps(_payload(_message("m_route", "hi there"))).encode()
    called: list[dict] = []

    async def process(tenant, events):
        called.append({"tenant": tenant, "events": list(events)})
        return [EventOutcome("m_route", "message", "stored", "ok")]

    monkeypatch.setattr(meta_runtime, "process_events", process)
    monkeypatch.setattr(meta_social_channel, "tenant_for_asset", lambda channel, asset: TENANT)
    response = client.post(
        "/api/meta/webhook",
        content=body,
        headers={"X-Hub-Signature-256": _sign(SECRET, body)},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["received"] is True
    assert payload["results"][0]["tenant_id"] == TENANT
    assert called[0]["tenant"] == TENANT
    event = called[0]["events"][0]
    assert event.channel == "messenger"
    assert event.kind == "message"
    assert event.event_id == f"{PAGE}:m_route"
    assert event.raw["identity"] == {
        "channel": "messenger",
        "asset_id": PAGE,
        "peer_id": PSID,
    }
    assert TOKEN not in response.text


# ---------------------------------------------------------------------------
# Human Inbox: readiness, staff reply, sanitized provider error
# ---------------------------------------------------------------------------


def test_messenger_inbox_readiness_requires_verified_binding(monkeypatch):
    monkeypatch.setattr(meta_channel, "credential_storage_ready", lambda: True)
    monkeypatch.setattr(
        meta_social_channel,
        "binding_for_tenant",
        lambda tenant, channel="messenger": {"external_id": PAGE},
    )
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": {"verified": True, "readiness": "ready"},
    )
    assert inbox_wa.readiness(TENANT, channel="messenger") == (True, "ready")

    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": {"verified": False, "readiness": "verification_required"},
    )
    assert inbox_wa.readiness(TENANT, channel="messenger") == (False, "verification_required")

    monkeypatch.setattr(meta_social_channel, "binding_for_tenant", lambda *a, **k: None)
    assert inbox_wa.readiness(TENANT, channel="messenger") == (False, "channel_unbound")


def test_staff_reply_messenger_uses_messenger_adapter(monkeypatch):
    recent = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda tenant, conversation, channel="whatsapp": {
            "conversation_id": conversation,
            "channel": channel,
            "mode": "human",
            "generation": 1,
            "opted_out": False,
            "last_inbound_at": recent,
        },
    )
    monkeypatch.setattr(inbox_wa, "_existing_outbound", lambda *a, **k: None)
    recorded: list[dict] = []
    monkeypatch.setattr(
        inbox_wa,
        "record_outbound",
        lambda tenant, **kwargs: recorded.append(kwargs) or {"id": "msg-1"},
    )
    monkeypatch.setattr(
        meta_social_channel,
        "binding_for_tenant",
        lambda tenant, channel="messenger": {"tenant_id": tenant, "external_id": PAGE},
    )
    sent: list[dict] = []

    async def fake_send(binding, to, text, *, last_inbound_at=None, idempotency_key=None):
        sent.append(
            {"binding": dict(binding), "to": to, "text": text, "key": idempotency_key, "inbound": last_inbound_at}
        )
        return ChannelSendResult.sent("m_out_2")

    monkeypatch.setattr(messenger, "send_text", fake_send)
    result = asyncio.run(
        inbox_wa.send_staff_reply(
            TENANT,
            CONVERSATION,
            "Hi, this is the team.",
            actor_id="owner-1",
            idempotency_key="staff-1",
            channel="messenger",
        )
    )
    assert result["ok"] is True and result["status"] == "sent"
    assert sent[0]["to"] == CONVERSATION
    assert sent[0]["binding"]["external_id"] == PAGE
    assert sent[0]["inbound"] is not None
    assert recorded[0]["channel"] == "messenger"
    assert recorded[0]["sender"] == "staff"
    assert recorded[0]["provider_message_id"] == "m_out_2"


def test_staff_reply_messenger_outside_window_is_typed_refusal(monkeypatch):
    recent = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda tenant, conversation, channel="whatsapp": {
            "conversation_id": conversation,
            "channel": channel,
            "mode": "human",
            "generation": 1,
            "opted_out": False,
            "last_inbound_at": recent,
        },
    )
    monkeypatch.setattr(inbox_wa, "_existing_outbound", lambda *a, **k: None)
    recorded: list[dict] = []
    monkeypatch.setattr(
        inbox_wa,
        "record_outbound",
        lambda tenant, **kwargs: recorded.append(kwargs) or {"id": "msg-2"},
    )
    monkeypatch.setattr(
        meta_social_channel,
        "binding_for_tenant",
        lambda tenant, channel="messenger": {"tenant_id": tenant, "external_id": PAGE},
    )

    async def window_closed(binding, to, text, *, last_inbound_at=None, idempotency_key=None):
        return ChannelSendResult.template_required(
            "Messenger 24-hour messaging window is closed", error_code="window_closed"
        )

    monkeypatch.setattr(messenger, "send_text", window_closed)
    result = asyncio.run(
        inbox_wa.send_staff_reply(
            TENANT,
            CONVERSATION,
            "too late",
            actor_id="owner-1",
            idempotency_key="staff-window",
            channel="messenger",
        )
    )
    assert result["ok"] is False
    assert result["status"] == "template_required"
    assert result["reason"] == "Messenger 24-hour messaging window is closed"
    assert recorded[0]["channel"] == "messenger"
    assert recorded[0]["status"] == "template_required"


def test_staff_reply_graph_error_redacts_per_tenant_verify_token(monkeypatch):
    from src.channels import meta_social

    monkeypatch.delenv("META_WEBHOOK_VERIFY_TOKEN", raising=False)
    monkeypatch.setenv("META_APP_SECRET", SECRET)
    recent = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda tenant, conversation, channel="whatsapp": {
            "conversation_id": conversation,
            "channel": channel,
            "mode": "human",
            "generation": 1,
            "opted_out": False,
            "last_inbound_at": recent,
        },
    )
    monkeypatch.setattr(inbox_wa, "_existing_outbound", lambda *a, **k: None)
    recorded: list[dict] = []
    monkeypatch.setattr(
        inbox_wa,
        "record_outbound",
        lambda tenant, **kwargs: recorded.append(kwargs) or {"id": "msg-3"},
    )
    monkeypatch.setattr(
        meta_social_channel,
        "binding_for_tenant",
        lambda tenant, channel="messenger": {
            "tenant_id": tenant,
            "external_id": PAGE,
            "verify_token": PER_TENANT_VERIFY,
        },
    )
    monkeypatch.setattr(
        meta_social_channel,
        "channel_credentials",
        lambda tenant, channel="messenger": (PAGE, TOKEN),
    )
    monkeypatch.setattr(
        meta_social,
        "_post_json",
        lambda *a, **k: (
            400,
            {
                "error": {
                    "code": 100,
                    "message": (
                        f"Invalid parameter {TOKEN} app_secret={SECRET} "
                        f"bare verify token {PER_TENANT_VERIFY}"
                    ),
                }
            },
        ),
    )
    result = asyncio.run(
        inbox_wa.send_staff_reply(
            TENANT,
            CONVERSATION,
            "hello",
            actor_id="owner-1",
            idempotency_key="staff-redact",
            channel="messenger",
        )
    )
    assert result["ok"] is False and result["status"] == "failed"
    reason = result["reason"]
    assert len(reason) <= 240
    for secret in (TOKEN, SECRET, PER_TENANT_VERIFY):
        assert secret not in reason
    assert recorded[0]["provider_error"] == "100"


def test_inbox_routes_render_messenger_thread_and_bound_provider_error(monkeypatch):
    monkeypatch.setattr(inbox_routes, "_tenant_scope", lambda request: TENANT)
    monkeypatch.setattr(inbox_routes, "_inbox_ready", lambda tenant, channel=None: None)
    monkeypatch.setattr(inbox_wa, "staff_directory", lambda tenant: {})
    monkeypatch.setattr(
        inbox_wa,
        "list_threads",
        lambda tenant, limit=100, **kwargs: {
            "items": [
                {
                    "conversation_id": CONVERSATION,
                    "channel": "messenger",
                    "mode": "human",
                    "state": "needs_human",
                    "generation": 2,
                    "ai_disabled": False,
                    "opted_out": False,
                    "handoff_reason": "customer_asked",
                    "last_message": "halo",
                    "last_message_at": "2026-12-25T10:00:00+00:00",
                    "last_sender": "customer",
                }
            ],
            "complete": True,
        },
    )
    listing = inbox_routes.conversations(None, channel="messenger")
    item = listing["items"][0]
    assert item["channel"] == "messenger"
    assert item["title"] == "Messenger user 098765"
    assert item["state"] == "needs_human"
    assert any(row["channel"] == "messenger" for row in listing["channels"])

    long_error = f"131031: failed {TOKEN} " + "x" * 400
    monkeypatch.setattr(
        inbox_wa,
        "list_messages",
        lambda tenant, conversation, limit=200, channel="whatsapp": {
            "items": [
                {
                    "id": "in-1",
                    "direction": "inbound",
                    "sender": "customer",
                    "body": "halo",
                    "status": "received",
                    "provider_message_id": "m_1",
                    "created_at": "2026-12-25T10:00:00+00:00",
                },
                {
                    "id": "out-1",
                    "direction": "outbound",
                    "sender": "staff",
                    "body": "balasan",
                    "status": "failed",
                    "provider_message_id": "m_out",
                    "provider_error": long_error,
                    "created_at": "2026-12-25T10:01:00+00:00",
                },
            ]
        },
    )
    detail = inbox_routes.messages(None, conversation_id=CONVERSATION, channel="messenger")
    outbound = next(row for row in detail["items"] if row["direction"] == "outgoing")
    assert outbound["provider_error"] is not None
    assert len(outbound["provider_error"]) <= 240
    assert TOKEN not in outbound["provider_error"]
    assert outbound["content"] == "balasan"


# ---------------------------------------------------------------------------
# Manual Messenger setup routes (owner-only, no token echo, honest readiness)
# ---------------------------------------------------------------------------


def _meta_client(monkeypatch):
    monkeypatch.setattr(
        meta_routes,
        "_owner",
        lambda request: SimpleNamespace(tenant_id=TENANT, user_id="owner-1", role="owner"),
    )
    app = FastAPI()
    app.include_router(meta_routes.router)
    return TestClient(app)


@pytest.fixture()
def webhook_env(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://voice.example.test")
    monkeypatch.setenv("META_APP_SECRET", SECRET)
    monkeypatch.setenv("META_WEBHOOK_VERIFY_TOKEN", VERIFY)
    monkeypatch.setenv("META_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())


def _pending_status() -> dict:
    return {
        "connected": True,
        "channel": "messenger",
        "page_id": PAGE,
        "asset_id": PAGE,
        "display_name": None,
        "verify_token": VERIFY,
        "app_id": None,
        "status": "pending",
        "verified": False,
        "verified_at": None,
        "credentials_ready": True,
        "readiness": "verification_required",
    }


def _ok_report() -> dict:
    return {
        "ok": True,
        "checked_at": "2026-12-25T10:00:00Z",
        "graph_version": "v21.0",
        "channel": "messenger",
        "asset_id": PAGE,
        "asset": {
            "state": "ok",
            "ok": True,
            "detail": "Meta confirmed Page.",
            "next_step": None,
            "name": "VoiceNow Test Page",
        },
        "permissions": {
            "state": "ok",
            "ok": True,
            "detail": "All permissions granted.",
            "next_step": None,
            "required": ["pages_show_list", "pages_manage_metadata", "pages_messaging"],
            "granted": ["pages_show_list", "pages_manage_metadata", "pages_messaging"],
            "missing": [],
        },
        "subscription": {
            "state": "ok",
            "ok": True,
            "detail": "Page subscribed.",
            "next_step": None,
            "apps": [{"id": "999", "name": "VoiceNow", "subscribed_fields": ["messages", "messaging_postbacks"]}],
            "subscribed_fields": ["messages", "messaging_postbacks"],
            "required_fields": ["messages", "messaging_postbacks"],
            "fields_reported": True,
        },
    }


def test_messenger_status_route_reports_pending_without_token(monkeypatch, webhook_env):
    client = _meta_client(monkeypatch)
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": _pending_status(),
    )
    response = client.get("/api/integrations/meta/messenger")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["connected"] is True
    assert body["verified"] is False
    assert body["readiness"] == "verification_required"
    assert body["webhook"]["callback_url"] == "https://voice.example.test/api/meta/webhook"
    assert body["webhook"]["verify_token"] == VERIFY
    assert body["webhook"]["ready"] is True
    assert TOKEN not in response.text


def test_messenger_save_route_encrypts_in_store_and_never_echoes_token(monkeypatch, webhook_env):
    client = _meta_client(monkeypatch)
    captured: list[dict] = []

    def fake_save(tenant, **kwargs):
        captured.append({"tenant": tenant, **kwargs})
        return _pending_status()

    monkeypatch.setattr(meta_social_channel, "save_binding", fake_save)
    response = client.post(
        "/api/integrations/meta/messenger/save",
        json={"page_id": PAGE, "access_token": TOKEN},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["saved"] is True
    assert body["connected"] is True
    assert body["verified"] is False
    assert body["webhook"]["ready"] is True
    assert TOKEN not in response.text
    assert captured[0]["tenant"] == TENANT
    assert captured[0]["asset_id"] == PAGE
    assert captured[0]["access_token"] == TOKEN
    assert captured[0]["channel"] == "messenger"


def test_messenger_save_route_rejects_bad_shape(monkeypatch, webhook_env):
    client = _meta_client(monkeypatch)
    assert client.post("/api/integrations/meta/messenger/save", json={}).status_code == 422
    assert (
        client.post(
            "/api/integrations/meta/messenger/save",
            json={"page_id": "abc", "access_token": TOKEN},
        ).status_code
        == 422
    )


def test_messenger_verify_route_activates_only_when_ready(monkeypatch, webhook_env):
    client = _meta_client(monkeypatch)
    marks: list[dict] = []
    verify_calls: list[dict] = []
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": _pending_status(),
    )
    monkeypatch.setattr(
        meta_social_channel,
        "channel_credentials",
        lambda tenant, channel="messenger": (PAGE, TOKEN),
    )
    monkeypatch.setattr(
        meta_social_channel,
        "mark_binding_verified",
        lambda tenant, **kwargs: marks.append({"tenant": tenant, **kwargs}),
    )
    def fake_verify(*args, **kwargs):
        verify_calls.append({"args": args, **kwargs})
        return _ok_report()

    monkeypatch.setattr("src.meta_social_setup.verify_social_setup", fake_verify)
    response = client.post("/api/integrations/meta/messenger/verify")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["ready"] is True
    assert body["webhook"]["ready"] is True
    assert body["webhook"]["callback_url"] == "https://voice.example.test/api/meta/webhook"
    assert TOKEN not in response.text
    assert verify_calls[0]["verify_token"] == VERIFY
    assert marks == [
        {
            "tenant": TENANT,
            "verified": True,
            "channel": "messenger",
            "display_name": "VoiceNow Test Page",
        }
    ]


def test_messenger_verify_route_never_fakes_connected_on_failed_report(monkeypatch, webhook_env):
    client = _meta_client(monkeypatch)
    marks: list[dict] = []
    failed = _ok_report()
    failed["ok"] = False
    failed["asset"] = {
        "state": "failed",
        "ok": False,
        "detail": "Meta Graph API rejected the credentials.",
        "next_step": "Check the token.",
    }
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": _pending_status(),
    )
    monkeypatch.setattr(
        meta_social_channel,
        "channel_credentials",
        lambda tenant, channel="messenger": (PAGE, TOKEN),
    )
    monkeypatch.setattr(
        meta_social_channel,
        "mark_binding_verified",
        lambda tenant, **kwargs: marks.append({"tenant": tenant, **kwargs}),
    )
    monkeypatch.setattr(
        "src.meta_social_setup.verify_social_setup",
        lambda *a, **kwargs: failed,
    )
    response = client.post("/api/integrations/meta/messenger/verify")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False and body["ready"] is False
    assert marks[-1]["verified"] is False


def test_messenger_verify_route_activates_via_debug_token_fallback(
    monkeypatch, webhook_env
):
    client = _meta_client(monkeypatch)
    marks: list[dict] = []
    seen: list[httpx.Request] = []
    app_id = "30013707161549132"
    monkeypatch.setenv("META_APP_ID", app_id)
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": _pending_status(),
    )
    monkeypatch.setattr(
        meta_social_channel,
        "channel_credentials",
        lambda tenant, channel="messenger": (PAGE, TOKEN),
    )
    monkeypatch.setattr(
        meta_social_channel,
        "mark_binding_verified",
        lambda tenant, **kwargs: marks.append({"tenant": tenant, **kwargs}),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if request.method == "GET" and path.endswith("/debug_token"):
            assert request.url.params.get("input_token") == TOKEN
            assert request.headers.get("Authorization") == f"Bearer {app_id}|{SECRET}"
            return httpx.Response(
                200,
                json={
                    "data": {
                        "is_valid": True,
                        "type": "PAGE",
                        "app_id": app_id,
                        "scopes": [
                            "pages_show_list",
                            "pages_manage_metadata",
                            "pages_messaging",
                        ],
                        "granular_scopes": [
                            {"scope": "pages_show_list", "target_ids": [PAGE]},
                            {"scope": "pages_manage_metadata", "target_ids": [PAGE]},
                            {"scope": "pages_messaging", "target_ids": [PAGE]},
                        ],
                    }
                },
            )
        if request.method == "GET" and (
            path.endswith(f"/{PAGE}") or path.endswith("/me")
        ):
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": 100,
                        "message": (
                            "(#100) This endpoint requires the 'pages_read_engagement' permission."
                        ),
                    }
                },
            )
        if path.endswith(f"/{PAGE}/subscribed_apps"):
            if request.method == "POST":
                return httpx.Response(200, json={"success": True})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": app_id,
                            "name": "VoiceNow OSS Test",
                            "subscribed_fields": ["messages", "messaging_postbacks"],
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"error": {"code": 100, "message": "unexpected"}})

    monkeypatch.setattr(meta_routes, "_graph_transport", lambda: httpx.MockTransport(handler))
    response = client.post("/api/integrations/meta/messenger/verify")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["ready"] is True
    assert body["verification_mode"] == "fallback_granular_and_subscription"
    assert body["pages_read_engagement_absent"] is True
    assert body["asset"]["ok"] is True
    assert body["asset"]["name"] is None
    assert TOKEN not in response.text
    assert SECRET not in response.text
    assert marks[-1]["verified"] is True
    assert marks[-1]["channel"] == "messenger"
    assert marks[-1]["display_name"] is None
    assert any(req.url.path.endswith("/debug_token") for req in seen)


def test_messenger_verify_route_404_without_binding(monkeypatch, webhook_env):
    client = _meta_client(monkeypatch)
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": {"connected": False},
    )
    assert client.post("/api/integrations/meta/messenger/verify").status_code == 404

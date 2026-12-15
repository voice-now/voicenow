"""The tenant MCP endpoint: bearer auth, scopes, tools, audit, rate limits.

The tools talk to Postgres through ``meta_channel.query``; these tests patch the
module boundaries they already use (the same pattern as the Meta setup wizard
tests), so no database, network or MCP client is required.
"""

from __future__ import annotations

import json
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from src import agent_tokens, inbox_wa, mcp_tools, meta_channel, meta_webhook_tokens, whatsapp_token_links
from src.unified_server_mcp_routes import MCP_ROUTE, mcp_lifespan
from src.unified_server_mcp_routes import router as dashboard_router

TENANT = "11111111-1111-1111-1111-111111111111"
TOKEN_READ = "vna_read-token-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
TOKEN_RW = "vna_rw-token-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
TOKEN_PUBLISH = "vna_publish-token-cccccccccccccccccccccccccccc"
TOKEN_LIMITED = "vna_limited-token-dddddddddddddddddddddddddddd"
TOKEN_NONE = "vna_no-scope-token-eeeeeeeeeeeeeeeeeeeeeeeeee"
ACCESS_TOKEN = "EAAG-system-user-token-never-in-transcript"

IDENTITIES = {
    TOKEN_READ: agent_tokens.AgentIdentity(
        tenant_id=TENANT, token_id="22222222-2222-2222-2222-222222222201", name="reader", scopes=("read",)
    ),
    TOKEN_RW: agent_tokens.AgentIdentity(
        tenant_id=TENANT,
        token_id="22222222-2222-2222-2222-222222222202",
        name="writer",
        scopes=("read", "channels:write"),
    ),
    TOKEN_PUBLISH: agent_tokens.AgentIdentity(
        tenant_id=TENANT,
        token_id="22222222-2222-2222-2222-222222222203",
        name="publisher",
        scopes=("read", "flows:publish"),
    ),
    TOKEN_LIMITED: agent_tokens.AgentIdentity(
        tenant_id=TENANT, token_id="22222222-2222-2222-2222-222222222204", name="lim", scopes=("read",)
    ),
    TOKEN_NONE: agent_tokens.AgentIdentity(
        tenant_id=TENANT, token_id="22222222-2222-2222-2222-222222222205", name="none", scopes=()
    ),
}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    agent_tokens.reset_rate_limits()
    monkeypatch.delenv("MCP_RATE_LIMIT_PER_MINUTE", raising=False)
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("APP_BASE_URL", raising=False)
    monkeypatch.delenv("NEXT_PUBLIC_APP_URL", raising=False)
    yield
    agent_tokens.reset_rate_limits()


@pytest.fixture()
def audits(monkeypatch):
    rows: list[tuple[str, str | None, str, str]] = []
    monkeypatch.setattr(
        agent_tokens, "record_call", lambda tenant, token, tool, outcome: rows.append((tenant, token, tool, outcome))
    )
    return rows


@pytest.fixture()
def server(monkeypatch, audits):
    def fake_verify(raw: str):
        return IDENTITIES.get(raw)

    monkeypatch.setattr(agent_tokens, "verify", fake_verify)
    app = FastAPI(lifespan=mcp_lifespan)
    app.router.routes.append(MCP_ROUTE)
    with TestClient(app) as client:
        yield client


# ---------------------------------------------------------------------------
# JSON-RPC helpers
# ---------------------------------------------------------------------------


def _post(client: TestClient, token: str, body: dict, accept: str = "application/json, text/event-stream"):
    headers = {"Accept": accept, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return client.post("/api/mcp", json=body, headers=headers)


def _initialize(client: TestClient, token: str) -> dict:
    response = _post(
        client,
        token,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _list_tools(client: TestClient, token: str) -> dict:
    response = _post(client, token, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert response.status_code == 200, response.text
    return response.json()


def _call(client: TestClient, token: str, name: str, arguments: dict | None = None):
    return _post(
        client,
        token,
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        },
    )


def _result(response) -> dict:
    body = response.json()
    assert "result" in body, body
    return body["result"]


def _text(response) -> str:
    result = _result(response)
    return "\n".join(item.get("text", "") for item in result.get("content") or [])


# ---------------------------------------------------------------------------
# Auth and transport
# ---------------------------------------------------------------------------


def test_request_without_a_token_is_401_and_returns_no_data(server):
    response = _post(server, "", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    body = response.json()
    assert body == {"detail": "missing bearer token"}
    assert TENANT not in response.text


def test_invalid_token_is_401(server):
    response = _post(server, "vna_unknown-token-eeeeeeeeeeeeeeeeeeeeeeeeeeee", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert response.status_code == 401
    assert "invalid" in response.text
    assert TENANT not in response.text


def test_non_bearer_authorization_is_401(server):
    response = server.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Authorization": "Basic abc"},
    )
    assert response.status_code == 401


def test_initialize_negotiates_a_protocol_version(server):
    body = _initialize(server, TOKEN_READ)
    assert body["result"]["protocolVersion"]
    assert "tools" in (body["result"].get("capabilities") or {})


def test_tools_list_shape_is_static(server):
    _initialize(server, TOKEN_READ)
    tools = _list_tools(server, TOKEN_READ)["result"]["tools"]
    names = [tool["name"] for tool in tools]
    assert set(names) == set(mcp_tools.TOOL_SCOPES)
    assert len(names) == len(mcp_tools.TOOL_SCOPES)
    for tool in tools:
        assert tool["description"]
        schema = tool["inputSchema"]
        assert schema["type"] == "object"
        assert "properties" in schema
        assert tool["name"].startswith("voicenow_")
        # A tools/list payload never carries tenant identity or credentials.
        assert TENANT not in tool["description"]
        assert "EAAG" not in json.dumps(tool)
        assert "vna_" not in json.dumps(tool)
    bind = next(tool for tool in tools if tool["name"] == "voicenow_bind_whatsapp")
    assert set(bind["inputSchema"]["required"]) == {"app_id", "waba_id", "phone_number_id"}
    publish = next(tool for tool in tools if tool["name"] == "voicenow_publish_flow")
    assert publish["inputSchema"].get("properties", {}) == {}
    classify = next(tool for tool in tools if tool["name"] == "voicenow_classify_lead_intent")
    assert "conversation_id" in classify["inputSchema"]["required"]


# ---------------------------------------------------------------------------
# Scope enforcement, one per tool
# ---------------------------------------------------------------------------


def test_every_tool_refuses_a_token_without_its_scope(server, audits, monkeypatch):
    _initialize(server, TOKEN_LIMITED)

    def forbidden(*args, **kwargs):
        raise AssertionError("tool body ran without its scope")

    # Any data access would be a scope leak; none of these may be reached.
    monkeypatch.setattr(meta_webhook_tokens, "provision", forbidden)
    monkeypatch.setattr(meta_channel, "public_status", forbidden)
    monkeypatch.setattr(inbox_wa, "list_threads", forbidden)
    monkeypatch.setattr(meta_channel, "save_byo_binding", forbidden)
    monkeypatch.setattr(whatsapp_token_links, "create", forbidden)
    monkeypatch.setattr(mcp_tools, "_tenant_row", forbidden)

    arguments = {
        "voicenow_bind_whatsapp": {"app_id": "1", "waba_id": "2", "phone_number_id": "3"},
        "voicenow_classify_lead_intent": {"conversation_id": "628111"},
    }
    for tool_name, scope in mcp_tools.TOOL_SCOPES.items():
        caller = TOKEN_READ if scope != "read" else TOKEN_NONE
        response = _call(server, caller, tool_name, arguments.get(tool_name))
        assert response.status_code == 200
        result = _result(response)
        assert result["isError"] is True, tool_name
        assert scope in _text(response)
        assert TENANT not in _text(response)

    denied = [row for row in audits if row[3] == "denied"]
    assert {row[2] for row in denied} == set(mcp_tools.TOOL_SCOPES)


def test_scope_holder_can_call_its_own_tool(server, audits, monkeypatch):
    _initialize(server, TOKEN_READ)
    monkeypatch.setattr(meta_webhook_tokens, "provision", lambda tenant: {"token": "verify-xyz"})
    response = _call(server, TOKEN_READ, "voicenow_webhook_settings")
    result = _result(response)
    assert result["isError"] is False
    payload = json.loads(_text(response))
    assert payload["callback_url"].endswith("/api/meta/webhook")
    assert payload["verify_token"] == "verify-xyz"
    assert audits[-1][3] == "ok"


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


def test_bind_whatsapp_without_stored_token_refuses_with_one_time_link(server, audits, monkeypatch):
    _initialize(server, TOKEN_RW)
    monkeypatch.setattr(whatsapp_token_links, "pending_token", lambda tenant: None)

    def missing(tenant):
        raise HTTPException(404, "official channel unavailable")

    monkeypatch.setattr(meta_channel, "channel_credentials", missing)
    created: list[dict] = []

    def fake_create(tenant, **kwargs):
        created.append({"tenant": tenant, **kwargs})
        return "vnl_secret-link-value-1", {"id": "33333333-3333-3333-3333-333333333333", "expires_at": "2026-12-09T10:15:00+00:00"}

    monkeypatch.setattr(whatsapp_token_links, "create", fake_create)

    response = _call(
        server,
        TOKEN_RW,
        "voicenow_bind_whatsapp",
        {"app_id": "111", "waba_id": "222", "phone_number_id": "333"},
    )
    result = _result(response)
    assert result["isError"] is True
    text = _text(response)
    assert "No WhatsApp access token is stored" in text
    assert "/connect/whatsapp-token#vnl_secret-link-value-1" in text
    assert "never be sent through this chat" in text
    assert created[0]["app_id"] == "111"
    assert created[0]["waba_id"] == "222"
    assert created[0]["phone_number_id"] == "333"
    # The refusal is audited as a denial for the actor token.
    assert audits[-1][2] == "voicenow_bind_whatsapp"
    assert audits[-1][3] == "denied"


def test_bind_whatsapp_rejects_non_numeric_ids_before_creating_a_link(server, monkeypatch):
    _initialize(server, TOKEN_RW)
    monkeypatch.setattr(
        whatsapp_token_links, "create", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no link"))
    )
    response = _call(
        server,
        TOKEN_RW,
        "voicenow_bind_whatsapp",
        {"app_id": "abc", "waba_id": "222", "phone_number_id": "333"},
    )
    assert _result(response)["isError"] is True
    assert "numeric Meta id" in _text(response)


def test_bind_whatsapp_uses_the_stored_token_without_ever_returning_it(server, monkeypatch):
    _initialize(server, TOKEN_RW)
    monkeypatch.setattr(whatsapp_token_links, "pending_token", lambda tenant: None)
    monkeypatch.setattr(
        meta_channel, "channel_credentials", lambda tenant: ("waba", "phone", ACCESS_TOKEN)
    )
    saved: dict[str, str] = {}

    def fake_save(tenant, **kwargs):
        saved.update(kwargs)
        return {
            "connected": True,
            "phone_number_id": kwargs["phone_number_id"],
            "waba_id": kwargs["waba_id"],
            "mode": "standard",
            "credentials_ready": True,
        }

    monkeypatch.setattr(meta_channel, "save_byo_binding", fake_save)
    monkeypatch.setattr(meta_channel, "byo_metadata", lambda tenant: {"verify_token": "keep-me"})
    monkeypatch.setattr(whatsapp_token_links, "consume_pending", lambda tenant: None)

    response = _call(
        server,
        TOKEN_RW,
        "voicenow_bind_whatsapp",
        {"app_id": "111", "waba_id": "222", "phone_number_id": "333"},
    )
    result = _result(response)
    assert result["isError"] is False
    assert saved["access_token"] == ACCESS_TOKEN
    assert saved["phone_number_id"] == "333"
    assert saved["verify_token"] == "keep-me"
    assert ACCESS_TOKEN not in response.text
    payload = json.loads(_text(response))
    assert payload["bound"] is True


def test_bind_whatsapp_reports_a_binding_conflict(server, monkeypatch):
    _initialize(server, TOKEN_RW)
    monkeypatch.setattr(whatsapp_token_links, "pending_token", lambda tenant: None)
    monkeypatch.setattr(meta_channel, "channel_credentials", lambda tenant: ("w", "p", ACCESS_TOKEN))

    def conflict(tenant, **kwargs):
        raise HTTPException(409, "phone already bound to another business")

    monkeypatch.setattr(meta_channel, "save_byo_binding", conflict)
    response = _call(
        server,
        TOKEN_RW,
        "voicenow_bind_whatsapp",
        {"app_id": "111", "waba_id": "222", "phone_number_id": "333"},
    )
    assert _result(response)["isError"] is True
    assert "phone already bound" in _text(response)


def test_token_link_tool_returns_a_fragment_url_and_instructions(server, monkeypatch):
    _initialize(server, TOKEN_RW)
    monkeypatch.setattr(
        whatsapp_token_links,
        "create",
        lambda tenant, **kwargs: ("vnl_secret-link-value-2", {"expires_at": "2026-12-09T10:15:00+00:00"}),
    )
    response = _call(server, TOKEN_RW, "voicenow_token_link")
    payload = json.loads(_text(response))
    assert payload["url"].endswith("/connect/whatsapp-token#vnl_secret-link-value-2")
    assert payload["single_use"] is True
    assert "Never paste it into this chat" in payload["instructions"]


def test_channel_status_reports_bindings_and_timestamps(server, monkeypatch):
    _initialize(server, TOKEN_READ)
    monkeypatch.setattr(
        meta_channel,
        "public_status",
        lambda tenant: {
            "connected": True,
            "phone_number_id": "333",
            "waba_id": "222",
            "app_id": "111",
            "mode": "standard",
            "credentials_ready": True,
            "byo_enabled": True,
            "verified": True,
            "readiness": "ready",
        },
    )
    monkeypatch.setattr(
        inbox_wa,
        "channel_statuses",
        lambda tenant: [{"channel": "whatsapp", "ready": True, "reason": "bound"}],
    )
    monkeypatch.setattr(
        mcp_tools,
        "_channel_timestamps",
        lambda tenant: {
            "last_inbound_at": "2026-12-09T09:00:00+00:00",
            "last_outbound_at": "2026-12-09T09:01:00+00:00",
            "last_message_at": "2026-12-09T09:01:00+00:00",
        },
    )
    response = _call(server, TOKEN_READ, "voicenow_channel_status")
    payload = json.loads(_text(response))
    assert payload["channels"][0]["bound"] is True
    assert payload["channels"][0]["waba_id"] == "222"
    assert payload["provider_ready"] is True
    assert payload["last_inbound_at"] == "2026-12-09T09:00:00+00:00"
    assert payload["last_outbound_at"] == "2026-12-09T09:01:00+00:00"
    assert ACCESS_TOKEN not in response.text


def test_channel_status_is_not_ready_before_meta_verification(server, monkeypatch):
    _initialize(server, TOKEN_READ)
    monkeypatch.setattr(
        meta_channel,
        "public_status",
        lambda tenant: {
            "connected": True,
            "phone_number_id": "333",
            "waba_id": "222",
            "app_id": "111",
            "mode": "standard",
            "credentials_ready": True,
            "byo_enabled": True,
            "verified": False,
            "readiness": "verification_required",
        },
    )
    monkeypatch.setattr(
        inbox_wa,
        "channel_statuses",
        lambda tenant: [{"channel": "whatsapp", "ready": False, "reason": "verification_required"}],
    )
    monkeypatch.setattr(mcp_tools, "_channel_timestamps", lambda tenant: {})
    response = _call(server, TOKEN_READ, "voicenow_channel_status")
    payload = json.loads(_text(response))
    assert payload["channels"][0]["bound"] is True
    assert payload["channels"][0]["verified"] is False
    assert payload["channels"][0]["provider_ready"] is False
    assert payload["channels"][0]["readiness"] == "verification_required"
    assert payload["provider_ready"] is False


def test_list_conversations_is_bounded_and_preview_only(server, monkeypatch):
    _initialize(server, TOKEN_READ)
    body = "x" * 500
    monkeypatch.setattr(
        inbox_wa,
        "list_threads",
        lambda tenant, limit=100, channel=None: {
            "items": [
                {
                    "conversation_id": "628111222333",
                    "channel": "whatsapp",
                    "state": "human",
                    "mode": "human",
                    "assignee_id": "44444444-4444-4444-4444-444444444401",
                    "last_message": body,
                    "last_message_at": "2026-12-09T09:00:00+00:00",
                    "last_inbound_at": "2026-12-09T08:59:00+00:00",
                }
            ],
            "complete": True,
        },
    )
    monkeypatch.setattr(
        inbox_wa,
        "staff_directory",
        lambda tenant: {"44444444-4444-4444-4444-444444444401": {"name": "Dewi"}},
    )
    response = _call(server, TOKEN_READ, "voicenow_list_conversations", {"limit": 999})
    payload = json.loads(_text(response))
    item = payload["items"][0]
    assert payload["limit"] == 50
    assert item["state"] == "human"
    assert item["assignee"] == "Dewi"
    assert item["preview"].endswith("\u2026")
    assert len(item["preview"]) <= 80
    assert body not in response.text


def test_publish_flow_returns_only_the_prompt_length(server, monkeypatch):
    _initialize(server, TOKEN_PUBLISH)
    monkeypatch.setattr(
        mcp_tools,
        "_tenant_row",
        lambda tenant: {
            "name": "Warung",
            "vertical": "retail",
            "status": "active",
            "agent_config_draft": {"greeting": "Hi", "language": "en"},
            "workflow_config": {},
        },
    )
    monkeypatch.setattr(
        mcp_tools, "build_tenant_system_prompt", lambda *a, **k: "system prompt text" * 10
    )
    monkeypatch.setattr(mcp_tools, "_promote_draft", lambda tenant: "2026-12-09T10:00:00+00:00")
    response = _call(server, TOKEN_PUBLISH, "voicenow_publish_flow")
    payload = json.loads(_text(response))
    assert payload == {
        "published": True,
        "published_at": "2026-12-09T10:00:00+00:00",
        "prompt_characters": len("system prompt text" * 10),
    }
    assert "system prompt" not in response.text


def test_publish_flow_refuses_without_a_draft(server, monkeypatch):
    _initialize(server, TOKEN_PUBLISH)
    monkeypatch.setattr(
        mcp_tools,
        "_tenant_row",
        lambda tenant: {"name": "Warung", "agent_config_draft": {}, "workflow_config": {}},
    )
    monkeypatch.setattr(
        mcp_tools, "_promote_draft", lambda tenant: (_ for _ in ()).throw(AssertionError("no publish"))
    )
    response = _call(server, TOKEN_PUBLISH, "voicenow_publish_flow")
    assert _result(response)["isError"] is True
    assert "no agent flow draft" in _text(response).lower()


def test_publish_flow_refuses_when_the_tenant_may_not_publish(server, monkeypatch):
    _initialize(server, TOKEN_PUBLISH)
    monkeypatch.setattr(
        mcp_tools,
        "_tenant_row",
        lambda tenant: {"name": "Warung", "agent_config_draft": {"flow": {}}, "workflow_config": {}},
    )
    monkeypatch.setattr(mcp_tools, "build_tenant_system_prompt", lambda *a, **k: "prompt")
    monkeypatch.setattr(mcp_tools, "_promote_draft", lambda tenant: None)
    response = _call(server, TOKEN_PUBLISH, "voicenow_publish_flow")
    assert _result(response)["isError"] is True
    assert "not allowed to publish" in _text(response)


# ---------------------------------------------------------------------------
# No token material anywhere
# ---------------------------------------------------------------------------


def test_no_whatsapp_token_in_any_tool_output_or_audit_row(server, audits, monkeypatch):
    _initialize(server, TOKEN_RW)
    monkeypatch.setattr(whatsapp_token_links, "pending_token", lambda tenant: None)
    monkeypatch.setattr(meta_channel, "channel_credentials", lambda tenant: ("w", "p", ACCESS_TOKEN))
    monkeypatch.setattr(
        meta_channel,
        "save_byo_binding",
        lambda tenant, **kwargs: {
            "connected": True,
            "phone_number_id": kwargs["phone_number_id"],
            "waba_id": kwargs["waba_id"],
            "mode": "standard",
            "credentials_ready": True,
        },
    )
    monkeypatch.setattr(whatsapp_token_links, "consume_pending", lambda tenant: None)
    monkeypatch.setattr(
        meta_webhook_tokens, "provision", lambda tenant: {"token": "tenant-verify-token"}
    )
    monkeypatch.setattr(
        meta_channel,
        "public_status",
        lambda tenant: {"connected": True, "phone_number_id": "333", "waba_id": "222", "credentials_ready": True},
    )
    monkeypatch.setattr(inbox_wa, "channel_statuses", lambda tenant: [])
    monkeypatch.setattr(mcp_tools, "_channel_timestamps", lambda tenant: {})

    bodies: list[str] = []
    for tool, arguments in (
        ("voicenow_webhook_settings", {}),
        ("voicenow_channel_status", {}),
        ("voicenow_bind_whatsapp", {"app_id": "111", "waba_id": "222", "phone_number_id": "333"}),
    ):
        response = _call(server, TOKEN_RW, tool, arguments)
        bodies.append(response.text)
        assert ACCESS_TOKEN not in response.text

    for row in audits:
        assert ACCESS_TOKEN not in json.dumps(row)
        assert not any(part and ACCESS_TOKEN in str(part) for part in row)


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------


def test_rate_limit_answers_429_per_token(server, monkeypatch):
    monkeypatch.setenv("MCP_RATE_LIMIT_PER_MINUTE", "2")
    _initialize(server, TOKEN_READ)  # hit 1
    assert _post(server, TOKEN_READ, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).status_code == 200  # hit 2
    blocked = _post(server, TOKEN_READ, {"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "60"
    assert "rate limit" in blocked.text
    assert TENANT not in blocked.text
    # Other tokens are independent.
    assert _initialize(server, TOKEN_RW).get("result") is not None


def test_audit_rows_carry_tenant_tool_token_and_outcome(server, audits, monkeypatch):
    _initialize(server, TOKEN_READ)
    monkeypatch.setattr(meta_webhook_tokens, "provision", lambda tenant: {"token": "verify"})
    _call(server, TOKEN_READ, "voicenow_webhook_settings")
    tenant, token_id, tool, outcome = audits[-1]
    assert tenant == TENANT
    assert token_id == IDENTITIES[TOKEN_READ].token_id
    assert tool == "voicenow_webhook_settings"
    assert outcome == "ok"


# ---------------------------------------------------------------------------
# Wiring guards: exempt transport, audit inventory, dashboard auth
# ---------------------------------------------------------------------------


def test_unified_app_exempts_the_mcp_transport_and_audits_dashboard_actions():
    from src import audit
    from src.unified_server import _EXEMPT

    assert "/api/mcp" in _EXEMPT
    assert "POST /api/mcp" in audit.EXCLUDED
    assert ("POST", "/api/settings/agent-tokens") in audit.ROUTES
    assert ("POST", "/api/integrations/whatsapp-token-link/complete") in audit.ROUTES
    assert ("DELETE", "/api/settings/agent-tokens/{token_id}") in audit.ROUTES


@pytest.fixture()
def dashboard(monkeypatch):
    from src import unified_server_mcp_routes as routes
    from src.tenant_staff_access import StaffAccess

    monkeypatch.setattr(
        routes, "_owner", lambda request: StaffAccess(tenant_id=TENANT, user_id="u-1", role="owner")
    )
    app = FastAPI()
    app.include_router(dashboard_router)
    return TestClient(app), routes


def test_dashboard_create_token_shows_the_value_once(dashboard, monkeypatch):
    client, routes = dashboard
    monkeypatch.setattr(
        agent_tokens,
        "create",
        lambda tenant, **kwargs: (
            "vna_plain-once-ffffffffffffffffffffffffffffffff",
            {"id": "x", "name": "Claude", "hint": "plain-onc", "scopes": ["read"]},
        ),
    )
    response = client.post("/api/settings/agent-tokens", json={"name": "Claude"})
    assert response.status_code == 200
    body = response.json()
    assert body["token"].startswith("vna_")
    assert body["endpoint"].endswith("/api/mcp")
    assert "shown once" in body["notice"]

    monkeypatch.setattr(agent_tokens, "list_tokens", lambda tenant: [{"id": "x", "name": "Claude"}])
    listing = client.get("/api/settings/agent-tokens")
    assert listing.status_code == 200
    assert "vna_plain-once" not in listing.text


def test_dashboard_non_owner_is_forbidden(monkeypatch):
    from src import unified_server_mcp_routes as routes

    def forbidden(request):
        raise HTTPException(403, "owner access required")

    monkeypatch.setattr(routes, "_owner", forbidden)
    app = FastAPI()
    app.include_router(dashboard_router)
    client = TestClient(app)
    assert client.get("/api/settings/agent-tokens").status_code == 403
    assert client.post("/api/integrations/whatsapp-token-link/complete", json={"link": "x" * 10, "access_token": "t"}).status_code == 403


def test_dashboard_endpoint_reports_whether_public_base_url_is_configured(dashboard, monkeypatch):
    """The panel needs to know whether the endpoint came from PUBLIC_BASE_URL.

    Without that flag it cannot tell a public URL from the internal
    ``request.base_url`` the API sees behind the dashboard proxy.
    """
    client, _routes = dashboard
    monkeypatch.setattr(agent_tokens, "list_tokens", lambda tenant: [])
    for name in ("PUBLIC_BASE_URL", "APP_BASE_URL", "NEXT_PUBLIC_APP_URL"):
        monkeypatch.delenv(name, raising=False)

    local = client.get("/api/settings/agent-tokens")
    assert local.status_code == 200
    assert local.json()["origin_configured"] is False
    assert local.json()["endpoint"].endswith("/api/mcp")

    monkeypatch.setenv("PUBLIC_BASE_URL", "https://voice.example.test/")
    public = client.get("/api/settings/agent-tokens")
    body = public.json()
    assert body["origin_configured"] is True
    assert body["endpoint"] == "https://voice.example.test/api/mcp"


def test_token_link_submit_is_single_use_and_encrypts_extracted_token(dashboard, monkeypatch):
    client, _routes = dashboard
    state = {"claims": 0}
    row = {
        "id": "33333333-3333-3333-3333-333333333301",
        "app_id": "111",
        "waba_id": "222",
        "phone_number_id": "333",
        "used_at": None,
    }

    def claim(tenant, secret):
        state["claims"] += 1
        return row if state["claims"] == 1 else None

    monkeypatch.setattr(whatsapp_token_links, "claim", claim)
    monkeypatch.setattr(whatsapp_token_links, "store_token", lambda tenant, link_id, encrypted: None)
    monkeypatch.setattr(whatsapp_token_links, "consume_pending", lambda tenant: None)
    monkeypatch.setattr(whatsapp_token_links, "release", lambda tenant, link_id: None)
    monkeypatch.setattr(
        meta_channel,
        "encrypt_secret",
        lambda value: "fernet-ciphertext-" + str(len(value)),
    )
    saved: dict[str, str] = {}

    def save(tenant, **kwargs):
        saved.update(kwargs)
        return {"connected": True, "phone_number_id": kwargs["phone_number_id"], "waba_id": kwargs["waba_id"]}

    monkeypatch.setattr(meta_channel, "save_byo_binding", save)

    first = client.post(
        "/api/integrations/whatsapp-token-link/complete",
        json={"link": "vnl_secret-link-value", "access_token": ACCESS_TOKEN},
    )
    assert first.status_code == 200, first.text
    assert first.json()["bound"] is True
    assert ACCESS_TOKEN not in first.text
    # The token reaches the vault in memory; the ciphertext is what is stored.
    assert saved["access_token"] == ACCESS_TOKEN

    second = client.post(
        "/api/integrations/whatsapp-token-link/complete",
        json={"link": "vnl_secret-link-value", "access_token": ACCESS_TOKEN},
    )
    assert second.status_code == 410
    assert "expired or was already used" in second.text


def test_token_link_expired_or_unknown_is_410(dashboard, monkeypatch):
    client, _routes = dashboard
    monkeypatch.setattr(whatsapp_token_links, "claim", lambda tenant, secret: None)
    response = client.post(
        "/api/integrations/whatsapp-token-link/complete",
        json={"link": "vnl_expired-link-value", "access_token": ACCESS_TOKEN},
    )
    assert response.status_code == 410


def test_token_link_without_ids_only_parks_the_token(dashboard, monkeypatch):
    client, _routes = dashboard
    monkeypatch.setattr(
        whatsapp_token_links,
        "claim",
        lambda tenant, secret: {"id": "33333333-3333-3333-3333-333333333302", "app_id": None, "waba_id": None, "phone_number_id": None},
    )
    monkeypatch.setattr(whatsapp_token_links, "store_token", lambda *a: None)
    monkeypatch.setattr(meta_channel, "encrypt_secret", lambda value: "cipher")
    monkeypatch.setattr(
        meta_channel,
        "save_byo_binding",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no binding without ids")),
    )
    response = client.post(
        "/api/integrations/whatsapp-token-link/complete",
        json={"link": "vnl_park-only-link", "access_token": ACCESS_TOKEN},
    )
    assert response.status_code == 200
    assert response.json()["bound"] is False
    assert "saved" in response.json()["message"].lower()
    assert ACCESS_TOKEN not in response.text


def test_token_link_rejects_whitespace_tokens_and_releases_the_claim(dashboard, monkeypatch):
    client, _routes = dashboard
    released: list[str] = []
    monkeypatch.setattr(
        whatsapp_token_links,
        "claim",
        lambda tenant, secret: {"id": "33333333-3333-3333-3333-333333333303"},
    )
    monkeypatch.setattr(whatsapp_token_links, "release", lambda tenant, link_id: released.append(link_id))
    response = client.post(
        "/api/integrations/whatsapp-token-link/complete",
        json={"link": "vnl_whitespace-link", "access_token": "has space"},
    )
    assert response.status_code == 422
    assert released == ["33333333-3333-3333-3333-333333333303"]


def test_dashboard_revoke_token(dashboard, monkeypatch):
    client, _routes = dashboard
    original_revoke = agent_tokens.revoke
    monkeypatch.setattr(
        agent_tokens,
        "revoke",
        lambda tenant, token_id: {"id": token_id, "revoked_at": "2026-12-09T10:00:00+00:00"},
    )
    response = client.delete("/api/settings/agent-tokens/22222222-2222-2222-2222-222222222201")
    assert response.status_code == 200
    assert response.json()["ok"] is True

    monkeypatch.setattr(agent_tokens, "revoke", lambda tenant, token_id: None)
    assert client.delete("/api/settings/agent-tokens/22222222-2222-2222-2222-222222222202").status_code == 404
    # The real resolver rejects a malformed id before any SQL runs.
    monkeypatch.setattr(agent_tokens, "revoke", original_revoke)
    assert client.delete("/api/settings/agent-tokens/not-a-uuid").status_code == 422

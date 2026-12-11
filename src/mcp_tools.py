"""The VoiceNow MCP tools (v0) served at ``/api/mcp``.

A user's own agent connects to two MCP servers: Meta's
``whatsapp_business_tools`` and ours. The agent configures the webhook and
subscribes the WABA through Meta, then finishes the binding and publishing here.
Agent tool arguments land in the agent's transcript and the provider's logs, so
the WhatsApp access token is **never** a tool argument. Binding accepts ids
only; when no token is stored the tool refuses with an actionable message and a
one-time dashboard link where the user pastes the token themselves.

Each tool declares exactly one scope and the call is refused before any data is
read when the calling token does not carry it. Every call writes one audit row
(tenant, tool, actor token id, outcome). ``tools/list`` is static: it never
reads tenant data.
"""

from __future__ import annotations

import functools
import json
import logging
import os
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable

from starlette.concurrency import run_in_threadpool

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from fastapi import HTTPException

from src import agent_tokens, inbox_wa, meta_channel, meta_webhook_tokens, whatsapp_token_links
from src.prompts.compose import build_tenant_system_prompt

log = logging.getLogger(__name__)

SERVER_NAME = "voicenow"
SERVER_INSTRUCTIONS = (
    "VoiceNow is the WhatsApp AI agent platform for this business. "
    "Read voicenow_webhook_settings, then configure the same callback URL and "
    "verify token on Meta's WhatsApp Business Tools MCP server, subscribe the "
    "messages field, and bind the WABA and phone number here with "
    "voicenow_bind_whatsapp. When no WhatsApp access token is stored yet the "
    "tool returns a dashboard link: the user opens it and pastes the token "
    "themselves. Never ask the user to send the token through this chat."
)


@dataclass(frozen=True)
class CallContext:
    """Verified caller for one HTTP request: tenant, token, scopes and origin."""

    identity: agent_tokens.AgentIdentity
    origin: str


_CALL: ContextVar[CallContext | None] = ContextVar("voicenow_mcp_call", default=None)


def bind_call(context: CallContext | None) -> object:
    """Set the verified caller for the current ASGI request (token reset)."""
    return _CALL.set(context)


def reset_call(token: object) -> None:
    _CALL.reset(token)  # type: ignore[arg-type]


def current_call() -> CallContext:
    context = _CALL.get()
    if context is None:
        raise ToolError("This tool call has no authenticated business context.")
    return context


class Refusal(ToolError):
    """An actionable refusal (missing scope, no stored token) — not an outage."""


def _json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True)


def _scope_error(scope: str) -> str:
    return (
        f"This agent token does not carry the '{scope}' scope. "
        "Ask the business owner to add that scope in Settings > Agent tokens, "
        "then retry."
    )


def _guarded(name: str, scope: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register an MCP tool that enforces ``scope`` and audits every call."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        async def runner(*args: Any, **kwargs: Any) -> Any:
            identity = current_call().identity
            if not identity.has_scope(scope):
                agent_tokens.record_call(identity.tenant_id, identity.token_id, name, "denied")
                raise Refusal(_scope_error(scope))
            try:
                result = await run_in_threadpool(fn, *args, **kwargs)
            except Refusal:
                agent_tokens.record_call(identity.tenant_id, identity.token_id, name, "denied")
                raise
            except HTTPException as exc:
                # Store/binding refusals carry a human-readable detail; a server
                # failure is reported as an error and never leaks internals.
                outcome = "error" if exc.status_code >= 500 else "denied"
                agent_tokens.record_call(identity.tenant_id, identity.token_id, name, outcome)
                raise ToolError(str(exc.detail)) from None
            except ToolError as exc:
                agent_tokens.record_call(identity.tenant_id, identity.token_id, name, "error")
                raise ToolError(str(exc)) from None
            except Exception as exc:  # noqa: BLE001 - never leak internals to the agent
                agent_tokens.record_call(identity.tenant_id, identity.token_id, name, "error")
                log.warning("[mcp] %s failed: %s", name, type(exc).__name__)
                raise ToolError(
                    f"VoiceNow could not complete {name} ({type(exc).__name__}). "
                    "The draft or binding is unchanged; retry once the server is healthy."
                ) from None
            agent_tokens.record_call(identity.tenant_id, identity.token_id, name, "ok")
            return result

        return runner

    return decorator


mcp = MCPServer(name=SERVER_NAME, instructions=SERVER_INSTRUCTIONS, version="0.1.0")


# ---------------------------------------------------------------------------
# Read tools
# ---------------------------------------------------------------------------


@mcp.tool(
    name="voicenow_webhook_settings",
    description=(
        "Read VoiceNow's WhatsApp webhook settings for this business: the Meta "
        "callback URL and the tenant verify token. Use them when configuring the "
        "webhook on Meta's WhatsApp Business Tools MCP server. Read-only."
    ),
    structured_output=False,
)
@_guarded("voicenow_webhook_settings", "read")
def webhook_settings() -> str:
    call = current_call()
    tenant = call.identity.tenant_id
    entry = meta_webhook_tokens.provision(tenant)
    return _json(
        {
            "callback_url": f"{call.origin}/api/meta/webhook",
            "verify_token": entry.get("token"),
            "subscribe_fields": ["messages"],
            "notes": [
                "Configure this callback and verify token on Meta's WhatsApp Business "
                "Tools MCP server, then subscribe the messages field.",
                "The verify token proves control of the callback URL during the Meta "
                "handshake; inbound events are still signature-checked.",
            ],
        }
    )


@mcp.tool(
    name="voicenow_channel_status",
    description=(
        "Read the bound channels for this business, provider readiness, and the "
        "last inbound and outbound message timestamps. Read-only."
    ),
    structured_output=False,
)
@_guarded("voicenow_channel_status", "read")
def channel_status() -> str:
    tenant = current_call().identity.tenant_id
    status = meta_channel.public_status(tenant)
    try:
        channels = inbox_wa.channel_statuses(tenant)
    except Exception:  # noqa: BLE001 - the WhatsApp vault answer still stands
        channels = []
    stamps = _channel_timestamps(tenant)
    whatsapp = {
        "channel": "whatsapp",
        "bound": bool(status.get("connected")),
        "phone_number_id": status.get("phone_number_id"),
        "waba_id": status.get("waba_id"),
        "app_id": status.get("app_id"),
        "mode": status.get("mode"),
        "provider_ready": bool(status.get("credentials_ready")),
        "readiness": next(
            (row.get("reason") for row in channels if row.get("channel") == "whatsapp"),
            None,
        ),
    }
    return _json(
        {
            "channels": [whatsapp],
            "other_channels": [
                {"channel": row.get("channel"), "ready": row.get("ready"), "reason": row.get("reason")}
                for row in channels
                if row.get("channel") != "whatsapp"
            ],
            "provider_ready": bool(status.get("credentials_ready")),
            "byo_enabled": bool(status.get("byo_enabled")),
            "last_inbound_at": stamps.get("last_inbound_at"),
            "last_outbound_at": stamps.get("last_outbound_at"),
            "last_message_at": stamps.get("last_message_at"),
            "binding_updated_at": stamps.get("binding_updated_at"),
        }
    )


@mcp.tool(
    name="voicenow_list_conversations",
    description=(
        "List the most recent WhatsApp conversations with channel, state, "
        "assignee and last message time. Bodies are reduced to a short preview. "
        "Read-only and bounded (default 20, maximum 50)."
    ),
    structured_output=False,
)
@_guarded("voicenow_list_conversations", "read")
def list_conversations(limit: int = 20, channel: str = "") -> str:
    tenant = current_call().identity.tenant_id
    size = max(1, min(int(limit or 20), 50))
    wanted = (channel or "").strip() or None
    data = inbox_wa.list_threads(tenant, limit=size, channel=wanted)
    try:
        directory = inbox_wa.staff_directory(tenant)
    except Exception:  # noqa: BLE001 - an unknown assignee must not block the list
        directory = {}
    items = []
    for row in data.get("items") or []:
        assignee_id = str(row.get("assignee_id") or "").strip()
        person = directory.get(assignee_id) if assignee_id else None
        items.append(
            {
                "conversation_id": row.get("conversation_id"),
                "channel": row.get("channel"),
                "state": row.get("state") or row.get("mode"),
                "assignee": (person or {}).get("name") if person else None,
                "last_message_at": row.get("last_message_at"),
                "last_inbound_at": row.get("last_inbound_at"),
                "preview": _preview(row.get("last_message")),
            }
        )
    return _json({"items": items, "complete": bool(data.get("complete", True)), "limit": size})


# ---------------------------------------------------------------------------
# Write tools
# ---------------------------------------------------------------------------


@mcp.tool(
    name="voicenow_bind_whatsapp",
    description=(
        "Bind a WhatsApp Business Account and phone number to VoiceNow. Takes the "
        "public Meta ids only (app_id, waba_id, phone_number_id). If no WhatsApp "
        "access token is stored yet, the tool refuses and returns a one-time "
        "dashboard link the user opens to paste the token themselves. Requires "
        "the channels:write scope."
    ),
    structured_output=False,
)
@_guarded("voicenow_bind_whatsapp", "channels:write")
def bind_whatsapp(
    app_id: str,
    waba_id: str,
    phone_number_id: str,
) -> str:
    call = current_call()
    tenant = call.identity.tenant_id
    for value, field in (
        (app_id, "app_id"),
        (waba_id, "waba_id"),
        (phone_number_id, "phone_number_id"),
    ):
        text = str(value or "").strip()
        if not text.isdigit() or len(text) > 32:
            raise Refusal(
                f"The {field} must be the numeric Meta id. Read it from Meta's phone "
                "number list (phone_number_id) and the WABA list (waba_id), then retry."
            )
    token = _stored_token(tenant)
    if token is None:
        secret, _row = whatsapp_token_links.create(
            tenant,
            app_id=app_id,
            waba_id=waba_id,
            phone_number_id=phone_number_id,
            token_id=call.identity.token_id,
        )
        url = whatsapp_token_links.link_url(call.origin, secret)
        raise Refusal(
            "No WhatsApp access token is stored for this business yet, and it must "
            "never be sent through this chat. Open this one-time link in the "
            f"dashboard while signed in and paste the System User access token: {url} "
            "The link is single use and expires in "
            f"{whatsapp_token_links.ttl_minutes()} minutes. Then call "
            "voicenow_bind_whatsapp again with the same ids."
        )
    # Keep the verify token the manual wizard may have stored: this call only
    # rebinds ids and must not wipe non-secret configuration.
    try:
        existing = meta_channel.byo_metadata(tenant) or {}
    except Exception:  # noqa: BLE001 - losing the optional metadata must not block binding
        existing = {}
    status = meta_channel.save_byo_binding(
        tenant,
        app_id=str(app_id),
        waba_id=str(waba_id),
        phone_number_id=str(phone_number_id),
        access_token=token,
        verify_token=existing.get("verify_token"),
    )
    whatsapp_token_links.consume_pending(tenant)
    return _json(
        {
            "bound": bool(status.get("connected")),
            "channel": "whatsapp",
            "phone_number_id": status.get("phone_number_id"),
            "waba_id": status.get("waba_id"),
            "mode": status.get("mode"),
            "provider_ready": bool(status.get("credentials_ready")),
            "next": "Call voicenow_channel_status to confirm readiness, then "
            "voicenow_publish_flow if the agent flow is ready.",
        }
    )


@mcp.tool(
    name="voicenow_token_link",
    description=(
        "Create a single-use, short-lived dashboard link where the user pastes "
        "the WhatsApp access token themselves. The token is never returned to, or "
        "accepted from, the agent. Requires the channels:write scope."
    ),
    structured_output=False,
)
@_guarded("voicenow_token_link", "channels:write")
def token_link() -> str:
    call = current_call()
    secret, row = whatsapp_token_links.create(
        call.identity.tenant_id,
        token_id=call.identity.token_id,
    )
    url = whatsapp_token_links.link_url(call.origin, secret)
    return _json(
        {
            "url": url,
            "expires_at": row.get("expires_at"),
            "single_use": True,
            "instructions": (
                "Open this link in the dashboard while signed in and paste the "
                "WhatsApp System User access token there. Never paste it into this "
                "chat. After saving, call voicenow_bind_whatsapp with app_id, "
                "waba_id and phone_number_id."
            ),
        }
    )


@mcp.tool(
    name="voicenow_publish_flow",
    description=(
        "Publish the current agent flow draft for this business and return the "
        "resulting prompt length. Nothing else is returned. Requires the "
        "flows:publish scope."
    ),
    structured_output=False,
)
@_guarded("voicenow_publish_flow", "flows:publish")
def publish_flow() -> str:
    tenant = current_call().identity.tenant_id
    row = _tenant_row(tenant)
    if row is None:
        raise Refusal("This business could not be read, so there is nothing to publish.")
    draft = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
    workflow = row.get("workflow_config") if isinstance(row.get("workflow_config"), dict) else {}
    if not draft:
        raise Refusal(
            "There is no agent flow draft to publish yet. Build or save the flow in "
            "Agent Studio first, then call voicenow_publish_flow again."
        )
    locale = str(draft.get("language") or "en")
    try:
        prompt = build_tenant_system_prompt(
            draft,
            str(row.get("name") or ""),
            workflow,
            vertical=str(row.get("vertical") or "") or None,
            locale=locale,
        )
    except Exception as exc:  # noqa: BLE001 - a broken draft must not half-publish
        log.warning("[mcp] publish render failed: %s", type(exc).__name__)
        raise Refusal(
            "The agent flow draft could not be rendered, so nothing was published. "
            "Open Agent Studio and fix the flow, then retry."
        ) from None
    published_at = _promote_draft(tenant)
    if published_at is None:
        raise Refusal(
            "The draft was not published: the business is not allowed to publish "
            "right now (it may be suspended or still need the consent step). Finish "
            "onboarding in the dashboard, then retry."
        )
    return _json(
        {
            "published": True,
            "published_at": published_at,
            "prompt_characters": len(prompt),
        }
    )


# ---------------------------------------------------------------------------
# Data helpers (SQL through the shared transport; no token material returned)
# ---------------------------------------------------------------------------


def _stored_token(tenant_id: str) -> str | None:
    """The access token already held server-side, parked link first."""
    try:
        parked = whatsapp_token_links.pending_token(tenant_id)
    except Exception:  # noqa: BLE001 - a broken parked token is not a stored one
        parked = None
    if parked:
        return parked
    try:
        _waba, _phone, token = meta_channel.channel_credentials(tenant_id)
    except Exception:  # noqa: BLE001 - 404 means "nothing stored yet"
        return None
    return token or None


def _preview(body: Any, limit: int = 80) -> str | None:
    text = " ".join(str(body or "").split())
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 1] + "\u2026"


def _channel_timestamps(tenant_id: str) -> dict[str, Any]:
    tid = meta_channel.tenant_uuid(tenant_id)
    raw = meta_channel.query(
        "SELECT coalesce(json_build_object("
        "'last_inbound_at',(SELECT max(t.last_inbound_at) FROM public.inbox_threads t "
        f"WHERE t.tenant_id='{tid}'),"
        "'last_message_at',(SELECT max(t.last_message_at) FROM public.inbox_threads t "
        f"WHERE t.tenant_id='{tid}'),"
        "'last_outbound_at',(SELECT max(m.created_at) FROM public.inbox_messages m "
        f"WHERE m.tenant_id='{tid}' AND m.direction='outbound'),"
        "'binding_updated_at',(SELECT max(c.updated_at) FROM public.meta_channels c "
        f"WHERE c.tenant_id='{tid}')"
        ")::text,'null')"
    )
    if not raw or raw == "null":
        return {}
    value = json.loads(raw)
    return value if isinstance(value, dict) else {}


def _tenant_row(tenant_id: str) -> dict[str, Any] | None:
    tid = meta_channel.tenant_uuid(tenant_id)
    raw = meta_channel.query(
        "SELECT coalesce(json_build_object("
        "'name',name,'vertical',vertical,'status',status,"
        "'agent_config_draft',agent_config_draft,'workflow_config',workflow_config"
        ")::text,'null') "
        f"FROM public.tenants WHERE id='{tid}'"
    )
    if not raw or raw == "null":
        return None
    row = json.loads(raw)
    return row if isinstance(row, dict) else None


def _promote_draft(tenant_id: str) -> str | None:
    """Copy the draft into the published config, honouring the consent gate.

    The console publishes through ``finish_console_agent_publish``, which needs a
    user JWT to open the attempt. An agent token is not a user session, so this
    applies the same tenant-row promotion and the same consent predicate the
    publish RPC checks before it promotes anything.
    """
    tid = meta_channel.tenant_uuid(tenant_id)
    raw = meta_channel.query(
        "WITH promoted AS ("
        "UPDATE public.tenants SET agent_config=agent_config_draft, "
        "config_published_at=now() "
        f"WHERE id='{tid}' AND status NOT IN ('deleted','suspended') "
        "AND coalesce(agent_config_draft,'{}'::jsonb) <> '{}'::jsonb "
        "AND (status <> 'draft' OR public.has_current_consent(id, owner_id)) "
        "RETURNING config_published_at) "
        "SELECT coalesce(json_build_object('published_at',config_published_at)::text,'null') "
        "FROM promoted"
    )
    if not raw or raw == "null":
        return None
    value = json.loads(raw)
    return str(value.get("published_at") or "") or None


TOOL_SCOPES: dict[str, str] = {
    "voicenow_webhook_settings": "read",
    "voicenow_channel_status": "read",
    "voicenow_list_conversations": "read",
    "voicenow_bind_whatsapp": "channels:write",
    "voicenow_token_link": "channels:write",
    "voicenow_publish_flow": "flows:publish",
}


def public_origin(scope_headers: dict[str, str] | Any) -> str:
    """Public origin for links: configured base URL, else the request origin."""
    configured = (
        os.environ.get("PUBLIC_BASE_URL")
        or os.environ.get("APP_BASE_URL")
        or os.environ.get("NEXT_PUBLIC_APP_URL")
        or ""
    ).strip()
    if configured:
        return configured.rstrip("/")
    return str(scope_headers.get("origin") or "").rstrip("/")


__all__ = [
    "CallContext",
    "Refusal",
    "SERVER_INSTRUCTIONS",
    "SERVER_NAME",
    "TOOL_SCOPES",
    "bind_call",
    "current_call",
    "mcp",
    "public_origin",
    "reset_call",
]

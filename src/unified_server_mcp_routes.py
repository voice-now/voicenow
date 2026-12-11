"""VoiceNow MCP endpoint (``/api/mcp``) and the dashboard routes around it.

The endpoint speaks Streamable HTTP through the official Python ``mcp`` SDK and
lives inside the existing FastAPI process: no second service, no change to the
existing routes or their Supabase-JWT auth. ``/api/mcp`` is exempt from the
dashboard JWT middleware because it has its own credential — a tenant *agent
token* presented as ``Authorization: Bearer vna_...``. A request without a valid
token is answered 401 before the MCP transport sees it, so no tenant data can be
read.

The transport is stateless: each HTTP request is authenticated on its own and
carries no session state, so two tokens can never share a session. The bearer
identity is published to the tool layer through a context variable set by the
endpoint and reset when the request finishes.

Dashboard routes in this module:

* ``GET    /api/settings/agent-tokens``            list tokens (never the value)
* ``POST   /api/settings/agent-tokens``            create one; plain token shown once
* ``DELETE /api/settings/agent-tokens/{id}``       revoke
* ``POST   /api/integrations/whatsapp-token-link/complete``
  the one-time link the user opens to paste the WhatsApp access token; the value
  is encrypted with the same Fernet key the BYO binding uses and is never
  echoed back.
"""

from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from src import agent_tokens, mcp_tools, meta_channel, whatsapp_token_links
from src.mcp_tools import CallContext

log = logging.getLogger(__name__)

ENDPOINT_PATH = "/api/mcp"
MAX_ACCESS_TOKEN_CHARS = 4096

router = APIRouter(prefix="/api", tags=["agent-mcp"])

# The transport manager is created once per application lifespan (re-entering
# the lifespan rebuilds it, which the test suite does per client).
_manager: Any = None
_manager_lock = threading.Lock()


def _transport_security() -> Any:
    """Optional DNS-rebinding allow-list; bearer auth is the actual gate.

    A self-hoster behind a reverse proxy sets ``MCP_ALLOWED_HOSTS`` (comma
    separated) to enforce Host/Origin checks. Unset leaves the SDK protection
    off: the credential, not the origin, decides who may read tenant data.
    """
    from mcp.server.transport_security import TransportSecuritySettings

    raw = os.environ.get("MCP_ALLOWED_HOSTS", "").strip()
    hosts = [item.strip() for item in raw.split(",") if item.strip()]
    if not hosts:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    origins = [
        item.strip()
        for item in (os.environ.get("MCP_ALLOWED_ORIGINS", "").strip()).split(",")
        if item.strip()
    ]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=origins,
    )


@asynccontextmanager
async def mcp_lifespan(app: Any = None):
    """Start the Streamable HTTP session manager for this app lifespan."""
    global _manager
    mcp_tools.mcp.streamable_http_app(
        streamable_http_path=ENDPOINT_PATH,
        stateless_http=True,
        json_response=True,
        transport_security=_transport_security(),
    )
    manager = mcp_tools.mcp.session_manager
    async with manager.run():
        with _manager_lock:
            _manager = manager
        try:
            yield
        finally:
            with _manager_lock:
                _manager = None


def _header(scope: Scope, name: str) -> str:
    target = name.lower().encode("latin-1")
    for key, value in scope.get("headers") or []:
        if key.lower() == target:
            return value.decode("latin-1")
    return ""


def _request_origin(scope: Scope) -> str:
    scheme = _header(scope, "x-forwarded-proto") or str(scope.get("scheme") or "http")
    host = _header(scope, "x-forwarded-host") or _header(scope, "host")
    return f"{scheme.split(',')[0].strip()}://{host}".rstrip("/") if host else ""


def _bearer(scope: Scope) -> str:
    value = _header(scope, "authorization").strip()
    if not value.lower().startswith("bearer "):
        return ""
    return value[7:].strip()


class McpEndpoint:
    """ASGI app for exactly ``/api/mcp``: authenticate, then hand off to the SDK."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        manager = _manager
        if manager is None:
            await JSONResponse(
                {"detail": "MCP transport is not running"}, status_code=503
            )(scope, receive, send)
            return
        raw = _bearer(scope)
        if not raw:
            await JSONResponse(
                {"detail": "missing bearer token"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )(scope, receive, send)
            return
        try:
            identity = await run_in_threadpool(agent_tokens.verify, raw)
        except HTTPException as exc:
            await JSONResponse(
                {"detail": str(exc.detail)}, status_code=exc.status_code
            )(scope, receive, send)
            return
        if identity is None:
            await JSONResponse(
                {"detail": "invalid or expired agent token"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )(scope, receive, send)
            return
        if not agent_tokens.rate_limit_ok(identity.token_id):
            await JSONResponse(
                {"detail": "rate limit exceeded for this agent token"},
                status_code=429,
                headers={"Retry-After": str(int(agent_tokens.RATE_WINDOW_S))},
            )(scope, receive, send)
            return
        origin = mcp_tools.public_origin({"origin": _request_origin(scope)})
        token = mcp_tools.bind_call(CallContext(identity=identity, origin=origin))
        try:
            await manager.handle_request(scope, receive, send)
        finally:
            mcp_tools.reset_call(token)


_MCP_ENDPOINT = McpEndpoint()
MCP_ROUTE = Route(ENDPOINT_PATH, endpoint=_MCP_ENDPOINT, methods=["GET", "POST", "DELETE"])


# ---------------------------------------------------------------------------
# Dashboard: agent tokens
# ---------------------------------------------------------------------------


def _owner(request: Request):
    from src.tenant_staff_access import resolve_staff_access

    actor = resolve_staff_access(request)
    if actor.role != "owner":
        raise HTTPException(403, "owner access required")
    return actor


def _configured_base_url() -> str:
    return (
        os.environ.get("PUBLIC_BASE_URL")
        or os.environ.get("APP_BASE_URL")
        or os.environ.get("NEXT_PUBLIC_APP_URL")
        or ""
    ).strip()


def _base_url(request: Request) -> str:
    return (_configured_base_url() or str(request.base_url)).rstrip("/")


class AgentTokenCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=agent_tokens.NAME_MAX_CHARS)
    scopes: list[str] | None = None
    expires_in_days: int | None = None


class TokenLinkSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    link: str = Field(min_length=8, max_length=200)
    access_token: str = Field(min_length=1, max_length=MAX_ACCESS_TOKEN_CHARS)


@router.get("/settings/agent-tokens")
def list_agent_tokens(request: Request) -> dict[str, Any]:
    actor = _owner(request)
    return {
        "endpoint": f"{_base_url(request)}{ENDPOINT_PATH}",
        "origin_configured": bool(_configured_base_url()),
        "tokens": agent_tokens.list_tokens(actor.tenant_id),
        "available_scopes": agent_tokens.available_scopes(),
        "default_scopes": agent_tokens.default_scopes(),
    }


@router.post("/settings/agent-tokens")
def create_agent_token(request: Request, body: AgentTokenCreate) -> dict[str, Any]:
    actor = _owner(request)
    plain, row = agent_tokens.create(
        actor.tenant_id,
        name=body.name,
        scopes=body.scopes,
        expires_in_days=body.expires_in_days,
        created_by=actor.user_id,
    )
    return {
        "token": plain,
        "token_meta": row,
        "endpoint": f"{_base_url(request)}{ENDPOINT_PATH}",
        "origin_configured": bool(_configured_base_url()),
        "notice": "Copy this token now; it is shown once and cannot be recovered.",
    }


@router.delete("/settings/agent-tokens/{token_id}")
def revoke_agent_token(request: Request, token_id: str) -> dict[str, Any]:
    actor = _owner(request)
    try:
        row = agent_tokens.revoke(actor.tenant_id, token_id)
    except ValueError:
        raise HTTPException(422, "invalid agent token id") from None
    if row is None:
        raise HTTPException(404, "agent token not found")
    return {"ok": True, "token_meta": row}


@router.post("/integrations/whatsapp-token-link/complete")
def complete_whatsapp_token_link(request: Request, body: TokenLinkSubmit) -> dict[str, Any]:
    """Store the pasted WhatsApp access token for this link's tenant.

    The link is single use: the first claim wins, so a replayed submit answers
    410. When the link carried the Meta ids (created by
    ``voicenow_bind_whatsapp``) the binding completes here; otherwise the
    encrypted token waits for the next bind call. The pasted value is never
    echoed, logged or audited.
    """
    actor = _owner(request)
    tenant = actor.tenant_id
    claim = whatsapp_token_links.claim(tenant, body.link)
    if claim is None:
        raise HTTPException(410, "This link has expired or was already used. Ask your agent for a new one.")
    token = body.access_token.strip()
    if not token or any(ord(char) < 33 or ord(char) == 127 for char in token):
        whatsapp_token_links.release(tenant, str(claim.get("id")))
        raise HTTPException(422, "The access token looks empty or contains whitespace.")
    link_id = str(claim.get("id"))
    try:
        encrypted = meta_channel.encrypt_secret(token)
        whatsapp_token_links.store_token(tenant, link_id, encrypted)
        app_id = str(claim.get("app_id") or "").strip()
        waba_id = str(claim.get("waba_id") or "").strip()
        phone_number_id = str(claim.get("phone_number_id") or "").strip()
        if app_id and waba_id and phone_number_id:
            status = meta_channel.save_byo_binding(
                tenant,
                app_id=app_id,
                waba_id=waba_id,
                phone_number_id=phone_number_id,
                access_token=token,
            )
            whatsapp_token_links.consume_pending(tenant)
            return {
                "ok": True,
                "bound": bool(status.get("connected")),
                "phone_number_id": status.get("phone_number_id"),
                "waba_id": status.get("waba_id"),
                "message": "WhatsApp access token saved and the phone number is bound.",
            }
        return {
            "ok": True,
            "bound": False,
            "message": "WhatsApp access token saved. Ask your agent to bind the phone number now.",
        }
    except HTTPException:
        whatsapp_token_links.release(tenant, link_id)
        raise
    except Exception as exc:  # noqa: BLE001 - never echo a token or SQL in the error
        log.warning("[mcp] token link submit failed: %s", type(exc).__name__)
        whatsapp_token_links.release(tenant, link_id)
        raise HTTPException(503, "The WhatsApp access token could not be saved.") from None


__all__ = [
    "ENDPOINT_PATH",
    "MCP_ROUTE",
    "McpEndpoint",
    "complete_whatsapp_token_link",
    "create_agent_token",
    "list_agent_tokens",
    "mcp_lifespan",
    "revoke_agent_token",
    "router",
]

"""Public web chat endpoints + the dashboard console's site endpoint.

Public (no login, origin-checked against the site allow-list):

``POST /api/webchat/message``  accept one visitor message, answer via the
                              shared gate/reply path, stream the reply
``GET  /api/webchat/stream``   server-sent events for one visitor session
``GET  /api/webchat/config``   public widget branding for one site key

Owner-only:

``GET  /api/webchat/site``     site key, allow-list and embed snippet

Nothing in a public response names a tenant, a tenant count or an internal
error: unknown keys are a plain 404, rate limits a plain 429, and unexpected
failures a plain 503.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, AsyncGenerator, Mapping

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from src import meta_runtime, webchat
from src.channels.webchat import ADAPTER
from src.tenant_scope import TenantResolutionError, _sub_from_request, resolve_tenant_strict

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/webchat", tags=["webchat"])


class Attachment(BaseModel):
    kind: str = Field(pattern="^(image|audio|video|document|sticker)$")
    mime_type: str | None = Field(default=None, max_length=120)
    caption: str | None = Field(default=None, max_length=2000)
    provider_id: str | None = Field(default=None, max_length=512)
    url: str | None = Field(default=None, max_length=512)


class Visitor(BaseModel):
    name: str | None = Field(default=None, max_length=200)


class InboundMessage(BaseModel):
    site_key: str = Field(min_length=1, max_length=64)
    session_id: str = Field(min_length=16, max_length=64)
    message_id: str = Field(min_length=8, max_length=128)
    text: str | None = Field(default=None, max_length=8192)
    attachment: Attachment | None = None
    visitor: Visitor | None = None
    occurred_at: str | None = Field(default=None, max_length=64)


def _checked_site(request: Request, site_key: str) -> webchat.SiteConfig:
    """Resolve a site and verify the request origin against its allow-list."""
    site = webchat.site_by_key(site_key)
    origin = webchat.request_origin(request.headers)
    if site is None:
        raise HTTPException(status_code=404, detail="unknown site")
    if not webchat.origin_allowed(site, origin):
        raise HTTPException(status_code=403, detail="origin not allowed")
    return site


@router.get("/config")
def public_config(request: Request, site_key: str):
    """Branding the widget may display; never a tenant id."""
    site = _checked_site(request, site_key)
    return site.public_payload()


@router.post("/message")
async def inbound_message(request: Request, body: InboundMessage):
    """Accept one visitor message and run the shared inbound -> gate -> reply path."""
    site = _checked_site(request, body.site_key)
    if not webchat.valid_session_id(body.session_id) or not webchat.valid_message_id(
        body.message_id
    ):
        raise HTTPException(status_code=422, detail="invalid message")
    text = (body.text or "").strip()
    if len(text) > webchat.max_message_chars():
        raise HTTPException(status_code=413, detail="message too large")
    if not text and body.attachment is None:
        raise HTTPException(status_code=422, detail="empty message")

    session_key = f"session:{site.site_key}:{body.session_id}"
    ip_key = f"ip:{webchat.client_ip(request)}"
    if not webchat.rate_limit_ok(session_key, limit=webchat.session_rate_limit()):
        raise HTTPException(status_code=429, detail="too many messages")
    if not webchat.rate_limit_ok(ip_key, limit=webchat.ip_rate_limit()):
        raise HTTPException(status_code=429, detail="too many messages")

    try:
        tenant_id = await run_in_threadpool(webchat.tenant_for_site, site)
    except Exception:
        tenant_id = None
    if not tenant_id:
        raise HTTPException(status_code=503, detail="webchat unavailable")

    payload = body.model_dump(exclude_none=True)
    parsed = ADAPTER.parse(payload, tenant_id=tenant_id)
    if not parsed.events:
        raise HTTPException(status_code=422, detail="invalid message")
    event = parsed.events[0]
    try:
        outcomes = await meta_runtime.process_events(tenant_id, list(parsed.events))
    except Exception as exc:  # noqa: BLE001 - never leak internals to the browser
        log.warning("webchat inbound failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="webchat unavailable") from None
    outcome = outcomes[0] if outcomes else None
    if outcome is None:  # pragma: no cover - process_events always returns one row
        raise HTTPException(status_code=503, detail="webchat unavailable")

    conversation = meta_runtime.conversation_for(event.sender, channel="webchat")
    handoff = outcome.action == "human_inbox"
    if handoff:
        await run_in_threadpool(
            webchat.deliver_blocked,
            tenant_id,
            conversation,
            event.event_id,
            outcome.reason,
        )
    response = {
        "ok": True,
        "duplicate": outcome.reason == "already_recorded",
        "ai_replied": outcome.action == "ai_replied",
        "handoff": handoff,
    }
    if handoff:
        # `retryable` means the same message can be sent again (a slow local
        # model or a briefly unreachable provider), not that the conversation
        # is dead. Only the boolean crosses the wire: the internal reason code
        # stays in the inbox/audit trail, and no tenant or provider detail is
        # ever returned to the browser.
        response["retryable"] = outcome.retryable
    return response


def _stream_payload(event: Mapping[str, Any]) -> str:
    data = {
        "type": "message",
        "sender": event.get("sender"),
        "text": event.get("text"),
        "status": event.get("status"),
        "created_at": event.get("created_at"),
    }
    return f"id: {event['id']}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _stream(
    conversation: str, since: int | None
) -> AsyncGenerator[str, None]:
    yield ": connected\n\n"
    async for event in webchat.BROKER.subscribe(conversation, since=since):
        if event.get("type") == "heartbeat":
            yield ": heartbeat\n\n"
            continue
        yield _stream_payload(event)


@router.get("/stream")
async def stream(request: Request, site_key: str, session_id: str, since: int | None = None):
    """Server-sent events with the visitor's replies (site + session scoped)."""
    _checked_site(request, site_key)
    if not webchat.valid_session_id(session_id):
        raise HTTPException(status_code=422, detail="invalid session")
    last_event_id = request.headers.get("last-event-id", "").strip()
    if last_event_id.isdigit():
        since = max(int(last_event_id), since or 0)
    conversation = webchat.conversation_id(site_key, session_id)
    origin = webchat.request_origin(request.headers) or ""
    headers = {
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    if origin and webchat.any_origin_allowed(origin):
        headers["Access-Control-Allow-Origin"] = origin
    return StreamingResponse(
        _stream(conversation, since),
        media_type="text/event-stream",
        headers=headers,
    )


@router.get("/site")
def site_settings(request: Request) -> dict[str, Any]:
    """Owner view: the key and allow-list the console embeds, plus a snippet."""
    try:
        tenant_id = resolve_tenant_strict(request)
    except TenantResolutionError as exc:
        raise HTTPException(
            status_code=503 if exc.kind == "infra" else 403, detail="tenant unavailable"
        ) from exc
    if _sub_from_request(request) is None:
        raise HTTPException(status_code=401, detail="authenticated owner required")
    site = webchat.site_for_tenant(tenant_id) or webchat.default_site()
    if site is None:
        raise HTTPException(status_code=404, detail="no site configured")
    # The widget and the demo page are served by the dashboard, not by the API
    # (the browser reaches the API through the same-origin /api rewrite).
    base = (
        webchat.request_origin(request.headers)
        or os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
        or str(request.base_url).rstrip("/")
    )
    return {
        "site_key": site.site_key,
        "display_name": site.display_name,
        "greeting": site.greeting,
        "allowed_origins": list(site.allowed_origins),
        "max_message_chars": webchat.max_message_chars(),
        "embed_snippet": webchat.embed_snippet(site, base_url=base),
        "demo_path": "/webchat-demo.html",
        "stream_path": "/api/webchat/stream",
        "message_path": "/api/webchat/message",
    }


class WebchatCorsMiddleware:
    """Dynamic CORS for embed sites.

    The app-wide CORS list is static, but an embed site is configured per
    deployment. Preflight requests are answered here so a widget on an
    allow-listed origin can reach the API, and disallowed origins get no CORS
    grant (the route then answers 403 on its own origin check).
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not str(scope.get("path", "")).startswith(
            "/api/webchat/"
        ):
            await self.app(scope, receive, send)
            return
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        origin = webchat.normalize_origin(headers.get("origin"))
        allowed = webchat.any_origin_allowed(origin)
        if scope.get("method") == "OPTIONS":
            response_headers = [
                (b"access-control-allow-methods", b"GET, POST, OPTIONS"),
                (b"access-control-allow-headers", b"content-type, last-event-id"),
                (b"access-control-max-age", b"600"),
                (b"vary", b"origin"),
            ]
            if allowed and origin:
                response_headers.append((b"access-control-allow-origin", origin.encode("latin-1")))
            await send(
                {
                    "type": "http.response.start",
                    "status": 204 if allowed else 403,
                    "headers": response_headers,
                }
            )
            await send({"type": "http.response.body", "body": b""})
            return
        if not allowed or not origin:
            await self.app(scope, receive, send)
            return

        async def send_with_cors(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                message = dict(message)
                response_headers = list(message.get("headers", []))
                response_headers.append(
                    (b"access-control-allow-origin", origin.encode("latin-1"))
                )
                response_headers.append((b"vary", b"origin"))
                message["headers"] = response_headers
            await send(message)

        await self.app(scope, receive, send_with_cors)


__all__ = ["router", "WebchatCorsMiddleware"]

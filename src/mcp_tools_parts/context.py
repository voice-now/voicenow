"""MCP call context, refusal/guard machinery and the server instance.

Imported by :mod:`src.mcp_tools`; see the package docstring of
:mod:`src.mcp_tools_parts` for the split layout.
"""
from __future__ import annotations

import functools
import json
import logging
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable

from starlette.concurrency import run_in_threadpool

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from fastapi import HTTPException

from src import agent_tokens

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

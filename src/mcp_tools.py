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

Split layout (``src/mcp_tools_parts/``), imported in this order:

  context      call context, refusal/guard machinery and the MCP server
  data         SQL helpers (timestamps, tenant row, draft promotion, token)
  read_tools   webhook settings, channel status and conversations
  write_tools  WhatsApp binding, token link and flow publish
  scopes       the tool-to-scope table and the public-origin helper

This module is a monkeypatch seam: tests and route code patch ``_tenant_row``,
``_promote_draft``, ``_channel_timestamps`` and ``build_tenant_system_prompt``
on this path.  The parts are ordinary modules; this module imports them in
registration order and re-exports every name.  A call site that must honour a
patch made here reads the name from this module at call time
(``import src.mcp_tools as _facade``), which keeps the seams working while the
code itself lives in a real module.
"""

from __future__ import annotations

# Imported in registration order: each module adds its tools to the shared
# ``mcp`` server at import time, so tool order is the order below.
from src.mcp_tools_parts.context import (  # noqa: F401 - re-exported namespace
    Any,
    Callable,
    CallContext,
    ContextVar,
    HTTPException,
    MCPServer,
    Refusal,
    SERVER_INSTRUCTIONS,
    SERVER_NAME,
    ToolError,
    _CALL,
    _guarded,
    _json,
    _scope_error,
    agent_tokens,
    bind_call,
    current_call,
    dataclass,
    functools,
    json,
    log,
    logging,
    mcp,
    reset_call,
    run_in_threadpool,
)
from src.mcp_tools_parts.data import (  # noqa: F401 - re-exported namespace
    _channel_timestamps,
    _preview,
    _promote_draft,
    _stored_token,
    _tenant_row,
    meta_channel,
    whatsapp_token_links,
)
from src.mcp_tools_parts.read_tools import (  # noqa: F401 - re-exported namespace
    channel_status,
    classify_lead_intent,
    inbox_wa,
    lead_triage,
    list_conversations,
    meta_webhook_tokens,
    webhook_settings,
)
from src.mcp_tools_parts.write_tools import (  # noqa: F401 - re-exported namespace
    bind_whatsapp,
    publish_flow,
    set_lead_tag,
    token_link,
)
from src.mcp_tools_parts.scopes import (  # noqa: F401 - re-exported namespace
    TOOL_SCOPES,
    os,
    public_origin,
)
from src.prompts.compose import build_tenant_system_prompt  # noqa: F401 - re-exported namespace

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

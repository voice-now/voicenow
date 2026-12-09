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

Split layout (``src/mcp_tools_parts/``), loaded in this order by
``src/_source_parts.py``:

  context      call context, refusal/guard machinery and the MCP server
  data         SQL helpers (timestamps, tenant row, draft promotion, token)
  read_tools   webhook settings, channel status and conversations
  write_tools  WhatsApp binding, token link and flow publish
  scopes       the tool-to-scope table and the public-origin helper

This module is a monkeypatch seam: tests and route code patch ``_tenant_row``,
``_promote_draft``, ``_channel_timestamps`` and ``build_tenant_system_prompt``
on this path. The parts are executed into this module's namespace, not imported
as submodules, so every call site keeps reading the patched name,
``from src.mcp_tools import ...``, the tool registration order and ``dir()``
stay unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "mcp_tools_parts",
    (
        "context",
        "data",
        "read_tools",
        "write_tools",
        "scopes",
    ),
)

del load_parts

# Explicit self-imports keep the facade statically checkable: these names are
# executed into this namespace by ``load_parts`` above.
from src.mcp_tools import (  # noqa: E402
    CallContext as CallContext,
    Refusal as Refusal,
    SERVER_INSTRUCTIONS as SERVER_INSTRUCTIONS,
    SERVER_NAME as SERVER_NAME,
    TOOL_SCOPES as TOOL_SCOPES,
    bind_call as bind_call,
    current_call as current_call,
    mcp as mcp,
    public_origin as public_origin,
    reset_call as reset_call,
)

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

"""MCP scope table and the public-origin helper.

Imported by :mod:`src.mcp_tools`; see the package docstring of
:mod:`src.mcp_tools_parts` for the split layout.
"""
from __future__ import annotations

import os
from typing import Any


TOOL_SCOPES: dict[str, str] = {
    "voicenow_webhook_settings": "read",
    "voicenow_channel_status": "read",
    "voicenow_list_conversations": "read",
    "voicenow_classify_lead_intent": "read",
    "voicenow_bind_whatsapp": "channels:write",
    "voicenow_token_link": "channels:write",
    "voicenow_set_lead_tag": "channels:write",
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

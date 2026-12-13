"""MCP data helpers (SQL through the shared transport; no token material returned).

Imported by :mod:`src.mcp_tools`; see the package docstring of
:mod:`src.mcp_tools_parts` for the split layout.
"""
from __future__ import annotations

import json
from typing import Any

from src import meta_channel, whatsapp_token_links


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

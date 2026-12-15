"""MCP read tools: webhook settings, channel status and conversations.

Imported by :mod:`src.mcp_tools`; see the package docstring of
:mod:`src.mcp_tools_parts` for the split layout.
"""
from __future__ import annotations

from typing import Any

import src.mcp_tools as _facade  # late-bound patch seam
from src import inbox_wa, lead_triage, meta_channel, meta_webhook_tokens
from src.mcp_tools_parts.context import Refusal, _guarded, _json, current_call, mcp
from src.mcp_tools_parts.data import _preview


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
    connected = bool(status.get("connected"))
    verified = bool(status.get("verified"))
    provider_ready = verified and bool(status.get("credentials_ready"))
    try:
        channels = inbox_wa.channel_statuses(tenant)
    except Exception:  # noqa: BLE001 - the WhatsApp vault answer still stands
        channels = []
    stamps = _facade._channel_timestamps(tenant)
    whatsapp = {
        "channel": "whatsapp",
        "bound": connected,
        "verified": verified,
        "phone_number_id": status.get("phone_number_id"),
        "waba_id": status.get("waba_id"),
        "app_id": status.get("app_id"),
        "mode": status.get("mode"),
        "provider_ready": provider_ready,
        "readiness": status.get("readiness")
        or (
            "ready"
            if provider_ready
            else "verification_required"
            if connected
            else "channel_unbound"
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
            "provider_ready": provider_ready,
            "readiness": whatsapp["readiness"],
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
        "List the most recent conversations with channel, state, assignee, "
        "last message time and the optional Sales Lite lead tag. Bodies are "
        "reduced to a short preview. Pass lead_tag to see only hot, warm, "
        "not_interested or qualified conversations. Read-only and bounded "
        "(default 20, maximum 50)."
    ),
    structured_output=False,
)
@_guarded("voicenow_list_conversations", "read")
def list_conversations(limit: int = 20, channel: str = "", lead_tag: str = "") -> str:
    tenant = current_call().identity.tenant_id
    size = max(1, min(int(limit or 20), 50))
    wanted = (channel or "").strip() or None
    try:
        wanted_tag = lead_triage.normalize_lead_tag(lead_tag)
    except ValueError:
        raise Refusal(
            "lead_tag must be hot, warm, not_interested, qualified or empty."
        ) from None
    filters: dict[str, Any] = {}
    if wanted_tag:
        filters["lead_tag"] = wanted_tag
    data = inbox_wa.list_threads(tenant, limit=size, channel=wanted, **filters)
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
                "lead_tag": row.get("lead_tag"),
                "lead_context": row.get("lead_context") or {},
            }
        )
    return _json({"items": items, "complete": bool(data.get("complete", True)), "limit": size})


@mcp.tool(
    name="voicenow_classify_lead_intent",
    description=(
        "Classify one inbound conversation message into a Sales Lite lead tag "
        "(hot, warm, not_interested) and extract the goal, message volume, site "
        "scale and Meta readiness. Reads the first customer message when text "
        "is omitted. Read-only: it never writes the tag."
    ),
    structured_output=False,
)
@_guarded("voicenow_classify_lead_intent", "read")
def classify_lead_intent(conversation_id: str, text: str = "", channel: str = "") -> str:
    tenant = current_call().identity.tenant_id
    conversation = str(conversation_id or "").strip()
    if not conversation:
        raise Refusal("conversation_id is required.")
    wanted_channel = (channel or "").strip() or inbox_wa.CHANNEL
    supplied = str(text or "").strip()
    body = supplied or (
        inbox_wa.first_inbound_text(tenant, conversation, channel=wanted_channel) or ""
    )
    classified = lead_triage.classify_lead_intent(body)
    return _json(
        {
            "conversation_id": conversation,
            "channel": wanted_channel,
            "lead_tag": classified.get("lead_tag"),
            "lead_context": classified.get("lead_context") or {},
            "text_source": "argument" if supplied else "first_inbound",
        }
    )

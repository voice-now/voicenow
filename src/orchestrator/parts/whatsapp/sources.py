"""Default data sources (DB/Graph) — every one of them is injectable in tests.

Imported by ``src.orchestrator.whatsapp``; see the package docstring of
``src.orchestrator.parts.whatsapp``.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from typing import Any

from src.contracts.d24 import ChannelInboundEvent, MediaRef
from src.providers.base import AgentReply, AudioClip

from src.orchestrator.parts.whatsapp.contracts import TenantProfile
from src.orchestrator.parts.whatsapp.settings import FLOW_TURNS, _TENANT_UUID, log


# ---------------------------------------------------------------------------
# Default data sources (DB/Graph) — every one of them is injectable in tests
# ---------------------------------------------------------------------------


def load_profile(tenant_id: str) -> TenantProfile:
    """Tenant profile from the DB. An unreadable snapshot raises (caller: handoff)."""
    from src.control_plane import db

    tid = str(tenant_id or "").strip()
    if not _TENANT_UUID.match(tid):
        raise LookupError("tenant not found")
    text = db.psql(
        "SELECT coalesce(to_jsonb(t)::text,'null') FROM ("
        "SELECT name, vertical, agent_config FROM public.tenants "
        f"WHERE id='{tid}' LIMIT 1) t",
        tuples_only=True,
    ).strip()
    if not text or text == "null":
        raise LookupError("tenant not found")
    row = json.loads(text)
    if not isinstance(row, dict):
        raise LookupError("tenant snapshot is not an object")
    config = row.get("agent_config")
    config = config if isinstance(config, dict) else {}
    return TenantProfile(
        tenant_id=tid,
        name=str(row.get("name") or "").strip(),
        vertical=str(row.get("vertical") or "").strip(),
        agent_config=config,
        voice_id=str(config.get("voice_id") or "").strip(),
    )


def read_history(
    tenant_id: str, conversation: str, *, channel: str = "whatsapp"
) -> tuple[list[Mapping[str, Any]], int]:
    """Human Inbox messages (old → new) plus the thread generation. Unreadable = empty history."""
    from src import inbox_wa

    try:
        rows = inbox_wa.list_messages(
            tenant_id, conversation, limit=FLOW_TURNS, channel=channel
        ).get("items") or []
    except Exception as exc:
        log.warning("chat history unavailable (%s)", type(exc).__name__)
        rows = []
    try:
        generation = int(
            (inbox_wa.thread(tenant_id, conversation, channel=channel) or {}).get("generation") or 0
        )
    except Exception:
        generation = 0
    return list(rows), generation


async def fetch_media(tenant_id: str, media: MediaRef) -> AudioClip:
    """Download an inbound voice note through the WhatsApp adapter (this tenant's binding only)."""
    from src.channels.whatsapp_meta import ADAPTER
    from src.meta_channel import binding_for_tenant

    if not media.provider_id:
        raise LookupError("media has no provider id")
    binding = await asyncio.to_thread(binding_for_tenant, tenant_id)
    if not binding:
        raise LookupError("WhatsApp binding is not available")
    data, mime = await ADAPTER.download_media(binding, media.provider_id)
    return AudioClip(data=data, mime=media.mime_type or mime)


async def execute_tool(name: str, args: dict[str, Any]) -> Mapping[str, Any]:
    from src.tools import TOOL_DISPATCH

    return await TOOL_DISPATCH[name](args)


def booking_lookup(tenant_id: str, conversation: str, event: ChannelInboundEvent) -> AgentReply | None:
    """An existing reservation/booking offer (only when the tenant enables it)."""
    from src.booking_inbox import booking_reply

    return booking_reply(tenant_id, conversation, event)

"""Inbox routes — /status and /capabilities.

Imported by :mod:`src.unified_server_inbox_routes`; see the package docstring of
:mod:`src.routes.inbox` for the split layout.
"""
from __future__ import annotations

import os

from fastapi import Request

import src.unified_server_inbox_routes as _facade  # late-bound patch seam
from src import inbox_wa
from src.channels import gate
from src.channels.registry import channel_catalog

from src.routes.inbox.common import router


# ---------------------------------------------------------------------------
# Status & kapabilitas
# ---------------------------------------------------------------------------


@router.get("/status")
def inbox_status(request: Request):
    """Tenant access and readiness for the *bound* channels.

    The open-source core has no WhatsApp/AI Inbox consent gate or record;
    access depends only on the tenant state and the bound channel.
    ``channel_unbound`` therefore only appears when no first-class channel is
    available at all.
    """
    tenant = _facade._tenant(request)
    _facade._owner(request)
    from src.control_plane import inbox_entitlement

    try:
        access = inbox_entitlement.entitlement(tenant_id=tenant)
        # Neutral keys: a self-hosted install has access or it does not, and it
        # sells no tiers, so no plan name or plan code is part of the response.
        access_state = {"entitled": bool(access["entitled"])}
    except Exception:  # noqa: BLE001
        access_state = {"entitled": False}
    entitled = bool(access_state["entitled"])
    channel_ready, channel_reason, _ = inbox_wa.readiness_any(tenant)
    reason = (
        "ready"
        if entitled and channel_ready
        else "not_entitled"
        if not entitled
        else channel_reason
    )
    return {
        "tenant_id": tenant,
        **access_state,
        "channel_ready": channel_ready,
        "channel_reason": channel_reason,
        "channels": inbox_wa.channel_statuses(tenant),
        "reason": reason,
        "activation_allowed": bool(entitled and channel_ready),
    }


@router.get("/capabilities")
def capabilities(request: Request):
    """Channel-agnostic readiness + the channel catalogue (UI "Integrations")."""
    tenant = _facade._tenant(request)
    ready, reason, bound_channels = inbox_wa.readiness_any(tenant)
    statuses = {row["channel"]: row for row in inbox_wa.channel_statuses(tenant)}
    catalog = channel_catalog()
    for row in catalog:
        status = statuses.get(str(row.get("kind")))
        row["bound"] = bool(status and status["ready"])
        row["readiness"] = (status or {}).get("reason", "not_a_first_class_channel")
    return {
        "ready": ready,
        "reason": reason,
        **(_runtime_health(bound_channels)),
        "identity_configured": ready,
        "identity_mode": (
            "official"
            if any(channel in bound_channels for channel in ("whatsapp", "messenger", "instagram"))
            else "first_party"
        ),
        "media_policy": "handoff",
        "media_extraction": False,
        "history_complete": True,
        "can_change_mode": ready,
        "can_reconcile": False,
        "channels": catalog,
        "channel_statuses": inbox_wa.channel_statuses(tenant),
        "bound_channels": list(bound_channels),
        "first_class_channels": list(inbox_wa.FIRST_CLASS_CHANNELS),
        "calling": {
            "enabled": bool(os.environ.get("META_CALLING_ENABLED") == "1"),
            "proven": False,
            "note": "Calling API Meta butuh messaging limit >= TIER_2000",
        },
        "concurrency": gate.global_concurrency_pressure(),
    }


def _runtime_health(bound_channels: tuple[str, ...] = ()) -> dict:
    """Transport health for the bound channel(s); never claims an unbound one."""
    whatsapp = "whatsapp" in bound_channels
    messenger = "messenger" in bound_channels
    instagram = "instagram" in bound_channels
    return {
        "whatsapp_status": "connected" if whatsapp else "unbound",
        "messenger_status": "connected" if messenger else "unbound",
        "instagram_status": "connected" if instagram else "unbound",
        "listener_status": "official" if whatsapp else "first_party",
        "listener_seen_at": None,
    }

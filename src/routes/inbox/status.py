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
from src.control_plane import ai_inbox_consent

from src.routes.inbox.common import router


# ---------------------------------------------------------------------------
# Status & kapabilitas
# ---------------------------------------------------------------------------


@router.get("/status")
def inbox_status(request: Request):
    """Tenant access + consent for the *bound* channels.

    A web-chat-only install has no WhatsApp account to link, so the stored
    WhatsApp-link consent is not a precondition. ``channel_unbound`` therefore
    only appears when no first-class channel is available at all.
    """
    owner = _facade._owner(request)
    tenant = _facade._tenant(request)
    actor = getattr(request.state, "team_actor", None)
    if actor and actor.role == "staff":
        from src.postgrest import tenant_owner as _tenant_owner

        owner = _tenant_owner(tenant)
    from src.control_plane import inbox_entitlement

    try:
        access = inbox_entitlement.entitlement(tenant_id=tenant)
        # Neutral keys: a self-hosted install has access or it does not, and it
        # sells no tiers, so no plan name or plan code is part of the response.
        access_state = {"entitled": bool(access["entitled"])}
    except Exception:  # noqa: BLE001
        access_state = {"entitled": False}
    try:
        accepted, revision = ai_inbox_consent.snapshot(tenant_id=tenant, owner_id=owner)
        consent_state = {"consent_accepted": bool(accepted), "consent_revision": revision}
    except ai_inbox_consent.ConsentUnavailable:
        consent_state = {"consent_accepted": False, "consent_revision": None}
    entitled = bool(access_state["entitled"])
    channel_ready, channel_reason, ready_channels = inbox_wa.readiness_any(tenant)
    whatsapp_bound = "whatsapp" in ready_channels
    try:
        authorized = (
            ai_inbox_consent.activation_allowed(tenant_id=tenant, owner_id=owner)
            if whatsapp_bound
            else True
        )
    except ai_inbox_consent.ConsentUnavailable:
        authorized = not whatsapp_bound
    reason = (
        "ready"
        if entitled and authorized and channel_ready
        else "not_entitled"
        if not entitled
        else "consent_unverified"
        if not authorized
        else channel_reason
    )
    return {
        "tenant_id": tenant,
        **access_state,
        **consent_state,
        "channel_ready": channel_ready,
        "channel_reason": channel_reason,
        "channels": inbox_wa.channel_statuses(tenant),
        "reason": reason,
        "activation_allowed": bool(entitled and authorized and channel_ready),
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
        "identity_mode": "official" if "whatsapp" in bound_channels else "first_party",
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
    return {
        "whatsapp_status": "connected" if whatsapp else "unbound",
        "listener_status": "official" if whatsapp else "first_party",
        "listener_seen_at": None,
    }

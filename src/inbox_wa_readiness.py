"""Channel readiness and linked-ticket lookup (dulu di :mod:`src.inbox_wa`)."""

from __future__ import annotations

from typing import Any

import src.inbox_wa as _pkg  # late-bound: callers patch these names on the package

from src.inbox_wa_schema import CHANNEL


def readiness(tenant_id: str, *, channel: str = CHANNEL) -> tuple[bool, str]:
    """Siap tidaknya Human Inbox tenant: binding resmi + kredensial terenkripsi."""
    if channel == "webchat":
        try:
            from src import webchat

            return webchat.channel_ready(tenant_id)
        except Exception:  # noqa: BLE001 — status dibaca UI, jangan 500
            return False, "store_unavailable"
    if channel in ("messenger", "instagram"):
        try:
            from src import meta_social_channel
            from src.meta_channel import credential_storage_ready

            if not credential_storage_ready():
                return False, "credential_storage_unavailable"
            if meta_social_channel.binding_for_tenant(tenant_id, channel) is None:
                return False, "channel_unbound"
            status = meta_social_channel.public_status(tenant_id, channel)
            if not bool(status.get("verified")):
                return False, "verification_required"
            return True, "ready"
        except Exception:  # noqa: BLE001 — status dibaca UI, jangan 500
            return False, "store_unavailable"
    if channel != CHANNEL:
        # The remaining catalogue entries are advertised as coming soon and
        # cannot store or deliver messages yet.
        return False, "channel_inactive"
    try:
        from src.meta_channel import binding_for_tenant, credential_storage_ready, public_status

        if not credential_storage_ready():
            return False, "credential_storage_unavailable"
        if binding_for_tenant(tenant_id) is None:
            return False, "channel_unbound"
        if not bool(public_status(tenant_id).get("verified")):
            return False, "verification_required"
        return True, "ready"
    except Exception:  # noqa: BLE001 — status dibaca UI, jangan 500
        return False, "store_unavailable"


FIRST_CLASS_CHANNELS: tuple[str, ...] = ("webchat", "whatsapp", "messenger", "instagram")
"""Channels an install can use without a third-party gate. Web chat leads."""


def readiness_any(tenant_id: str) -> tuple[bool, str, tuple[str, ...]]:
    """Readiness for a channel-agnostic Inbox.

    The first-class channel that is bound makes the Inbox usable. A store
    failure still surfaces as a failure (never a false "ready").
    """
    ready_channels: list[str] = []
    failures: list[tuple[str, str]] = []
    for channel in FIRST_CLASS_CHANNELS:
        ready, reason = _pkg.readiness(tenant_id, channel=channel)
        if ready:
            ready_channels.append(channel)
        else:
            failures.append((channel, reason))
    if ready_channels:
        return True, "ready", tuple(ready_channels)
    for _channel, reason in failures:
        if reason in ("store_unavailable", "credential_storage_unavailable"):
            return False, reason, ()
    return False, "channel_unbound", ()


def channel_statuses(tenant_id: str) -> list[dict[str, Any]]:
    """Per-channel readiness for the Inbox filter bar (active channels only)."""
    labels = {
        "webchat": "Web chat",
        "whatsapp": "WhatsApp",
        "messenger": "Messenger",
        "instagram": "Instagram DM",
    }
    rows: list[dict[str, Any]] = []
    for channel in FIRST_CLASS_CHANNELS:
        ready, reason = _pkg.readiness(tenant_id, channel=channel)
        rows.append(
            {
                "channel": channel,
                "label": labels[channel],
                "ready": ready,
                "reason": reason,
            }
        )
    return rows


def linked_ticket(tenant_id: str, conversation: str) -> int | None:
    """Ticket id linked to this conversation, or ``None`` when there is no link.

    Chat-captured requests live in the install's local ticket store (the same
    store ``/api/tickets`` reads). The lookup is best-effort: a deployment
    without that store simply reports no linked request.
    """
    value = str(conversation or "").strip()
    if not value:
        return None
    try:
        from src.storage import _conn

        with _conn() as conn:
            row = conn.execute(
                """SELECT l.ticket_id FROM inbox_ticket_links l
                   WHERE l.tenant_id=? AND l.conversation_id=?
                   ORDER BY l.ticket_id DESC LIMIT 1""",
                (str(tenant_id), value),
            ).fetchone()
        return int(row[0]) if row else None
    except Exception:  # noqa: BLE001 — the context column degrades to "no link"
        return None

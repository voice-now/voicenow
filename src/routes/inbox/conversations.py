"""Inbox routes — conversation list and message history.

Imported by :mod:`src.unified_server_inbox_routes`; see the package docstring of
:mod:`src.routes.inbox` for the split layout.
"""
from __future__ import annotations

from typing import Any, Mapping

from fastapi import HTTPException, Request

import src.unified_server_inbox_routes as _facade  # late-bound patch seam
from src import inbox_lifecycle as lifecycle
from src import inbox_wa
from src.contracts.d24 import normalize_handoff_reason
from src.provider_errors import sanitize_provider_error

from src.routes.inbox.common import _channel, router


# ---------------------------------------------------------------------------
# Percakapan
# ---------------------------------------------------------------------------


def _contact_title(row: Mapping[str, Any], channel: str) -> str:
    """Readable contact label without inventing a customer name."""
    display = str(row.get("display_name") or "").strip()
    if display:
        return display
    conversation = str(row.get("conversation_id") or "")
    if channel == "webchat":
        suffix = conversation.rsplit(":", 1)[-1][-6:] or conversation[-6:]
        return f"Web visitor {suffix}"
    if channel in ("messenger", "instagram"):
        peer = conversation.rsplit(":", 1)[-1] if ":" in conversation else conversation
        label = "Messenger user" if channel == "messenger" else "Instagram user"
        return f"{label} {peer[-6:]}"
    return conversation


def _conversation_item(
    row: Mapping[str, Any],
    *,
    channel: str,
    directory: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    assignee_id = str(row.get("assignee_id") or "").strip()
    assignee = directory.get(assignee_id) if assignee_id else None
    handoff_reason = normalize_handoff_reason(row.get("handoff_reason"))
    state = lifecycle.derive_state(
        mode=row.get("mode"),
        handoff_reason=row.get("handoff_reason"),
        assignee_id=assignee_id or None,
        closed_at=row.get("closed_at"),
        stored=row.get("state"),
    )
    waiting_since = row.get("waiting_since") or row.get("last_inbound_at") or row.get("last_message_at")
    return {
        "conversation_id": row["conversation_id"],
        "channel": channel,
        "mode": "ai" if state == lifecycle.STATE_AI_HANDLING else "human",
        "state": state,
        "generation": row["generation"],
        "title": _contact_title(row, channel),
        "key_kind": "number" if str(row["conversation_id"]).isdigit() else "name",
        "assignee": assignee,
        "handoff_reason": handoff_reason,
        "handoff_category": lifecycle.handoff_category(handoff_reason) if handoff_reason else None,
        "waiting_since": waiting_since,
        "handoff": (
            {
                "reason": handoff_reason,
                "category": lifecycle.handoff_category(handoff_reason),
                "created_at": row.get("last_handoff_at") or row.get("last_message_at"),
            }
            if handoff_reason
            else None
        ),
        # Sales Lite: optional qualification tag + the evidence behind it.
        "lead_tag": row.get("lead_tag"),
        "lead_context": row.get("lead_context") or {},
        "ai_disabled": bool(row.get("ai_disabled")),
        "opt_out": bool(row.get("opted_out")),
        "ambiguous": False,
        "last_message": row.get("last_message"),
        "last_message_at": row.get("last_message_at"),
        "last_sender": row.get("last_sender"),
        "updated_at": row.get("last_message_at"),
    }


@router.get("/conversations")
def conversations(request: Request, channel: str | None = None):
    """Every conversation across every bound channel, newest first."""
    tenant = _facade._tenant_scope(request)
    kind = _channel(channel)
    _facade._inbox_ready(tenant, kind)
    try:
        data = inbox_wa.list_threads(tenant, channel=kind)
    except inbox_wa.InboxStoreUnavailable:
        raise HTTPException(status_code=503, detail="inbox unavailable") from None
    try:
        directory = inbox_wa.staff_directory(tenant)
    except inbox_wa.InboxStoreUnavailable:
        # The conversation list is still valid; the owner column degrades to
        # "unassigned" instead of taking the whole Inbox down.
        directory = {}
    items = [
        _conversation_item(
            row, channel=str(row.get("channel") or kind or inbox_wa.CHANNEL), directory=directory
        )
        for row in data["items"]
    ]
    return {
        "items": items,
        "complete": data["complete"],
        "channels": inbox_wa.channel_statuses(tenant),
    }


@router.get("/messages")
def messages(
    request: Request,
    conversation_id: str,
    include_team: str = "",
    channel: str | None = None,
):
    tenant = _facade._tenant_scope(request)
    kind = _channel(channel)
    if kind is None:
        try:
            found = inbox_wa.thread_any(tenant, conversation_id)
        except inbox_wa.InboxStoreUnavailable:
            raise HTTPException(status_code=503, detail="inbox unavailable") from None
        if not found:
            raise HTTPException(status_code=404, detail="conversation not found")
        kind = str(found.get("channel") or inbox_wa.CHANNEL)
    _facade._inbox_ready(tenant, kind)
    try:
        data = inbox_wa.list_messages(tenant, conversation_id, channel=kind)
    except inbox_wa.InboxStoreUnavailable:
        raise HTTPException(status_code=503, detail="inbox unavailable") from None
    rows = sorted(data["items"], key=lambda row: str(row.get("created_at") or ""), reverse=True)
    items = []
    for row in rows:
        if row.get("sender") == "system" and not (row.get("body") or "").strip():
            # State-only audit rows are not customer or staff messages.
            continue
        inbound = row.get("direction") == "inbound"
        sender = row.get("sender")
        items.append(
            {
                "message_id": ("in:" if inbound else "out:") + str(row.get("id")),
                "content": row.get("body") or "",
                "created_at": row.get("created_at"),
                "direction": "incoming" if inbound else "outgoing",
                "sender": "customer" if inbound else ("human" if sender == "staff" else sender),
                "kind": "message",
                "dispatch_status": None if inbound else row.get("status"),
                "provider_message_id": row.get("provider_message_id"),
                "provider_error": None
                if inbound
                else sanitize_provider_error(row.get("provider_error")),
                "provider_receipt": None
                if inbound
                else (row.get("status") if row.get("status") in ("delivered", "read") else None),
            }
        )
    return {
        "items": items[:100],
        "complete": len(items) <= 100,
        "related_requests": [],
        "channel": kind,
        "ticket_id": inbox_wa.linked_ticket(tenant, conversation_id),
    }

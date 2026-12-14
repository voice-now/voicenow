"""Inbox routes — Sales Lite lead tags and triage.

Imported by :mod:`src.unified_server_inbox_routes`; see the package docstring of
:mod:`src.routes.inbox` for the split layout.

Three endpoints keep the qualification small and honest:

* ``GET /api/inbox?lead_tag=hot`` — the conversation queue, filtered by tag;
  without the query parameter it behaves like the existing list endpoint.
* ``PATCH /api/inbox/{conversation_id}/lead-tag`` — a human (or an agent tool)
  sets or clears one tag with optional evidence.
* ``POST /api/inbox/{conversation_id}/lead-triage`` — runs the deterministic
  classifier over the first inbound message and stores the result; this is how
  a pre-filled intro becomes a ``hot``/``warm`` tag without a model call.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, Field

import src.unified_server_inbox_routes as _facade  # late-bound patch seam
from src import inbox_wa, lead_triage

from src.routes.inbox.common import _channel, router
from src.routes.inbox.controls import _resolve_thread
from src.routes.inbox.conversations import _conversation_item

_CHANNEL_PATTERN = "^(whatsapp|webchat|messenger|instagram|tiktok)$"


class LeadTagChange(BaseModel):
    """One explicit qualification change.

    ``lead_tag: null`` (or an empty string) clears the tag; the evidence is
    merged into ``lead_context`` rather than replacing what a previous caller
    already recorded.
    """

    lead_tag: str | None = None
    lead_context: dict[str, Any] | None = None
    channel: str | None = Field(default=None, pattern=_CHANNEL_PATTERN)


class LeadTriageRequest(BaseModel):
    """Optional text override for the deterministic classifier."""

    text: str | None = Field(default=None, max_length=8000)
    channel: str | None = Field(default=None, pattern=_CHANNEL_PATTERN)
    overwrite: bool = False


def _tag_or_422(value: str | None) -> str | None:
    try:
        return lead_triage.normalize_lead_tag(value)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid lead tag") from None


def _lead_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "conversation_id": row.get("conversation_id"),
        "channel": row.get("channel"),
        "lead_tag": row.get("lead_tag"),
        "lead_context": row.get("lead_context") or {},
        "updated_at": row.get("updated_at"),
    }


@router.get("")
def inbox_list(
    request: Request,
    channel: str | None = None,
    lead_tag: str | None = None,
    limit: int = Query(default=100, ge=1, le=200),
):
    """Conversation list with an optional Sales Lite tag filter."""
    tenant = _facade._tenant_scope(request)
    kind = _channel(channel)
    _facade._inbox_ready(tenant, kind)
    tag = _tag_or_422(lead_tag)
    try:
        data = inbox_wa.list_threads(tenant, limit=limit, channel=kind, lead_tag=tag)
    except inbox_wa.InboxStoreUnavailable:
        raise HTTPException(status_code=503, detail="inbox unavailable") from None
    try:
        directory = inbox_wa.staff_directory(tenant)
    except inbox_wa.InboxStoreUnavailable:
        directory = {}
    items = [
        _conversation_item(
            row,
            channel=str(row.get("channel") or kind or inbox_wa.CHANNEL),
            directory=directory,
        )
        for row in data["items"]
    ]
    return {
        "items": items,
        "complete": data["complete"],
        "channels": inbox_wa.channel_statuses(tenant),
        "lead_tag": tag,
    }


@router.patch("/{conversation_id}/lead-tag")
def change_lead_tag(request: Request, conversation_id: str, body: LeadTagChange) -> dict[str, Any]:
    """Set, replace or clear the qualification tag on one conversation."""
    tenant = _facade._tenant_scope(request)
    actor = _facade._owner(request)
    kind = _channel(body.channel)
    _facade._inbox_ready(tenant, kind)
    tag = _tag_or_422(body.lead_tag)
    resolved_channel, _current = _resolve_thread(tenant, conversation_id, kind)
    try:
        row = inbox_wa.set_lead_tag(
            tenant,
            conversation_id,
            tag,
            context=body.lead_context,
            channel=resolved_channel,
            actor_id=actor,
        )
    except inbox_wa.InboxError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except inbox_wa.InboxStoreUnavailable:
        raise HTTPException(status_code=503, detail="inbox unavailable") from None
    if row is None:  # only the conditional auto-tag path can return None
        raise HTTPException(status_code=404, detail="conversation not found")
    request.state.audit_detail = {
        "lead_tag": row.get("lead_tag"),
        "channel": resolved_channel,
    }
    return _lead_payload(row)


@router.post("/{conversation_id}/lead-triage")
def triage_lead(
    request: Request,
    conversation_id: str,
    body: LeadTriageRequest | None = None,
) -> dict[str, Any]:
    """Classify the first inbound message and store the tag when confident."""
    tenant = _facade._tenant_scope(request)
    actor = _facade._owner(request)
    payload = body or LeadTriageRequest()
    kind = _channel(payload.channel)
    _facade._inbox_ready(tenant, kind)
    resolved_channel, _current = _resolve_thread(tenant, conversation_id, kind)
    try:
        result = lead_triage.classify_and_tag(
            tenant,
            conversation_id,
            text=payload.text,
            channel=resolved_channel,
            overwrite=payload.overwrite,
            actor_id=actor,
        )
    except inbox_wa.InboxStoreUnavailable:
        raise HTTPException(status_code=503, detail="inbox unavailable") from None
    except inbox_wa.InboxError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    result["channel"] = resolved_channel
    request.state.audit_detail = {
        "lead_tag": result.get("lead_tag"),
        "applied": result.get("applied"),
        "channel": resolved_channel,
    }
    return result


__all__ = ["router"]

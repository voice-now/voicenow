"""Inbox routes — ownership, reply, AI switch, state and assignment controls.

Imported by :mod:`src.unified_server_inbox_routes`; see the package docstring of
:mod:`src.routes.inbox` for the split layout.
"""
from __future__ import annotations

import uuid
from typing import Any, Mapping

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, StrictBool

import src.unified_server_inbox_routes as _facade  # late-bound patch seam
from src import inbox_lifecycle as lifecycle
from src import inbox_wa

from src.routes.inbox.common import _channel, router
from src.routes.inbox.conversations import _conversation_item


# ---------------------------------------------------------------------------
# Kendali percakapan
# ---------------------------------------------------------------------------


class ModeChange(BaseModel):
    conversation_id: str
    mode: str
    expected_generation: int = Field(ge=0, strict=True)
    channel: str | None = Field(default=None, pattern="^(whatsapp|webchat|messenger|instagram|tiktok)$")


class StaffReply(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=256)
    text: str = Field(min_length=1, max_length=4000)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    channel: str | None = Field(default=None, pattern="^(whatsapp|webchat|messenger|instagram|tiktok)$")


class AiSwitch(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=256)
    disabled: StrictBool
    channel: str | None = Field(default=None, pattern="^(whatsapp|webchat|messenger|instagram|tiktok)$")


class Reconciliation(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=256)
    message_id: str = Field(min_length=1, max_length=256)
    outcome: str


class StateChange(BaseModel):
    """Ownership transition requested by staff; the tenant comes from the session."""

    conversation_id: str = Field(min_length=1, max_length=256)
    state: str
    channel: str | None = Field(default=None, pattern="^(whatsapp|webchat|messenger|instagram|tiktok)$")
    expected_generation: int = Field(ge=0, strict=True)
    reason: str | None = Field(default=None, max_length=64)


class Assignment(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=256)
    channel: str | None = Field(default=None, pattern="^(whatsapp|webchat|messenger|instagram|tiktok)$")
    staff_id: str | None = Field(default=None, max_length=64)
    expected_generation: int | None = Field(default=None, ge=0, strict=True)


def _resolve_thread(
    tenant: str, conversation_id: str, channel: str | None
) -> tuple[str, dict[str, Any]]:
    """(channel, thread) for a conversation, looked up across channels when needed."""
    try:
        row = inbox_wa.thread(tenant, conversation_id, channel=channel) if channel else inbox_wa.thread_any(
            tenant, conversation_id
        )
    except inbox_wa.InboxStoreUnavailable:
        raise HTTPException(status_code=503, detail="inbox unavailable") from None
    if not row:
        raise HTTPException(status_code=404, detail="conversation not found")
    return str(row.get("channel") or channel or inbox_wa.CHANNEL), row


def _conversation_response(tenant: str, row: Mapping[str, Any], channel: str) -> dict[str, Any]:
    try:
        directory = inbox_wa.staff_directory(tenant)
    except inbox_wa.InboxStoreUnavailable:
        directory = {}
    return _conversation_item(row, channel=channel, directory=directory)


@router.post("/mode")
def change_mode(request: Request, body: ModeChange):
    """Ambil alih (``human``) / kembalikan ke AI (``ai``) dengan fencing generation."""
    tenant = _facade._tenant_scope(request)
    actor = _facade._owner(request)
    kind = _channel(body.channel)
    _facade._inbox_ready(tenant, kind)
    if body.mode not in ("ai", "human"):
        raise HTTPException(status_code=422, detail="invalid mode")
    resolved_channel, current = _resolve_thread(tenant, body.conversation_id, kind)
    if int(current.get("generation") or 0) != body.expected_generation:
        raise HTTPException(status_code=409, detail="stale ownership generation")
    try:
        return inbox_wa.set_mode(
            tenant,
            body.conversation_id,
            body.mode,
            actor_id=actor,
            reason="staff_takeover" if body.mode == "human" else None,
            channel=resolved_channel,
        )
    except inbox_wa.InboxError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/reply")
async def staff_reply(request: Request, body: StaffReply):
    """Balas sebagai staf lewat adapter WhatsApp resmi (jendela 24 jam dijaga)."""
    tenant = _facade._tenant_scope(request)
    actor = _facade._owner(request)
    kind = _channel(body.channel)
    _facade._inbox_ready(tenant, kind)
    resolved_channel = kind or _resolve_thread(tenant, body.conversation_id, kind)[0]
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="empty message")
    # Tanpa kunci dari klien: tidak ada dedupe (sama seperti perilaku lama) —
    # balasan identik yang dikirim ulang nanti tetap harus terkirim.
    key = body.idempotency_key or f"staff-{uuid.uuid4().hex}"
    try:
        result = await inbox_wa.send_staff_reply(
            tenant,
            body.conversation_id,
            text,
            actor_id=actor,
            idempotency_key=key,
            channel=resolved_channel,
        )
    except inbox_wa.InboxStoreUnavailable:
        raise HTTPException(status_code=503, detail="inbox unavailable") from None
    except inbox_wa.InboxError as exc:
        detail = str(exc)
        code = 404 if detail == "thread tidak ditemukan" else 422
        raise HTTPException(status_code=code, detail=detail) from exc
    if result["status"] in ("template_required", "blocked"):
        raise HTTPException(
            status_code=409,
            detail="opted_out" if result["status"] == "blocked" else "official_window_closed",
        )
    if result["status"] == "failed" and not result.get("retryable"):
        raise HTTPException(status_code=502, detail=result.get("reason") or "send failed")
    return result


@router.post("/ai-switch")
def ai_switch(request: Request, body: AiSwitch):
    """Saklar "AI tidak membalas" per percakapan; staf tetap bisa membalas."""
    tenant = _facade._tenant_scope(request)
    _facade._owner(request)
    kind = _channel(body.channel)
    _facade._inbox_ready(tenant, kind)
    resolved_channel = kind or _resolve_thread(tenant, body.conversation_id, kind)[0]
    try:
        row = inbox_wa.set_ai_disabled(
            tenant, body.conversation_id, body.disabled, channel=resolved_channel
        )
    except inbox_wa.InboxError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except inbox_wa.InboxStoreUnavailable:
        raise HTTPException(status_code=503, detail="inbox unavailable") from None
    return {"conversation_id": row["conversation_id"], "ai_disabled": row["ai_disabled"]}


@router.get("/channels")
def channels(request: Request):
    """First-class channels and their readiness for the Inbox filter bar."""
    tenant = _facade._tenant_scope(request)
    return {
        "items": inbox_wa.channel_statuses(tenant),
        "first_class_channels": list(inbox_wa.FIRST_CLASS_CHANNELS),
    }


@router.post("/state")
def change_state(request: Request, body: StateChange):
    """Take over, return to AI, or close a conversation.

    The tenant is resolved from the verified session; a client cannot point this
    at another business. ``expected_generation`` fences a stale UI.
    """
    tenant = _facade._tenant_scope(request)
    actor = _facade._owner(request)
    kind = _channel(body.channel)
    _facade._inbox_ready(tenant, kind)
    if body.state not in lifecycle.STATES:
        raise HTTPException(status_code=422, detail="invalid state")
    resolved_channel, current = _resolve_thread(tenant, body.conversation_id, kind)
    if int(current.get("generation") or 0) != body.expected_generation:
        raise HTTPException(status_code=409, detail="stale ownership generation")
    try:
        row = inbox_wa.set_state(
            tenant,
            body.conversation_id,
            body.state,
            actor_id=actor,
            reason=body.reason,
            channel=resolved_channel,
            expected_generation=body.expected_generation,
        )
    except lifecycle.InvalidTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except inbox_wa.InboxError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    request.state.audit_detail = {"state": row.get("state"), "channel": resolved_channel}
    return _conversation_response(tenant, row, resolved_channel)


@router.post("/assign")
def assign_conversation(request: Request, body: Assignment):
    """Assign the conversation to a staff member (defaults to the caller)."""
    tenant = _facade._tenant_scope(request)
    actor = _facade._owner(request)
    kind = _channel(body.channel)
    _facade._inbox_ready(tenant, kind)
    target = str(body.staff_id or actor).strip()
    try:
        directory = inbox_wa.staff_directory(tenant)
    except inbox_wa.InboxStoreUnavailable:
        raise HTTPException(status_code=503, detail="inbox unavailable") from None
    if target not in directory:
        raise HTTPException(status_code=403, detail="assignee is not an active team member")
    resolved_channel, current = _resolve_thread(tenant, body.conversation_id, kind)
    if (
        body.expected_generation is not None
        and int(current.get("generation") or 0) != body.expected_generation
    ):
        raise HTTPException(status_code=409, detail="stale ownership generation")
    try:
        row = inbox_wa.assign(
            tenant,
            body.conversation_id,
            target,
            actor_id=actor,
            channel=resolved_channel,
            expected_generation=body.expected_generation,
        )
    except lifecycle.InvalidTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except inbox_wa.InboxError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    request.state.audit_detail = {"assignee": target, "channel": resolved_channel}
    return _conversation_response(tenant, row, resolved_channel)


@router.get("/pending-unknown")
def pending_unknown(request: Request):
    """Tidak ada lagi state "unknown" dari penulis ganda QR (official-only)."""
    tenant = _facade._tenant_scope(request)
    _facade._inbox_ready(tenant)
    return {"items": [], "summary": {"unknown": 0}, "reason": "official_only"}


@router.post("/reconcile")
def reconcile(request: Request, body: Reconciliation):
    """Endpoint legacy: rekonsiliasi dual-writer dihapus pada D-24."""
    _facade._tenant_scope(request)
    raise HTTPException(status_code=410, detail="official channel only")


__all__ = ["router"]

"""Human Inbox stateless (Supabase + Meta Cloud API).

Kontrak HTTP luar dipertahankan semirip mungkin dengan versi container: daftar
percakapan, riwayat pesan, balas staf, ambil alih / kembalikan ke AI, saklar AI
per percakapan, consent, dan status. Yang **dihapus**: binding `wa_identity`
(DOM/Playwright), proxy ke container tenant, rekonsiliasi dual-writer, dan
antrean SQLite lokal.

Semua query diskalakan per tenant dan setiap balasan staf melewati
:func:`src.inbox_wa.send_staff_reply` (adapter WhatsApp resmi + jendela 24 jam).
"""

from __future__ import annotations

import os
import uuid
from typing import Any, Mapping

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool

from src import inbox_lifecycle as lifecycle
from src import inbox_wa
from src.channels import gate
from src.channels.registry import channel_catalog
from src.control_plane import ai_inbox_consent
from src.contracts.d24 import normalize_handoff_reason
from src.tenant_scope import TenantResolutionError, _sub_from_request, resolve_tenant_strict

router = APIRouter(prefix="/api/inbox", tags=["inbox"])


# ---------------------------------------------------------------------------
# Identitas & akses
# ---------------------------------------------------------------------------


def _tenant(request: Request) -> str:
    try:
        return resolve_tenant_strict(request)
    except TenantResolutionError as exc:
        raise HTTPException(
            status_code=503 if exc.kind == "infra" else 403, detail="tenant unavailable"
        ) from exc


def _owner(request: Request) -> str:
    # Resolver tenant punya fallback anonim khusus dev; consent tidak boleh
    # memakai fallback itu sebagai identitas pemilik.
    owner = _sub_from_request(request)
    if owner is None:
        raise HTTPException(status_code=401, detail="authenticated owner required")
    return owner


def _channel(value: str | None) -> str | None:
    """Channel for inbox reads/writes; unknown values are rejected, not guessed.

    ``None`` means "every channel" for channel-agnostic reads.
    """
    if value is None or not str(value).strip():
        return None
    channel = str(value).strip().lower()
    if channel not in ("whatsapp", "webchat", "messenger", "instagram", "tiktok"):
        raise HTTPException(status_code=422, detail="invalid channel")
    return channel


def _inbox_ready(tenant: str, channel: str | None = None) -> None:
    """Prasyarat kanal; tanpa binding/kredensial inbox tidak boleh menulis."""
    if channel is None:
        ready, reason, _channels = inbox_wa.readiness_any(tenant)
        if ready:
            return
        if reason in ("store_unavailable", "credential_storage_unavailable"):
            raise HTTPException(status_code=503, detail="inbox unavailable")
        raise HTTPException(status_code=409, detail=reason)
    ready, reason = inbox_wa.readiness(tenant, channel=channel)
    if ready:
        return
    if reason in ("store_unavailable", "credential_storage_unavailable"):
        raise HTTPException(status_code=503, detail="inbox unavailable")
    raise HTTPException(status_code=409, detail=reason)


def _tenant_scope(request: Request) -> str:
    """Tenant + proses lokal tidak boleh menyajikan tenant lain."""
    tenant = _tenant(request)
    configured = os.environ.get("TENANT_ID", "").strip()
    if configured and configured != tenant:
        raise HTTPException(status_code=403, detail="tenant unavailable")
    return tenant


def _consent_activation(tenant: str, owner: str) -> bool:
    """Konsen tercatat + tenant aktif. Gagal baca = tidak aktif (fail-closed)."""
    from src.control_plane import inbox_entitlement

    try:
        return bool(
            ai_inbox_consent.activation_allowed(tenant_id=tenant, owner_id=owner)
            and inbox_entitlement.inbox_entitled(tenant_id=tenant)
        )
    except Exception:  # noqa: BLE001 — status UI tidak boleh 500
        return False


# ---------------------------------------------------------------------------
# Consent (dipakai onboarding; tetap dipertahankan)
# ---------------------------------------------------------------------------


class ConsentAcceptance(BaseModel):
    # Optional compatibility field. Authorization always comes from the session;
    # the value is ignored so a client cannot point consent at another tenant.
    tenant_id: str | None = Field(default=None, max_length=36)
    expected_revision: str = Field(min_length=1, max_length=19)
    version: str = Field(min_length=1, max_length=120)
    displayed_text: str = Field(min_length=1, max_length=20000)
    explicit_opt_in: StrictBool
    locale: str = Field(default="en", pattern="^(id|en)$")


class ConsentRevocation(BaseModel):
    tenant_id: str | None = Field(default=None, max_length=36)
    expected_revision: str = Field(min_length=1, max_length=19)


@router.get("/consent")
def consent_notice(request: Request, locale: str = "en"):
    owner = _owner(request)
    tenant = _tenant(request)
    try:
        notice = ai_inbox_consent._current_notice(locale=locale)
        accepted, revision = ai_inbox_consent.snapshot(tenant_id=tenant, owner_id=owner)
    except ai_inbox_consent.ConsentUnavailable as exc:
        raise HTTPException(status_code=503, detail="consent unavailable") from exc
    return {
        "tenant_id": tenant,
        "revision": revision,
        "version": notice.version,
        "text": notice.text,
        "locale": notice.locale,
        "accepted": accepted,
        "activation_allowed": _consent_activation(tenant, owner),
    }


@router.post("/consent")
def accept_consent(request: Request, body: ConsentAcceptance):
    owner = _owner(request)
    tenant = _tenant(request)
    try:
        receipt = ai_inbox_consent.compare_write(
            tenant_id=tenant,
            owner_id=owner,
            expected_revision=body.expected_revision,
            action="accept",
            version=body.version,
            displayed_text=body.displayed_text,
            explicit_opt_in=body.explicit_opt_in,
            locale=body.locale,
        )
    except ai_inbox_consent.ConsentConflict as exc:
        raise HTTPException(status_code=409, detail="consent changed") from exc
    except ai_inbox_consent.ConsentUnavailable as exc:
        raise HTTPException(status_code=503, detail="consent could not be recorded") from exc
    return {"receipt": receipt, "activation_allowed": _consent_activation(tenant, owner)}


@router.post("/consent/revoke")
def revoke_consent(request: Request, body: ConsentRevocation):
    owner = _owner(request)
    tenant = _tenant(request)
    try:
        receipt = ai_inbox_consent.compare_write(
            tenant_id=tenant, owner_id=owner, expected_revision=body.expected_revision, action="revoke"
        )
    except ai_inbox_consent.ConsentConflict as exc:
        raise HTTPException(status_code=409, detail="consent changed") from exc
    except ai_inbox_consent.ConsentUnavailable as exc:
        raise HTTPException(status_code=503, detail="revocation could not be recorded") from exc
    return {"receipt": receipt, "activation_allowed": False}


@router.get("/consent/revocation-state")
def revocation_state(request: Request):
    owner = _owner(request)
    tenant = _tenant(request)
    try:
        revision = ai_inbox_consent.revocation_revision(tenant_id=tenant, owner_id=owner)
    except ai_inbox_consent.ConsentUnavailable as exc:
        raise HTTPException(status_code=503, detail="revocation state unavailable") from exc
    return {"tenant_id": tenant, "revision": revision}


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
    owner = _owner(request)
    tenant = _tenant(request)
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
    tenant = _tenant(request)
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
    tenant = _tenant_scope(request)
    kind = _channel(channel)
    _inbox_ready(tenant, kind)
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
    tenant = _tenant_scope(request)
    kind = _channel(channel)
    if kind is None:
        try:
            found = inbox_wa.thread_any(tenant, conversation_id)
        except inbox_wa.InboxStoreUnavailable:
            raise HTTPException(status_code=503, detail="inbox unavailable") from None
        if not found:
            raise HTTPException(status_code=404, detail="conversation not found")
        kind = str(found.get("channel") or inbox_wa.CHANNEL)
    _inbox_ready(tenant, kind)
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
    tenant = _tenant_scope(request)
    actor = _owner(request)
    kind = _channel(body.channel)
    _inbox_ready(tenant, kind)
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
    tenant = _tenant_scope(request)
    actor = _owner(request)
    kind = _channel(body.channel)
    _inbox_ready(tenant, kind)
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
    tenant = _tenant_scope(request)
    _owner(request)
    kind = _channel(body.channel)
    _inbox_ready(tenant, kind)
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
    tenant = _tenant_scope(request)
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
    tenant = _tenant_scope(request)
    actor = _owner(request)
    kind = _channel(body.channel)
    _inbox_ready(tenant, kind)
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
    tenant = _tenant_scope(request)
    actor = _owner(request)
    kind = _channel(body.channel)
    _inbox_ready(tenant, kind)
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
    tenant = _tenant_scope(request)
    _inbox_ready(tenant)
    return {"items": [], "summary": {"unknown": 0}, "reason": "official_only"}


@router.post("/reconcile")
def reconcile(request: Request, body: Reconciliation):
    """Endpoint legacy: rekonsiliasi dual-writer dihapus pada D-24."""
    _tenant_scope(request)
    raise HTTPException(status_code=410, detail="official channel only")


__all__ = ["router"]

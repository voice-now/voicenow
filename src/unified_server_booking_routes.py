"""Booking Engine control-plane routes: entitlement status, admin pilot toggle, & Meta Official WA dispatch."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from src import booking_notifications, inbox_wa, meta_actions, meta_channel
from src.control_plane import db
from src.control_plane.admin import require_admin
from src.control_plane.booking_entitlement import BookingPilotConflict, booking_entitled, set_pilot_override
from src.tenant_staff_access import resolve_staff_access

router = APIRouter(tags=["booking-engine"])


def _require_internal_booking_key(authorization: str | None) -> None:
    expected = os.environ.get("BOOKING_INTERNAL_API_KEY", "").strip()
    token = ""
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    if not expected or not token or not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(401, "invalid booking service key")


def _valid_uuid(value: str | None) -> str:
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(422, "invalid tenant identifier") from exc


def _booking_pwa_url() -> str:
    value = os.environ.get("NEXT_PUBLIC_BOOKING_PWA_URL", "").strip()
    if not value:
        value = f"{os.environ.get('BOOKING_PWA_BASE_URL', 'http://localhost:8787').rstrip('/')}/board"
    url = urlsplit(value)
    if not url.hostname or not (
        url.scheme == "https" or (url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost"))
    ):
        raise HTTPException(503, "The Booking app address is not valid.")
    return value


@router.get("/api/booking/status")
def get_booking_addon_status(request: Request):
    actor = resolve_staff_access(request)
    pwa_url = _booking_pwa_url()
    return {
        "entitled": booking_entitled(tenant_id=actor.tenant_id),
        "booking_pwa_url": pwa_url,
    }


class PilotOverrideBody(BaseModel):
    enabled: bool
    note: str | None = Field(default=None, max_length=200)


@router.post("/control/v1/admin/tenants/{tenant_id}/booking-addon")
def toggle_booking_addon_pilot(
    tenant_id: str,
    body: PilotOverrideBody,
    _admin: Annotated[dict, Depends(require_admin)],
):
    try:
        grant = set_pilot_override(tenant_id=_valid_uuid(tenant_id), enabled=body.enabled, note=body.note)
    except BookingPilotConflict:
        raise HTTPException(409, "This Booking grant is managed outside the pilot.") from None
    if grant is None:
        raise HTTPException(404, "Business not found.")
    return grant


class BookingNotifyBody(BaseModel):
    to_phone_e164: str = Field(min_length=6, max_length=32)
    kind: str = Field(min_length=1, max_length=40)
    reservation_id: str = Field(min_length=1, max_length=64)
    reference_code: str = Field(min_length=1, max_length=32)
    language: str = Field(default="id", max_length=8)
    template_variables: dict[str, str] = Field(default_factory=dict)
    fallback_text: str = Field(min_length=1, max_length=2000)


@router.post("/control/v1/booking-notify")
def dispatch_booking_notification(
    body: BookingNotifyBody,
    authorization: str | None = Header(default=None),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
    x_idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
):
    """Kirim pengingat/konfirmasi Booking Engine via Meta Cloud API resmi saja.

    Jika tenant belum tersambung ke Meta Cloud API resmi (writer != 'official'),
    TIDAK boleh jatuh ke WA Bridge tidak resmi — kembalikan meta_channel_not_connected
    agar PWA staf menampilkan tombol aman 1-klik wa.me.
    """
    _require_internal_booking_key(authorization)
    tid = _valid_uuid(x_tenant_id)
    intent_id = booking_notifications.dispatch_intent(
        body.kind, body.reservation_id, body.template_variables, x_idempotency_key
    )
    if len(intent_id) > 180:
        raise HTTPException(422, "invalid notification intent")
    if not booking_notifications.claim(tid, intent_id):
        return booking_notifications.status(tid, intent_id)
    try:
        thread = inbox_wa.thread(tid, inbox_wa.conversation_id_of(body.to_phone_e164.lstrip("+")))
        if thread and thread.get("opted_out"):
            return {
                **booking_notifications.finish(tid, intent_id, "blocked", None),
                "reason": "guest_opted_out",
            }
        channel = meta_channel.public_status(tid)
        if not channel.get("connected") or channel.get("writer") != "official":
            return {
                **booking_notifications.finish(tid, intent_id, "manual_action_required", None),
                "reason": "meta_channel_not_connected",
            }
    except Exception:
        return booking_notifications.finish(tid, intent_id, "failed", None)
    action = meta_actions.MetaAction(
        tenant_id=tid,
        operation="text",
        intent_id=intent_id[:180],
        to=body.to_phone_e164.lstrip("+"),
        text=body.fallback_text,
        purpose="staff-ticket",
    )
    try:
        res = meta_actions.send(action, authorization or "")
        provider_id = res.get("provider_id")
        if res.get("status") in ("accepted", "sent") and provider_id:
            state = "accepted"
        elif res.get("status") == "template_required":
            state = "manual_action_required"
        else:
            state = "failed"
    except Exception:
        # Transport may have reached Meta. A receipt can still resolve this attempt.
        state, provider_id = "failed", None
    return booking_notifications.finish(tid, intent_id, state, provider_id)


@router.get("/control/v1/booking-notify/status")
def booking_notification_status(
    authorization: str | None = Header(None),
    x_tenant_id: str | None = Header(None, alias="X-Tenant-Id"),
    key: str = "",
):
    _require_internal_booking_key(authorization)
    return booking_notifications.status(_valid_uuid(x_tenant_id), key)


class AgentBookingBody(BaseModel):
    operation: Literal["reserve", "lookup", "reschedule", "cancel", "confirm"]
    agent_id: str = Field(min_length=1, max_length=140)
    conversation_id: str = Field(min_length=1, max_length=180)
    turn: int = Field(ge=0)
    text_only: bool
    caller: str | None = None
    date: str | None = Field(None, max_length=10)
    time: str | None = Field(None, max_length=8)
    party_size: int | None = Field(None, ge=1, le=1000)
    guest_name: str | None = Field(None, max_length=120)
    guest_phone_e164: str | None = Field(None, max_length=32)
    reference_code: str | None = Field(None, max_length=32)
    duration_minutes: int | None = Field(None, ge=15, le=1440)
    resource_category: str | None = Field(None, max_length=120)
    special_requests: str | None = Field(None, max_length=240)
    offer: str = Field("", max_length=8192)
    history: str = ""


def _resolve_tenant_for_agent(agent_id: str) -> str | None:
    """Map a provider agent id to a tenant without a vendor-specific table.

    Published provider ids live on ``console_agent_publications.agent_id``. A
    UUID agent id is also accepted directly as the tenant id, which is the
    simplest mapping for a self-hosted/local provider.
    """
    target = (agent_id or "").strip()
    if not target:
        return None
    import uuid as _uuid

    from src.control_plane import db

    try:
        _uuid.UUID(target)
        direct = True
    except (ValueError, TypeError, AttributeError):
        direct = False
    try:
        lit = db.sql_literal(target)
        if direct:
            raw = db.psql(
                f"SELECT id::text FROM public.tenants WHERE id = {lit}::uuid LIMIT 1",
                tuples_only=True,
            ).strip()
            if raw:
                return raw
        raw = db.psql(
            "SELECT tenant_id::text FROM public.console_agent_publications "
            f"WHERE agent_id = {lit} LIMIT 1",
            tuples_only=True,
        ).strip()
        return raw or None
    except Exception:  # noqa: BLE001 - unknown agent => no tenant (403 at the route)
        return None


@router.post("/control/v1/booking-agent")
def agent_booking(
    body: AgentBookingBody, tool_key: str | None = Header(None, alias="X-Booking-Tool-Key")
):
    from src import booking_conversation

    expected = (os.environ.get("BOOKING_TOOL_KEY", "")
                or os.environ.get("PLUGIN_BOOKING_SECRET", "")).strip()
    if not expected or not tool_key or not hmac.compare_digest(tool_key.encode(), expected.encode()):
        raise HTTPException(401, "invalid tool credentials")
    tenant = _resolve_tenant_for_agent(body.agent_id)
    if not tenant:
        raise HTTPException(403, "business agent unavailable")
    if not booking_conversation.agent_enabled(tenant, agent_id=body.agent_id):
        raise HTTPException(403, "Booking is not active for this business agent.")
    # Read the last guest utterance transiently. No transcript is persisted or logged.
    reply, last_prompt = "", ""
    if body.operation == "confirm":
        try:
            entries = json.loads(body.history).get("entries", [])
            spoken = [
                e
                for e in entries
                if isinstance(e, dict) and e.get("message") and e.get("role") in ("agent", "user")
            ]
            if len(spoken) >= 2 and spoken[-2]["role"] == "agent" and spoken[-1]["role"] == "user":
                reply = str(spoken[-1]["message"])
                last_prompt = str(spoken[-2]["message"])
        except (ValueError, AttributeError, TypeError):
            pass
    details = body.model_dump(
        exclude={
            "operation",
            "agent_id",
            "conversation_id",
            "turn",
            "text_only",
            "caller",
            "offer",
            "history",
        },
        exclude_none=True,
    )
    peer = body.caller if body.caller and re.fullmatch(r"\+[1-9]\d{6,14}", body.caller) else None
    return booking_conversation.execute(
        tenant,
        body.conversation_id,
        "ai_chat" if body.text_only else "ai_voice",
        peer,
        body.operation,
        details,
        turn=body.turn,
        intent=f"turn:{body.turn}",
        proof=body.offer,
        guest_reply=reply,
        last_prompt=last_prompt,
    )


class BookingChallenge(BaseModel):
    challenge: str = Field(pattern=r"^[a-f0-9]{64}$")


class BookingExchange(BaseModel):
    code: str = Field(pattern=r"^[a-f0-9]{64}$")
    verifier: str = Field(pattern=r"^[a-f0-9]{64}$")


@router.post("/api/booking/handoff")
def issue_staff_handoff(body: BookingChallenge, request: Request):
    actor = resolve_staff_access(request)
    if not booking_entitled(tenant_id=actor.tenant_id):
        raise HTTPException(403, "Booking is not active yet")
    claims = getattr(request.state, "jwt_claims", {}) or {}
    expiry = min(int(claims.get("exp") or 0), int(time.time()) + 3600)
    if expiry <= time.time():
        raise HTTPException(401, "Sesi Voice Now perlu diperbarui.")
    code = secrets.token_hex(32)
    digest = hashlib.sha256(code.encode()).hexdigest()
    db.psql_service(f"""WITH expired AS (DELETE FROM public.booking_staff_handoffs WHERE expires_at < now())
        INSERT INTO public.booking_staff_handoffs VALUES ('{digest}','{body.challenge}',
        '{_valid_uuid(actor.user_id)}','{_valid_uuid(actor.tenant_id)}',to_timestamp({expiry}),now()+interval '60 seconds')""")
    return {"code": code, "booking_pwa_url": _booking_pwa_url()}


@router.post("/control/v1/booking-session/exchange")
def exchange_staff_handoff(body: BookingExchange, authorization: str | None = Header(default=None)):
    _require_internal_booking_key(authorization)
    digest = hashlib.sha256(body.code.encode()).hexdigest()
    challenge = hashlib.sha256(body.verifier.encode()).hexdigest()
    row = db.psql_service(f"""WITH consumed AS (
        DELETE FROM public.booking_staff_handoffs WHERE code_hash='{digest}'
        AND challenge='{challenge}' AND expires_at>now() AND session_expires_at>now()
        RETURNING user_id, tenant_id, session_expires_at
    ) SELECT json_build_object('user_id',user_id,'tenant_id',tenant_id,
        'exp',floor(extract(epoch from session_expires_at))) FROM consumed""")
    if not row.strip():
        raise HTTPException(401, "The sign-in link has expired. Open it again from the dashboard.")
    return json.loads(row)

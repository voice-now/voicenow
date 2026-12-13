"""Business owners invite a verified email; staff accept from their own signed-in account."""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict
from uuid import UUID

import httpx
from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from src import install
from src.auth import get_bearer_token
from src.control_plane import db
from src.tenant_scope import _sub_from_request
from src.tenant_staff_access import StaffAccess, actor_for, resolve_staff_access
# D-24: jembatan container dihapus; kontrak auth internal pindah ke src/tenant_auth.py
from src.tenant_auth import TenantRequest, _require_tenant_key

router = APIRouter(prefix="/api", tags=["team"])


class Invite(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class StaffLookup(TenantRequest):
    user_id: UUID
    dispatch: bool = False


def _host_only() -> None:
    if os.environ.get("VN_TENANT_RUNTIME") == "1":
        raise HTTPException(403, "team administration belongs to the control plane")


def _actor(request: Request) -> str:
    _host_only()
    actor = _sub_from_request(request)
    if not actor:
        raise HTTPException(401, "sign in required")
    return actor


def _email(email: str) -> str:
    """Validated, normalized address; SQL binds it as a ``%s`` parameter."""
    normalized = email.strip().lower()
    if len(normalized) > 254 or not re.fullmatch(
        r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized
    ):
        raise HTTPException(422, "invalid email")
    return normalized


def verified_email(request: Request, actor: str) -> str:
    """Auth's current verified address, never a user-editable profile or a form field."""
    base = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_ANON_KEY") or os.environ.get(
        "SUPABASE_SERVICE_ROLE_KEY"
    )
    if not base or not key:
        raise HTTPException(503, "identity service unavailable")
    try:
        res = httpx.get(
            f"{base}/auth/v1/user",
            headers={
                "apikey": key,
                "Authorization": f"Bearer {get_bearer_token(request)}",
            },
            timeout=5,
        )
        if res.status_code == 401:
            raise HTTPException(401, "sign in again")
        res.raise_for_status()
        account = res.json()
    except (ValueError, httpx.HTTPError) as exc:
        raise HTTPException(503, "identity service unavailable") from exc
    if (
        account.get("id") != actor
        or not account.get("email_confirmed_at")
        or not account.get("email")
    ):
        raise HTTPException(403, "verify your email before joining a business")
    return str(account["email"]).strip().lower()


def _verified_email(request: Request, actor: str) -> str:
    """Verified, validated address ready to bind as a ``%s`` parameter."""
    return _email(verified_email(request, actor))


def _db(sql: str, params: tuple | None = None) -> str:
    try:
        return db.psql_service(sql, params)
    except RuntimeError as exc:
        raise HTTPException(503, "team store unavailable") from exc


def _owner(request: Request):
    _host_only()
    actor = resolve_staff_access(request)
    if actor.role != "owner":
        raise HTTPException(403, "owner access required")
    return actor


@router.post("/internal/tenant/staff-access")
def tenant_staff_lookup(body: StaffLookup, authorization: str | None = Header(None)):
    _host_only()
    tenant = _require_tenant_key(body.tenant_id, authorization)
    actor = actor_for(str(body.user_id), tenant)
    if not actor:
        if body.dispatch:
            return {"tenant_id": tenant, "user_id": str(body.user_id), "role": None, "active": False}
        raise HTTPException(403, "team access revoked")
    return {**asdict(actor), "active": True} if body.dispatch else asdict(actor)


@router.get("/team/self")
def self_and_invites(request: Request):
    actor = _actor(request)
    current = actor_for(actor)
    if current:
        return {"actor": asdict(current), "invitations": []}
    email = _verified_email(request, actor)
    rows = _db("""SELECT coalesce(json_agg(json_build_object('id', m.id, 'business', t.name)
        ORDER BY m.invited_at), '[]'::json) FROM public.tenant_staff m JOIN public.tenants t
        ON t.id=m.tenant_id WHERE m.email=%s AND m.state='invited' AND t.status <> 'deleted'""",
               (email,))
    return {"actor": None, "invitations": json.loads(rows)}


@router.get("/team/members")
def members(request: Request):
    _host_only()
    actor = resolve_staff_access(request)
    rows = _db("""SELECT json_agg(row_to_json(roster) ORDER BY role,label) FROM (
      SELECT t.owner_id AS user_id, 'owner' AS role, p.email AS label FROM public.tenants t
      JOIN public.profiles p ON p.id=t.owner_id WHERE t.id=%s::uuid
      UNION ALL SELECT user_id,'staff',email FROM public.tenant_staff
      WHERE tenant_id=%s::uuid AND state='active') roster""",
               (actor.tenant_id, actor.tenant_id))
    business = _db(
        "SELECT name FROM public.tenants WHERE id=%s::uuid AND status <> 'deleted' LIMIT 1",
        (actor.tenant_id,),
    )
    result = {
        "members": json.loads(rows) or [],
        "actor": asdict(actor),
        "tenant_id": actor.tenant_id,
        "business": (business or "").strip() or None,
    }
    if actor.role == "owner":
        invites = _db("""SELECT coalesce(json_agg(json_build_object('id',id,'email',email,'state',state,
            'has_link', invite_token_hash IS NOT NULL,
            'expires_at', invite_expires_at)
            ORDER BY email),'[]'::json) FROM public.tenant_staff
            WHERE tenant_id=%s::uuid AND state <> 'revoked'""",
                      (actor.tenant_id,))
        result["invitations"] = json.loads(invites)
    return result


@router.post("/team/invitations")
def invite(request: Request, body: Invite):
    actor = _owner(request)
    email = _email(body.email)
    active = _db("""SELECT id FROM public.tenant_staff WHERE tenant_id=%s::uuid
        AND email=%s AND state='active' LIMIT 1""",
                 (actor.tenant_id, email))
    if (active or "").strip():
        raise HTTPException(409, "that account is already an active member")
    token, digest, expires = install.new_invite_token()
    invitation = _db("""INSERT INTO public.tenant_staff AS m
        (tenant_id,email,invited_by,state,invite_token_hash,invite_expires_at)
      SELECT id,%s,owner_id,'invited',%s,to_timestamp(%s)
        FROM public.tenants WHERE id=%s::uuid
          AND owner_id=%s::uuid AND status <> 'deleted'
      ON CONFLICT (tenant_id,email) DO UPDATE SET state='invited',user_id=NULL,
        invited_at=now(),accepted_at=NULL,revoked_at=NULL,invited_by=EXCLUDED.invited_by,
        invite_token_hash=EXCLUDED.invite_token_hash,
        invite_expires_at=EXCLUDED.invite_expires_at
      WHERE m.state <> 'active'
      RETURNING m.id""",
                      (email, digest, expires.timestamp(), actor.tenant_id, actor.user_id))
    if not (invitation or "").strip():
        raise HTTPException(409, "invitation unavailable for this business")
    link = install.invite_link(token)
    business = _db(
        "SELECT name FROM public.tenants WHERE id=%s::uuid AND status <> 'deleted' LIMIT 1",
        (actor.tenant_id,),
    )
    sent = install.send_invite_email(email, (business or "").strip() or install.business_name(), link)
    return {
        "ok": True,
        "email": email,
        "email_sent": sent,
        "email_configured": install.email_delivery_configured(),
        "invite_url": link,
        "expires_at": expires.isoformat(),
    }


@router.post("/team/invitations/{invitation_id}/accept")
def accept(request: Request, invitation_id: UUID):
    user_id = _actor(request)
    email = _verified_email(request, user_id)
    sql = """WITH accepted AS (UPDATE public.tenant_staff m SET state='active',user_id=%s::uuid,
        accepted_at=coalesce(m.accepted_at,now()) FROM public.tenants t
        WHERE m.id=%s::uuid AND m.tenant_id=t.id AND t.status <> 'deleted' AND m.email=%s
        AND (m.state='invited' OR (m.state='active' AND m.user_id=%s::uuid))
        AND NOT EXISTS (SELECT 1 FROM public.tenants WHERE owner_id=%s::uuid AND status <> 'deleted')
        AND NOT EXISTS (SELECT 1 FROM public.tenant_staff x WHERE x.user_id=%s::uuid
          AND x.state='active' AND x.id<>m.id) RETURNING m.tenant_id) SELECT tenant_id FROM accepted"""
    try:
        tenant = _db(sql, (user_id, str(invitation_id), email, user_id, user_id, user_id))
    except HTTPException:
        if actor_for(user_id):
            raise HTTPException(409, "account already has business access") from None
        raise
    if not tenant:
        raise HTTPException(409, "invitation unavailable for this account")
    request.state.team_actor = StaffAccess(tenant, user_id, "staff")
    return {"tenant_id": tenant, "role": "staff"}


@router.delete("/team/invitations/{invitation_id}")
def revoke(request: Request, invitation_id: UUID):
    actor = _owner(request)
    result = _db("""WITH revoked AS (UPDATE public.tenant_staff m SET state='revoked',revoked_at=coalesce(m.revoked_at,now()),
      invite_token_hash=NULL, invite_expires_at=NULL
      FROM public.tenants t WHERE t.id=m.tenant_id AND t.owner_id=%s::uuid
      AND t.id=%s::uuid AND m.id=%s::uuid RETURNING m.id) SELECT id FROM revoked""",
                 (actor.user_id, actor.tenant_id, str(invitation_id)))
    if not result:
        raise HTTPException(404, "invitation unavailable")
    return {"ok": True}

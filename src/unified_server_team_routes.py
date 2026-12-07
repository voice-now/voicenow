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


def _email_sql(email: str) -> str:
    normalized = email.strip().lower()
    if len(normalized) > 254 or not re.fullmatch(
        r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized
    ):
        raise HTTPException(422, "invalid email")
    return f"convert_from(decode('{normalized.encode().hex()}','hex'),'UTF8')"


def _verified_email(request: Request, actor: str) -> str:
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
    return _email_sql(account["email"])


def _db(sql: str) -> str:
    try:
        return db.psql_service(sql)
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
    rows = _db(f"""SELECT coalesce(json_agg(json_build_object('id', m.id, 'business', t.name)
        ORDER BY m.invited_at), '[]'::json) FROM public.tenant_staff m JOIN public.tenants t
        ON t.id=m.tenant_id WHERE m.email={email} AND m.state='invited' AND t.status <> 'deleted'""")
    return {"actor": None, "invitations": json.loads(rows)}


@router.get("/team/members")
def members(request: Request):
    _host_only()
    actor = resolve_staff_access(request)
    rows = _db(f"""SELECT json_agg(row_to_json(roster) ORDER BY role,label) FROM (
      SELECT t.owner_id AS user_id, 'owner' AS role, p.email AS label FROM public.tenants t
      JOIN public.profiles p ON p.id=t.owner_id WHERE t.id='{actor.tenant_id}'
      UNION ALL SELECT user_id,'staff',email FROM public.tenant_staff
      WHERE tenant_id='{actor.tenant_id}' AND state='active') roster""")
    result = {
        "members": json.loads(rows) or [],
        "actor": asdict(actor),
        "tenant_id": actor.tenant_id,
    }
    if actor.role == "owner":
        invites = _db(f"""SELECT coalesce(json_agg(json_build_object('id',id,'email',email,'state',state)
            ORDER BY email),'[]'::json) FROM public.tenant_staff
            WHERE tenant_id='{actor.tenant_id}' AND state <> 'revoked'""")
        result["invitations"] = json.loads(invites)
    return result


@router.post("/team/invitations")
def invite(request: Request, body: Invite):
    actor = _owner(request)
    email = _email_sql(body.email)
    _db(f"""INSERT INTO public.tenant_staff(tenant_id,email,invited_by)
      SELECT id,{email},owner_id FROM public.tenants WHERE id='{actor.tenant_id}'
        AND owner_id='{actor.user_id}' AND status <> 'deleted'
      ON CONFLICT (tenant_id,email) DO UPDATE SET state='invited',user_id=NULL,
        invited_at=now(),accepted_at=NULL,revoked_at=NULL,invited_by=EXCLUDED.invited_by
      WHERE tenant_staff.state='revoked'""")
    return {"ok": True}


@router.post("/team/invitations/{invitation_id}/accept")
def accept(request: Request, invitation_id: UUID):
    user_id = _actor(request)
    email = _verified_email(request, user_id)
    sql = f"""WITH accepted AS (UPDATE public.tenant_staff m SET state='active',user_id='{user_id}',
        accepted_at=coalesce(m.accepted_at,now()) FROM public.tenants t
        WHERE m.id='{invitation_id}' AND m.tenant_id=t.id AND t.status <> 'deleted' AND m.email={email}
        AND (m.state='invited' OR (m.state='active' AND m.user_id='{user_id}'))
        AND NOT EXISTS (SELECT 1 FROM public.tenants WHERE owner_id='{user_id}' AND status <> 'deleted')
        AND NOT EXISTS (SELECT 1 FROM public.tenant_staff x WHERE x.user_id='{user_id}'
          AND x.state='active' AND x.id<>m.id) RETURNING m.tenant_id) SELECT tenant_id FROM accepted"""
    try:
        tenant = _db(sql)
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
    result = _db(f"""WITH revoked AS (UPDATE public.tenant_staff m SET state='revoked',revoked_at=coalesce(m.revoked_at,now())
      FROM public.tenants t WHERE t.id=m.tenant_id AND t.owner_id='{actor.user_id}'
      AND t.id='{actor.tenant_id}' AND m.id='{invitation_id}' RETURNING m.id) SELECT id FROM revoked""")
    if not result:
        raise HTTPException(404, "invitation unavailable")
    return {"ok": True}

"""Single-business install routes: public state, first-signup claim, invite links.

The routes here never accept a tenant id from the client. The install's tenant
is discovered from the singleton ``install_claim`` row; the acting user always
comes from the verified bearer token.
"""

from __future__ import annotations

import json
from datetime import timezone
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from src import install
from src.control_plane import db
from src.tenant_scope import _sub_from_request

router = APIRouter(prefix="/api", tags=["install"])


class InstallClaimBody(BaseModel):
    model_config = ConfigDict(extra="ignore")


def _actor(request: Request) -> str:
    actor = _sub_from_request(request)
    if not actor:
        raise HTTPException(401, "sign in required")
    try:
        return str(UUID(str(actor)))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(401, "invalid session") from None


def _profile_email(user_id: str) -> str:
    sql = "select email from public.profiles where id=" + f"'{user_id}'::uuid limit 1"
    try:
        out = db.psql_service(sql)
    except Exception as exc:  # noqa: BLE001 - route boundary
        raise HTTPException(503, "install store unavailable") from exc
    for line in (out or "").splitlines():
        value = line.strip()
        if value:
            return value
    return ""


def _json(text: str) -> dict:
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            value = json.loads(line)
            return value if isinstance(value, dict) else {"value": value}
    return {}


@router.get("/install/state")
def install_state():
    """Public install facts the signup, invite and first-run pages need.

    No secrets. `checks` carries the three first-run status rows (D1): the
    database answered because this call returned, the local model is
    configured when a provider resolves, and containers are the caller's own
    `/healthz` probe.
    """
    try:
        state = install.install_state()
    except install.InstallError:
        raise HTTPException(503, "install store unavailable") from None
    return {
        **state.public(),
        "business_slug": install.business_slug(),
        "vertical": install.business_vertical(),
        "checks": _first_run_checks(),
    }


def _first_run_checks() -> dict[str, object]:
    """Non-secret readiness facts for the first-run banner."""
    model: dict[str, object] = {"configured": False, "provider": None}
    try:
        from src.providers.registry import get_registry

        status = get_registry().status()
        llm = status.get("llm") if isinstance(status, dict) else None
        if isinstance(llm, dict):
            model = {
                "configured": bool(llm.get("configured")),
                "provider": llm.get("provider"),
            }
    except Exception:  # noqa: BLE001 - the banner says "not configured" instead of failing
        pass
    return {"database": True, "model": model}


@router.post("/install/claim")
def claim_install(request: Request, _body: InstallClaimBody | None = None):
    """Claim the install for the signed-in user, or apply the signup policy.

    Idempotent: repeating the call for the owner returns the same tenant.
    """
    actor = _actor(request)
    email = _profile_email(actor)
    try:
        result = install.claim_install(actor, email)
    except install.InstallError:
        raise HTTPException(503, "install store unavailable") from None

    status = str(result.get("status") or "")
    if status in ("owner", "staff"):
        return JSONResponse({**result, "tenant_id": result.get("tenant_id")}, status_code=200)
    if status == "disabled":
        return JSONResponse(
            {"detail": result.get("message") or install.DISABLED_MESSAGE,
             "code": "signup_disabled", "status": status},
            status_code=403,
        )
    if status == "needs_email":
        return JSONResponse(
            {"detail": result.get("message"), "code": "email_not_verified", "status": status},
            status_code=403,
        )
    if status == "refused":
        return JSONResponse(
            {"detail": result.get("message") or install.REFUSAL_MESSAGE,
             "code": "install_claimed", "status": status},
            status_code=403,
        )
    return JSONResponse(
        {"detail": "The install could not be claimed. Try again.",
         "code": "claim_failed", "status": status or "unknown"},
        status_code=409,
    )


@router.get("/invite/{token}")
def invite_preview(token: str):
    """Public preview for /invite/<token>. Never exposes the token hash."""
    if len(token or "") < 20 or len(token) > 200:
        raise HTTPException(404, "invitation unavailable")
    try:
        found = install.verify_invite_token(token)
    except install.InstallError:
        raise HTTPException(503, "install store unavailable") from None
    if found.get("status") != "pending":
        raise HTTPException(404, "invitation unavailable")
    email = str(found.get("email") or "")
    local, _, domain = email.partition("@")
    masked = (local[:1] + "***@" + domain) if local and domain else ""
    return {
        "status": "pending",
        "business": found.get("business"),
        "invited_email": masked,
    }


@router.post("/invite/{token}/accept")
def accept_invite(token: str, request: Request):
    """Bind the signed-in user to the invited tenant. The token is single use."""
    actor = _actor(request)
    if len(token or "") < 20 or len(token) > 200:
        raise HTTPException(404, "invitation unavailable")
    try:
        found = install.verify_invite_token(token)
    except install.InstallError:
        raise HTTPException(503, "install store unavailable") from None
    if found.get("status") != "pending":
        raise HTTPException(404, "invitation unavailable")

    invited_email = str(found.get("email") or "").strip().lower()
    verified = _profile_email(actor).strip().lower()
    if not verified or verified != invited_email:
        raise HTTPException(403, "sign in with the invited email address")

    digest = install.hash_invite_token(token)
    sql = f"""
        WITH target AS (
          SELECT m.id, m.tenant_id, t.name AS business
            FROM public.tenant_staff m
            JOIN public.tenants t ON t.id = m.tenant_id
           WHERE m.invite_token_hash = {db.sql_literal(digest)}
             AND m.state = 'invited'
             AND t.status <> 'deleted'
             AND (m.invite_expires_at IS NULL OR m.invite_expires_at > now())
           FOR UPDATE OF m
        ), accepted AS (
          UPDATE public.tenant_staff m
             SET state = 'active', user_id = '{actor}'::uuid, accepted_at = now(),
                 invite_token_hash = NULL, invite_expires_at = NULL, revoked_at = NULL
            FROM target
           WHERE m.id = target.id
             AND lower(m.email) = {db.sql_literal(invited_email)}
             AND NOT EXISTS (SELECT 1 FROM public.tenants t
                              WHERE t.owner_id = '{actor}'::uuid AND t.status <> 'deleted')
             AND NOT EXISTS (SELECT 1 FROM public.tenant_staff x
                              WHERE x.user_id = '{actor}'::uuid AND x.state = 'active'
                                AND x.id <> m.id)
          RETURNING m.tenant_id, target.business
        )
        SELECT coalesce(json_build_object('status','active','tenant_id',tenant_id,
               'business',business)::text,'{{}}') FROM accepted
    """
    try:
        result = _json(db.psql_service(sql))
    except Exception as exc:  # noqa: BLE001 - route boundary
        raise HTTPException(503, "install store unavailable") from exc
    if not result.get("status"):
        # The update guards refused: either the account already has access or the
        # invitation changed between the preview and this call.
        raise HTTPException(409, "this invitation cannot be accepted for this account")
    return {
        "status": "active",
        "tenant_id": result.get("tenant_id"),
        "business": result.get("business"),
        "role": "staff",
    }


@router.post("/install/invitations/{invitation_id}")
def invitation_link(request: Request, invitation_id: UUID):
    """Owner-only: issue a fresh single-use link for an invitation row.

    Reissuing replaces the previous token, so an old link stops working.
    """
    from src.tenant_staff_access import resolve_staff_access

    actor = resolve_staff_access(request)
    if actor.role != "owner":
        raise HTTPException(403, "owner access required")
    token, digest, expires = install.new_invite_token()
    sql = f"""
        WITH reissued AS (
          UPDATE public.tenant_staff m
             SET state = 'invited', user_id = NULL, invited_at = now(),
                 accepted_at = NULL, revoked_at = NULL,
                 invite_token_hash = {db.sql_literal(digest)},
                 invite_expires_at = to_timestamp({expires.timestamp()})
           WHERE m.id = {db.sql_literal(str(invitation_id))}::uuid
             AND m.tenant_id = {db.sql_literal(actor.tenant_id)}::uuid
             AND m.state <> 'active'
             AND EXISTS (SELECT 1 FROM public.tenants t
                          WHERE t.id = m.tenant_id
                            AND t.owner_id = {db.sql_literal(actor.user_id)}::uuid
                            AND t.status <> 'deleted')
          RETURNING m.id, m.email
        )
        SELECT coalesce(json_build_object('id', id, 'email', email)::text, '{{}}')
          FROM reissued
    """
    try:
        out = db.psql_service(sql)
    except Exception as exc:  # noqa: BLE001 - route boundary
        raise HTTPException(503, "install store unavailable") from exc
    row = _json(out)
    if not row.get("id"):
        raise HTTPException(409, "that account is already an active member")
    link = install.invite_link(token)
    business = _json(
        db.psql_service(
            "select coalesce(json_build_object('name',name)::text,'{}') "
            f"from public.tenants where id={db.sql_literal(actor.tenant_id)}::uuid limit 1"
        )
    )
    sent = install.send_invite_email(
        str(row.get("email") or ""),
        str(business.get("name") or install.business_name()),
        link,
    )
    return {
        "invite_url": link,
        "expires_at": expires.astimezone(timezone.utc).isoformat(),
        "email": row.get("email"),
        "email_sent": sent,
        "email_configured": install.email_delivery_configured(),
    }

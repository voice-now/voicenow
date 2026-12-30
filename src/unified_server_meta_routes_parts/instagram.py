"""Meta routes — manual Instagram DM (Page-linked Professional account) setup.

Owner-only endpoints for the manual wizard:

* ``GET  /api/integrations/meta/instagram`` — current binding (linked Page ID,
  Instagram Professional Account ID, webhook values, honest readiness; never a
  token echo);
* ``POST /api/integrations/meta/instagram/save`` — validate and encrypt the
  linked Page ID + Instagram Professional Account ID + Page access token;
  binding starts pending;
* ``POST /api/integrations/meta/instagram/verify`` — live Graph check of the
  Page <-> Instagram link, token ownership, permissions and Page subscription;
  only a fully ready binding becomes ``active``.

Instagram Login (without a Facebook Page) is explicitly out of scope for this
MVP; only Page-linked Professional accounts are accepted.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

import src.unified_server_meta_routes as _facade  # late-bound patch seam
from src import meta_hub, meta_social_channel, meta_social_setup

from src.unified_server_meta_routes_parts.common import (
    _json_object,
    router,
)
from src.unified_server_meta_routes_parts.messenger import _webhook_info

_ASSET_RE = re.compile(r"[0-9]{1,32}")


def _status_payload(request: Request, tenant_id: str) -> dict[str, Any]:
    status = meta_social_channel.public_status(tenant_id, "instagram")
    stored = status.get("verify_token")
    if not stored:
        try:
            stored = meta_social_channel.ensure_verify_token(tenant_id, "instagram")
        except HTTPException:
            stored = None
    webhook = _webhook_info(request, tenant_id, stored_token=stored)
    return {
        **status,
        "hub_configured": bool(meta_hub.hub_configured()),
        "webhook": webhook,
        "webhook_url": webhook["callback_url"],
        "webhook_ready": webhook["ready"],
    }


@router.get("/integrations/meta/instagram")
def instagram_status(request: Request) -> JSONResponse:
    actor = _facade._owner(request)
    return JSONResponse(
        _status_payload(request, actor.tenant_id),
        headers={"Cache-Control": "no-store"},
    )


@router.post("/integrations/meta/instagram/save")
async def instagram_save(request: Request) -> JSONResponse:
    actor = _facade._owner(request)
    data = await _json_object(request)
    page_id = data.get("page_id")
    ig_id = data.get("ig_id")
    if ig_id in (None, ""):
        ig_id = data.get("instagram_user_id")
    access_token = data.get("access_token")
    if not isinstance(page_id, str) or not page_id.strip():
        raise HTTPException(422, "invalid page_id")
    if not isinstance(ig_id, str) or not ig_id.strip():
        raise HTTPException(422, "invalid ig_id")
    if not isinstance(access_token, str) or not access_token.strip():
        raise HTTPException(422, "invalid access_token")
    status = meta_social_channel.save_binding(
        actor.tenant_id,
        channel="instagram",
        asset_id=ig_id,
        page_id=page_id,
        access_token=access_token,
        verify_token=data.get("verify_token"),
        display_name=data.get("display_name"),
        app_id=data.get("app_id"),
    )
    stored = status.get("verify_token")
    webhook = _webhook_info(request, actor.tenant_id, stored_token=stored)
    return JSONResponse(
        {
            **status,
            "saved": True,
            "webhook": webhook,
            "webhook_url": webhook["callback_url"],
            "webhook_ready": webhook["ready"],
        },
        headers={"Cache-Control": "no-store"},
    )


@router.post("/integrations/meta/instagram/verify")
def instagram_verify(request: Request) -> JSONResponse:
    actor = _facade._owner(request)
    status = meta_social_channel.public_status(actor.tenant_id, "instagram")
    if not status.get("connected"):
        raise HTTPException(404, "no Instagram binding to verify")
    page_id = str(status.get("page_id") or "").strip()
    if not _ASSET_RE.fullmatch(page_id):
        meta_social_channel.mark_binding_verified(
            actor.tenant_id, verified=False, channel="instagram"
        )
        raise HTTPException(409, "linked page_id missing; save Instagram credentials again")
    try:
        asset_id, token = meta_social_channel.channel_credentials(actor.tenant_id, "instagram")
    except HTTPException:
        meta_social_channel.mark_binding_verified(
            actor.tenant_id, verified=False, channel="instagram"
        )
        raise
    stored = status.get("verify_token")
    if not stored:
        try:
            stored = meta_social_channel.ensure_verify_token(actor.tenant_id, "instagram")
        except HTTPException:
            stored = None
    try:
        report = meta_social_setup.verify_social_setup(
            "instagram",
            asset_id,
            token,
            page_id=page_id,
            app_id=status.get("app_id"),
            verify_token=stored,
            subscribe=True,
            transport=_facade._graph_transport(),
        )
    except ValueError as exc:
        meta_social_channel.mark_binding_verified(
            actor.tenant_id, verified=False, channel="instagram"
        )
        raise HTTPException(422, str(exc)) from exc
    except Exception:
        meta_social_channel.mark_binding_verified(
            actor.tenant_id, verified=False, channel="instagram"
        )
        raise
    webhook = _webhook_info(request, actor.tenant_id, stored_token=stored)
    report["webhook"] = webhook
    report["webhook_ready"] = webhook["ready"]
    report["ready"] = bool(report.get("ok") and webhook["ready"])
    asset_step = report.get("asset") if isinstance(report.get("asset"), dict) else {}
    meta_social_channel.mark_binding_verified(
        actor.tenant_id,
        verified=bool(report["ready"]),
        channel="instagram",
        display_name=asset_step.get("name") if isinstance(asset_step.get("name"), str) else None,
    )
    return JSONResponse(report, headers={"Cache-Control": "no-store"})


__all__ = ["instagram_save", "instagram_status", "instagram_verify"]

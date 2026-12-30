"""Meta routes — manual Messenger (Meta Page) setup and verification.

Owner-only endpoints for the manual wizard:

* ``GET  /api/integrations/meta/messenger`` — current binding, webhook values
  and honest readiness (never a token echo);
* ``POST /api/integrations/meta/messenger/save`` — validate and encrypt the
  Page ID + Page access token; binding starts pending;
* ``POST /api/integrations/meta/messenger/verify`` — live Graph check of asset,
  token ownership, permissions and Page subscription; only a fully ready
  binding becomes ``active``.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

import src.unified_server_meta_routes as _facade  # late-bound patch seam
from src import meta_hub, meta_social_channel, meta_social_setup, meta_webhook_tokens
from src.meta_onboarding.verify import looks_public

from src.unified_server_meta_routes_parts.common import (
    _app_secret_configured,
    _configured_public_base_url,
    _json_object,
    _verify_token,
    _webhook_url,
    router,
)


def _webhook_info(
    request: Request,
    tenant_id: str,
    *,
    stored_token: str | None = None,
) -> dict[str, Any]:
    callback = _webhook_url(request)
    token = (stored_token or "").strip() or None
    if token is None:
        try:
            entry = meta_webhook_tokens.current(tenant_id)
            token = str((entry or {}).get("token") or "").strip() or None
        except HTTPException:
            token = None
    app_secret = _app_secret_configured(tenant_id)
    public = bool(looks_public(callback))
    return {
        "callback_url": callback,
        "verify_token": token,
        "verify_token_provisioned": bool(token),
        "env_fallback_configured": bool(_verify_token().strip()),
        "app_secret_configured": bool(app_secret),
        "origin_configured": bool(_configured_public_base_url()),
        "https_callback": callback.startswith("https://"),
        "public_callback": public,
        "ready": bool(app_secret and token and public),
    }


def _status_payload(request: Request, tenant_id: str) -> dict[str, Any]:
    status = meta_social_channel.public_status(tenant_id, "messenger")
    stored = status.get("verify_token")
    if not stored:
        try:
            stored = meta_social_channel.ensure_verify_token(tenant_id, "messenger")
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


@router.get("/integrations/meta/messenger")
def messenger_status(request: Request) -> JSONResponse:
    actor = _facade._owner(request)
    return JSONResponse(
        _status_payload(request, actor.tenant_id),
        headers={"Cache-Control": "no-store"},
    )


@router.post("/integrations/meta/messenger/save")
async def messenger_save(request: Request) -> JSONResponse:
    actor = _facade._owner(request)
    data = await _json_object(request)
    page_id = data.get("page_id")
    access_token = data.get("access_token")
    if not isinstance(page_id, str) or not page_id.strip():
        raise HTTPException(422, "invalid page_id")
    if not isinstance(access_token, str) or not access_token.strip():
        raise HTTPException(422, "invalid access_token")
    status = meta_social_channel.save_binding(
        actor.tenant_id,
        channel="messenger",
        asset_id=page_id,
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


@router.post("/integrations/meta/messenger/verify")
def messenger_verify(request: Request) -> JSONResponse:
    actor = _facade._owner(request)
    status = meta_social_channel.public_status(actor.tenant_id, "messenger")
    if not status.get("connected"):
        raise HTTPException(404, "no Messenger binding to verify")
    try:
        asset_id, token = meta_social_channel.channel_credentials(actor.tenant_id, "messenger")
    except HTTPException:
        meta_social_channel.mark_binding_verified(
            actor.tenant_id, verified=False, channel="messenger"
        )
        raise
    stored = status.get("verify_token")
    if not stored:
        try:
            stored = meta_social_channel.ensure_verify_token(actor.tenant_id, "messenger")
        except HTTPException:
            stored = None
    try:
        report = meta_social_setup.verify_social_setup(
            "messenger",
            asset_id,
            token,
            app_id=status.get("app_id"),
            verify_token=stored,
            subscribe=True,
            transport=_facade._graph_transport(),
        )
    except Exception:
        meta_social_channel.mark_binding_verified(
            actor.tenant_id, verified=False, channel="messenger"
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
        channel="messenger",
        display_name=asset_step.get("name") if isinstance(asset_step.get("name"), str) else None,
    )
    return JSONResponse(report, headers={"Cache-Control": "no-store"})


__all__ = ["messenger_save", "messenger_status", "messenger_verify"]

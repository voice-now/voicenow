"""Meta routes — the BYO credential save/verify flow and the setup report.

Imported by :mod:`src.unified_server_meta_routes`; see the package docstring of
:mod:`src.unified_server_meta_routes_parts` for the split layout.
"""
from __future__ import annotations

import hmac
from typing import Any

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

import src.unified_server_meta_routes as _facade  # late-bound patch seam
from src import meta_channel, meta_graph_setup, meta_webhook_tokens

from src.unified_server_meta_routes_parts.common import (
    _app_secret_configured,
    _configured_public_base_url,
    _json_object,
    _verify_token,
    _verify_token_check,
    _webhook_env_ready,
    _webhook_url,
    router,
)

@router.post("/integrations/meta/byo/save")
async def byo_save(request: Request) -> dict[str, Any]:
    """Save self-hosted BYO Meta credentials for the owner (never echoes tokens)."""
    actor = _facade._owner(request)
    data = await _json_object(request)
    app_id = data.get("app_id")
    waba_id = data.get("waba_id")
    phone_number_id = data.get("phone_number_id")
    access_token = data.get("access_token")
    verify_token = data.get("verify_token")
    mode = data.get("mode", "standard")
    if not all(
        isinstance(value, str) and value.strip()
        for value in (app_id, waba_id, phone_number_id, access_token)
    ):
        raise HTTPException(422, "invalid BYO Meta credentials")
    if verify_token is not None and not isinstance(verify_token, str):
        raise HTTPException(422, "invalid verify_token")
    if not isinstance(mode, str):
        raise HTTPException(422, "invalid official onboarding mode")

    status = meta_channel.save_byo_binding(
        actor.tenant_id,
        app_id=app_id,
        waba_id=waba_id,
        phone_number_id=phone_number_id,
        access_token=access_token,
        verify_token=verify_token,
        mode=mode,
    )
    stored = meta_channel.byo_metadata(actor.tenant_id) or {}
    provided = verify_token if verify_token is not None else stored.get("verify_token")
    return {
        **status,
        "saved": True,
        "webhook_url": _webhook_url(request),
        "webhook_ready": _webhook_env_ready(actor.tenant_id),
        "verify_token_check": _verify_token_check(provided),
    }


@router.post("/integrations/meta/byo/verify")
def byo_verify(request: Request) -> dict[str, Any]:
    """Verify the bound phone with Meta Graph API and report webhook readiness."""
    actor = _facade._owner(request)
    metadata = meta_channel.byo_metadata(actor.tenant_id)
    if not metadata:
        raise HTTPException(404, "no Meta binding to verify")
    _, phone_number_id, token = meta_channel.channel_credentials(actor.tenant_id)

    verified = False
    phone_number: str | None = None
    verified_name: str | None = None
    quality_rating: str | None = None
    detail = ""
    try:
        profile = _facade._fetch_phone_profile(phone_number_id, token)
    except httpx.HTTPStatusError as exc:
        detail = f"Meta Graph API rejected the credentials (HTTP {exc.response.status_code})"
    except (httpx.HTTPError, ValueError):
        detail = "Meta Graph API could not be reached"
    else:
        phone_number = profile.get("display_phone_number")
        verified_name = profile.get("verified_name")
        quality_rating = profile.get("quality_rating")
        verified = bool(phone_number or verified_name)
        if not verified:
            detail = "Meta Graph API returned no phone profile"

    webhook_ready = _webhook_env_ready(actor.tenant_id)
    stored_verify = metadata.get("verify_token")
    server_verify = _verify_token().strip()
    verify_token_match = bool(
        stored_verify
        and server_verify
        and hmac.compare_digest(str(stored_verify).strip().encode(), server_verify.encode())
    )
    if verified and not webhook_ready:
        detail = detail or "Phone verified, but the server webhook secrets are not configured"
    meta_channel.mark_binding_verified(
        actor.tenant_id, verified=bool(verified and webhook_ready and verify_token_match)
    )
    return {
        "verified": verified,
        "phone_number": phone_number,
        "verified_name": verified_name,
        "quality_rating": quality_rating,
        "webhook_ready": webhook_ready,
        "verify_token_match": verify_token_match,
        "webhook_url": _webhook_url(request),
        "detail": detail,
    }


def _setup_report(
    tenant_id: str,
    *,
    subscribe: bool,
    transport: httpx.BaseTransport | None,
) -> dict[str, Any]:
    """Run the Graph setup checks for the bound channel (token stays backend-side)."""
    metadata = meta_channel.byo_metadata(tenant_id)
    if not metadata:
        raise HTTPException(404, "no Meta binding to verify")
    waba_id, phone_number_id, token = meta_channel.channel_credentials(tenant_id)
    try:
        return meta_graph_setup.verify_setup(
            waba_id=waba_id,
            phone_number_id=phone_number_id,
            token=token,
            app_id=metadata.get("app_id"),
            subscribe=subscribe,
            transport=transport,
        )
    except ValueError:
        raise HTTPException(422, "invalid Meta channel binding") from None


def _webhook_setup(request: Request, tenant_id: str, *, provision: bool) -> dict[str, Any]:
    """Callback URL + tenant verify token the owner must paste into Meta."""
    entry = (
        meta_webhook_tokens.provision(tenant_id)
        if provision
        else meta_webhook_tokens.current(tenant_id)
    )
    tenant_token = entry["token"] if entry else None
    env_token = _verify_token().strip()
    app_secret_configured = _app_secret_configured(tenant_id)
    return {
        "callback_url": _webhook_url(request),
        "verify_token": tenant_token,
        "verify_token_provisioned": bool(tenant_token),
        "env_fallback_configured": bool(env_token),
        "app_secret_configured": app_secret_configured,
        "origin_configured": bool(_configured_public_base_url()),
        "ready": bool(app_secret_configured and (tenant_token or env_token)),
    }


def _setup_response(
    request: Request,
    report: dict[str, Any],
    tenant_id: str,
    *,
    provision: bool,
) -> JSONResponse:
    webhook = _webhook_setup(request, tenant_id, provision=provision)
    report["webhook"] = webhook
    report["webhook_ready"] = webhook["ready"]
    report["ready"] = bool(report["ok"] and webhook["ready"])
    return JSONResponse(report, headers={"Cache-Control": "no-store"})


@router.post("/integrations/meta/verify")
def verify_meta_setup(request: Request) -> JSONResponse:
    """Subscribe the app to the WABA and report number, subscription and webhook state.

    Owner-only, idempotent: re-running it is the Re-check action and always
    returns the same report shape (only ``checked_at`` moves).
    """
    actor = _facade._owner(request)
    try:
        report = _setup_report(actor.tenant_id, subscribe=True, transport=_facade._graph_transport())
    except Exception:
        meta_channel.mark_binding_verified(actor.tenant_id, verified=False)
        raise
    response = _setup_response(request, report, actor.tenant_id, provision=True)
    meta_channel.mark_binding_verified(actor.tenant_id, verified=bool(report.get("ready")))
    return response


@router.get("/integrations/meta/graph-status")
def meta_graph_status(request: Request) -> JSONResponse:
    """Read-only Graph status for the panel to poll (no subscribe, no writes)."""
    actor = _facade._owner(request)
    report = _setup_report(actor.tenant_id, subscribe=False, transport=_facade._graph_transport())
    return _setup_response(request, report, actor.tenant_id, provision=False)

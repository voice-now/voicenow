"""First-run onboarding API for the one-paste WhatsApp wizard.

Ten routes under ``/api/meta/onboarding``, all owner-only and all idempotent for
their stage: calling one twice reports the current truth instead of writing a
second binding, webhook or state row. Every failure carries a plain sentence
and a next action, never a raw Graph error.

The access token, App secret and PIN never appear in a response or a log line.
Ids are masked as ``…1234``.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from src.meta_onboarding import service, state as state_mod
from src.tenant_staff_access import resolve_staff_access

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/meta/onboarding", tags=["meta-onboarding"])

NO_STORE = {"Cache-Control": "no-store"}


def _owner(request: Request):
    if os.environ.get("VN_TENANT_RUNTIME") == "1":
        raise HTTPException(403, "gateway required")
    actor = resolve_staff_access(request)
    if actor.role != "owner":
        raise HTTPException(403, "owner access required")
    return actor


async def _body(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except ValueError as exc:
        raise HTTPException(400, "invalid json") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise HTTPException(422, "invalid request body")
    return data


def _respond(payload: dict[str, Any]) -> JSONResponse:
    return JSONResponse(payload, headers=NO_STORE)


def _failure(exc: Exception) -> JSONResponse:
    """Map one service failure to a sentence plus a next action."""
    if isinstance(exc, service.ServiceError):
        return JSONResponse(exc.public(), status_code=exc.status_code, headers=NO_STORE)
    if isinstance(exc, state_mod.StateError):
        return JSONResponse(
            {"detail": str(exc), "next_step": "Finish the step before this one, then try again.", "kind": "wrong_stage"},
            status_code=409,
            headers=NO_STORE,
        )
    if isinstance(exc, state_mod.StateStoreUnavailable):
        return JSONResponse(
            {
                "detail": "The onboarding store could not be read.",
                "next_step": "Check that the database is running, then try again.",
                "kind": "store_unavailable",
            },
            status_code=503,
            headers=NO_STORE,
        )
    log.warning("meta onboarding step failed: %s", type(exc).__name__)
    return JSONResponse(
        {
            "detail": "The step could not be completed.",
            "next_step": "Try again once, then check the API log for the error.",
            "kind": "unexpected_error",
        },
        status_code=500,
        headers=NO_STORE,
    )


@router.get("/state")
def get_state(request: Request) -> JSONResponse:
    """Stage, what is missing, token expiry, public URL and masked ids."""
    actor = _owner(request)
    try:
        return _respond(service.state(actor.tenant_id))
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


@router.get("/status")
def get_status(request: Request) -> JSONResponse:
    """The D10 status card: connected, not connected, or token expiring."""
    actor = _owner(request)
    try:
        return _respond(service.status(actor.tenant_id))
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


@router.post("/secrets")
async def post_secrets(request: Request) -> JSONResponse:
    """Validate, prove and store the three values, encrypted."""
    actor = _owner(request)
    data = await _body(request)
    try:
        return _respond(
            service.save_secrets(
                actor.tenant_id,
                data.get("app_id"),
                data.get("app_secret"),
                data.get("token"),
            )
        )
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


@router.post("/discover")
async def post_discover(request: Request) -> JSONResponse:
    """Try the four discovery paths and return the candidates plus the path."""
    actor = _owner(request)
    data = await _body(request)
    try:
        return _respond(
            service.discover(
                actor.tenant_id,
                phone_number_id=(str(data.get("phone_number_id") or "").strip() or None),
            )
        )
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


@router.post("/bind")
async def post_bind(request: Request) -> JSONResponse:
    """Save the account and number for this business."""
    actor = _owner(request)
    data = await _body(request)
    try:
        return _respond(service.bind(actor.tenant_id, data.get("waba_id"), data.get("phone_number_id")))
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


@router.post("/link")
def post_link(request: Request) -> JSONResponse:
    """Subscribe the app to the account and read the edge back."""
    actor = _owner(request)
    try:
        return _respond(service.link(actor.tenant_id))
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


@router.post("/webhook")
def post_webhook(request: Request) -> JSONResponse:
    """Register the webhook, but only after our own handshake answers."""
    actor = _owner(request)
    try:
        return _respond(service.register_webhook(actor.tenant_id))
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


@router.post("/register-number")
async def post_register_number(request: Request) -> JSONResponse:
    """Register the Cloud API number once. The PIN is never stored or logged."""
    actor = _owner(request)
    data = await _body(request)
    try:
        return _respond(service.register_number(actor.tenant_id, data.get("pin")))
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


@router.post("/prove")
def post_prove(request: Request) -> JSONResponse:
    """Poll our own inbox for the inbound message that proves the setup."""
    actor = _owner(request)
    try:
        return _respond(service.prove_inbound(actor.tenant_id))
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


@router.post("/reset")
def post_reset(request: Request) -> JSONResponse:
    """Back to idle, keeping the token and the audit trail."""
    actor = _owner(request)
    try:
        return _respond(service.reset(actor.tenant_id))
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


@router.post("/skip")
async def post_skip(request: Request) -> JSONResponse:
    """Record the D2 or D5 skip so the person is not forced again."""
    actor = _owner(request)
    data = await _body(request)
    try:
        return _respond(service.skip(actor.tenant_id, str(data.get("scope") or "")))
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


@router.post("/disconnect")
def post_disconnect(request: Request) -> JSONResponse:
    """Remove the stored credentials and binding; keep the audit trail."""
    actor = _owner(request)
    try:
        return _respond(service.disconnect(actor.tenant_id))
    except Exception as exc:  # noqa: BLE001 - mapped below
        return _failure(exc)


__all__ = ["router"]

"""Meta routes — optional Hub-forwarded binding and handoff.

Imported by :mod:`src.unified_server_meta_routes`; see the package docstring of
:mod:`src.unified_server_meta_routes_parts` for the split layout.

The external Meta Hub lets a user finish Meta's embedded signup on one page and
then forwards the result here. Two endpoints make that safe:

* ``POST /api/integrations/meta/hub-bind`` — authenticated **only** by
  ``X-VoiceNow-Hub-Signature`` (shared secret, replay window). No dashboard
  session is involved, so the route is exempt from the JWT middleware; it is
  fail-closed with 403 whenever hub mode is unconfigured or the MAC is wrong.
* ``GET /api/integrations/meta/hub-handoff`` — owner-authenticated link that
  sends the signed-in user to the Hub's connect screen with a short-lived,
  signed tenant handoff (no token ever appears in a URL).

Direct BYO Meta onboarding is untouched and remains the default.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

import src.unified_server_meta_routes as _facade  # late-bound patch seam
from src import meta_channel, meta_hub

from src.unified_server_meta_routes_parts.common import (
    _configured_public_base_url,
    _raw_body,
    router,
)


def _uuid_or_422(value: Any, field: str) -> str:
    try:
        return meta_channel.tenant_uuid(str(value or "").strip())
    except (ValueError, TypeError):
        raise HTTPException(422, f"invalid {field}") from None


def _optional_text(value: Any, field: str, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > limit:
        raise HTTPException(422, f"invalid {field}")
    text = value.strip()
    return text or None


@router.post("/integrations/meta/hub-bind")
async def hub_bind(request: Request) -> dict[str, Any]:
    """Upsert the encrypted channel binding the external Hub completed.

    Fail-closed order: configuration, then the HMAC over the raw body, and
    only then JSON parsing. An unconfigured or unsigned request never touches
    the credential store.
    """
    secret = meta_hub.hub_secret()
    if not meta_hub.hub_configured() or not secret:
        raise HTTPException(403, "hub forwarding is not configured")
    raw = await _raw_body(request)
    header = request.headers.get(meta_hub.HUB_SIGNATURE_HEADER, "")
    if not meta_hub.verify_hub_signature(raw, header, secret):
        raise HTTPException(403, "invalid hub signature")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(400, "invalid json") from exc
    if not isinstance(data, dict):
        raise HTTPException(422, "invalid request body")

    tenant_id = _uuid_or_422(data.get("tenant_id"), "tenant_id")
    waba_id = _optional_text(data.get("waba_id"), "waba_id", 32)
    phone_number_id = _optional_text(data.get("phone_number_id"), "phone_number_id", 32)
    access_token = _optional_text(data.get("access_token"), "access_token", 4096)
    if not waba_id or not phone_number_id or not access_token:
        raise HTTPException(422, "invalid hub binding")
    mode = data.get("mode")
    if mode is not None and not isinstance(mode, str):
        raise HTTPException(422, "invalid official onboarding mode")

    status = meta_channel.save_hub_binding(
        tenant_id,
        waba_id=waba_id,
        phone_number_id=phone_number_id,
        access_token=access_token,
        app_id=_optional_text(data.get("app_id"), "app_id", 32),
        verify_token=_optional_text(data.get("verify_token"), "verify_token", 256),
        mode=mode or "standard",
    )
    request.state.audit_detail = {
        "source": "meta_hub",
        "tenant_id": tenant_id,
        "phone_number_id": phone_number_id,
        "waba_id": waba_id,
    }
    return {
        "bound": True,
        "channel": "whatsapp",
        "tenant_id": tenant_id,
        "waba_id": waba_id,
        "phone_number_id": phone_number_id,
        "connected": bool(status.get("connected")),
    }


@router.get("/integrations/meta/hub-handoff")
def hub_handoff(request: Request) -> JSONResponse:
    """Owner-only short-lived link to the Hub's 1-Click connect screen."""
    actor = _facade._owner(request)
    if not meta_hub.hub_configured():
        raise HTTPException(404, "hub forwarding is not configured")
    expires_at = int(time.time()) + meta_hub.HANDOFF_TTL_SECONDS
    return_to = _configured_public_base_url()
    url = meta_hub.handoff_url(
        tenant_id=actor.tenant_id,
        owner_id=actor.user_id,
        expires_at=expires_at,
        return_to=return_to,
    )
    if not url:
        raise HTTPException(404, "hub forwarding is not configured")
    return JSONResponse(
        {
            "configured": True,
            "url": url,
            "expires_at": datetime.fromtimestamp(expires_at, tz=timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
            "expires_in": meta_hub.HANDOFF_TTL_SECONDS,
        },
        headers={"Cache-Control": "no-store"},
    )


__all__ = ["hub_bind", "hub_handoff", "router"]

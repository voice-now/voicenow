"""Meta routes — optional Hub-forwarded binding and handoff.

Imported by :mod:`src.unified_server_meta_routes`; see the package docstring of
:mod:`src.unified_server_meta_routes_parts` for the split layout.

The external Meta Hub lets a user finish Meta's embedded signup on one page and
then forwards the result here. Two endpoints make that safe:

* ``POST /api/integrations/meta/hub-bind`` — authenticated **only** by
  ``X-VoiceNow-Hub-Signature`` (shared secret, replay window). No dashboard
  session is involved, so the route is exempt from the JWT middleware; it is
  fail-closed with 403 whenever hub mode is unconfigured or the MAC is wrong.
  The Hub identifies the workspace by id/slug and ships the provider access
  token in a Fernet envelope derived from the shared secret; the plaintext
  token is only ever handed to :func:`src.meta_channel.save_hub_binding`.
* ``GET /api/integrations/meta/hub-handoff`` — owner-authenticated link that
  sends the signed-in user to the Hub's connect screen with a short-lived
  ``vnh1`` token (no token ever appears in a URL as plaintext credentials).

Direct BYO Meta onboarding is untouched and remains the default.
"""
from __future__ import annotations

import json
import os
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

# The Hub only forwards WhatsApp credentials today; other channels are reserved
# for later releases and must be refused instead of stored as WhatsApp.
_HUB_CHANNELS = ("whatsapp",)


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


def _require_text(value: Any, field: str, limit: int) -> str:
    text = _optional_text(value, field, limit)
    if not text:
        raise HTTPException(422, f"invalid {field}")
    return text


def _config_error(field: str) -> HTTPException:
    return HTTPException(503, f"{field} is invalid")


def _workspace_id_or_503(tenant_id: str) -> str:
    """``META_HUB_WORKSPACE_ID`` when set, else the lowercased tenant UUID."""
    configured = os.environ.get("META_HUB_WORKSPACE_ID", "").strip()
    try:
        return meta_hub.normalize_workspace_id(configured or tenant_id)
    except ValueError:
        raise _config_error("META_HUB_WORKSPACE_ID") from None


def _workspace_origin_or_503(request: Request) -> str:
    """Exact origin registered with the Hub for this workspace.

    ``META_HUB_WORKSPACE_ORIGIN`` wins because it lets an operator pin the
    public URL the Hub registered even when the reverse proxy rewrites hosts;
    otherwise the same public base URL used by the webhook panel is used. Only
    when neither is configured does the request origin apply, which keeps local
    installs working without extra setup.
    """
    pinned = os.environ.get("META_HUB_WORKSPACE_ORIGIN", "").strip()
    if pinned:
        origin = meta_hub.workspace_origin(pinned)
        if not origin:
            raise _config_error("META_HUB_WORKSPACE_ORIGIN")
        return origin
    origin = meta_hub.workspace_origin(_configured_public_base_url())
    if origin:
        return origin
    try:
        origin = meta_hub.workspace_origin(f"{request.url.scheme}://{request.url.netloc}")
    except (AttributeError, ValueError):  # pragma: no cover - defensive
        origin = ""
    if not origin:
        raise HTTPException(503, "hub workspace origin is not configured")
    return origin


def _hub_tenant_id(data: dict[str, Any]) -> str:
    """Resolve the tenant from ``tenant_id`` or a Hub ``workspace_id``.

    A workspace id may be the tenant UUID itself or the operator's slug; only a
    slug configured as ``META_HUB_WORKSPACE_ID`` can be mapped, and it needs
    ``META_HUB_DEFAULT_TENANT_ID`` (or ``WEBCHAT_TENANT_ID``) as its target.
    """
    explicit = data.get("tenant_id")
    if explicit is not None:
        return _uuid_or_422(explicit, "tenant_id")
    workspace = data.get("workspace_id")
    if workspace is None:
        raise HTTPException(422, "invalid tenant_id")
    text = str(workspace).strip()
    try:
        return meta_channel.tenant_uuid(text)
    except (ValueError, TypeError):
        pass
    configured = os.environ.get("META_HUB_WORKSPACE_ID", "").strip().lower()
    if configured and text.lower() == configured:
        for name in ("META_HUB_DEFAULT_TENANT_ID", "WEBCHAT_TENANT_ID"):
            candidate = os.environ.get(name, "").strip()
            if not candidate:
                continue
            try:
                return meta_channel.tenant_uuid(candidate)
            except (ValueError, TypeError):
                continue
    raise HTTPException(422, "unknown hub workspace")


def _hub_access_token(data: dict[str, Any], secret: str) -> str:
    """Decrypt the Hub's Fernet envelope, or read the legacy plaintext field.

    The envelope is authenticated by the request signature already, but it is
    still checked field by field: a mismatch means the Hub mixed two deliveries
    and storing the token would bind the wrong phone number.
    """
    envelope = data.get("credentials")
    if envelope is None:
        return _require_text(data.get("access_token"), "access_token", 4096)
    ciphertext = _require_text(envelope, "credentials", 8192)
    credentials_key = data.get("credentials_key", meta_hub.HUB_CREDENTIALS_KEY)
    if credentials_key != meta_hub.HUB_CREDENTIALS_KEY:
        raise HTTPException(422, "unsupported hub credentials key")
    try:
        document = meta_hub.decrypt_hub_credentials(ciphertext, secret)
    except meta_hub.HubCredentialsError:
        raise HTTPException(422, "invalid hub credentials") from None
    inner_channel = document.get("channel")
    if inner_channel is not None and str(inner_channel).strip().lower() not in _HUB_CHANNELS:
        raise HTTPException(422, "hub credentials channel mismatch")
    outer_asset = _optional_text(data.get("asset_id"), "asset_id", 32)
    inner_asset = document.get("asset_id")
    if (
        inner_asset is not None
        and outer_asset is not None
        and str(inner_asset).strip() != outer_asset
    ):
        raise HTTPException(422, "hub credentials mismatch")
    return _require_text(document.get("access_token"), "access_token", 4096)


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

    channel = data.get("channel")
    if channel is not None:
        if not isinstance(channel, str) or channel.strip().lower() not in _HUB_CHANNELS:
            raise HTTPException(422, "unsupported hub channel")

    tenant_id = _hub_tenant_id(data)
    waba_id = _optional_text(data.get("waba_id"), "waba_id", 32)
    phone_number_id = _optional_text(data.get("phone_number_id"), "phone_number_id", 32)
    access_token = _hub_access_token(data, secret)
    if not waba_id or not phone_number_id or not access_token:
        raise HTTPException(422, "invalid hub binding")
    mode = data.get("mode")
    if mode is not None and (not isinstance(mode, str) or mode not in meta_channel.MODES):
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
def hub_handoff(request: Request, mode: str = "standard") -> JSONResponse:
    """Owner-only short-lived ``vnh1`` link to the Hub's 1-Click connect screen."""
    actor = _facade._owner(request)
    if not meta_hub.hub_configured():
        raise HTTPException(404, "hub forwarding is not configured")
    if mode not in meta_hub.HANDOFF_MODES:
        raise HTTPException(422, "unsupported hub mode")
    workspace_id = _workspace_id_or_503(str(actor.tenant_id))
    workspace_origin = _workspace_origin_or_503(request)
    expires_at = int(time.time()) + meta_hub.HANDOFF_TTL_SECONDS
    url = meta_hub.handoff_url(
        workspace_id=workspace_id,
        workspace_origin=workspace_origin,
        mode=mode,
        expires_at=expires_at,
    )
    if not url:
        raise HTTPException(404, "hub forwarding is not configured")
    return JSONResponse(
        {
            "configured": True,
            "url": url,
            "workspace_id": workspace_id,
            "mode": mode,
            "expires_at": datetime.fromtimestamp(expires_at, tz=timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
            "expires_in": meta_hub.HANDOFF_TTL_SECONDS,
        },
        headers={"Cache-Control": "no-store"},
    )


__all__ = ["hub_bind", "hub_handoff", "router"]

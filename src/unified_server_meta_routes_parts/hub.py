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
  ``vnh1`` token (``mode=standard|coexistence|social``; no token ever appears
  in a URL as plaintext credentials).
* ``GET /api/integrations/meta/hub-social/status`` — owner-authenticated
  Social lifecycle proxy. It mints a short-lived workspace-signed ``vna1``
  action token, calls the Hub's ``POST /api/integrations/social/status`` and
  merges the sanitized, secret-free route state with the local binding state.
* ``POST /api/integrations/meta/hub-social/disconnect`` — owner-authenticated
  signed disconnect for one Hub-owned social route; clears the local binding
  and token only after the Hub confirms (or reports the route is already gone),
  never touching WhatsApp or unrelated channels.

Direct BYO Meta onboarding is untouched and remains the default.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

import src.unified_server_meta_routes as _facade  # late-bound patch seam
from src import meta_channel, meta_hub, meta_social_channel
from src.meta_graph_setup.config import is_valid_access_token

from src.unified_server_meta_routes_parts.common import (
    _configured_public_base_url,
    _json_object,
    _raw_body,
    router,
)

# The Hub forwards WhatsApp and Managed Cloud Social (Messenger + Page-linked
# Instagram DM) credentials. Any other channel is refused instead of being
# stored under a supported one.
_HUB_CHANNELS = ("whatsapp", "messenger", "instagram")
_SOCIAL_CHANNELS = ("messenger", "instagram")
_ASSET_RE = re.compile(r"[0-9]{1,32}")
_ONBOARDING_SOURCES = ("hub", "tech_provider")
_SOCIAL_ROUTE_STATUSES = (
    "active",
    "pending_bind",
    "bind_failed",
    "disabled",
    "reauth_required",
    "expired",
    "unknown",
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


def _hub_credentials_document(
    data: dict[str, Any],
    secret: str,
    *,
    channel: str | None,
    require_envelope: bool,
) -> tuple[str, dict[str, Any] | None]:
    """Return ``(access_token, decrypted_document_or_None)``.

    The envelope is authenticated by the request signature already, but it is
    still checked field by field: a mismatch means the Hub mixed two deliveries
    and storing the token would bind the wrong asset.
    """
    envelope = data.get("credentials")
    if envelope is None:
        if require_envelope:
            raise HTTPException(422, "invalid hub credentials")
        return _require_text(data.get("access_token"), "access_token", 4096), None
    ciphertext = _require_text(envelope, "credentials", 8192)
    credentials_key = data.get("credentials_key", meta_hub.HUB_CREDENTIALS_KEY)
    if credentials_key != meta_hub.HUB_CREDENTIALS_KEY:
        raise HTTPException(422, "unsupported hub credentials key")
    try:
        document = meta_hub.decrypt_hub_credentials(ciphertext, secret)
    except meta_hub.HubCredentialsError:
        raise HTTPException(422, "invalid hub credentials") from None
    inner_channel = document.get("channel")
    expected_channel = channel or "whatsapp"
    if (
        inner_channel is not None
        and str(inner_channel).strip().lower() != expected_channel
    ):
        raise HTTPException(422, "hub credentials channel mismatch")
    outer_asset = _optional_text(data.get("asset_id"), "asset_id", 32)
    inner_asset = document.get("asset_id")
    if (
        inner_asset is not None
        and outer_asset is not None
        and str(inner_asset).strip() != outer_asset
    ):
        raise HTTPException(422, "hub credentials mismatch")
    return _require_text(document.get("access_token"), "access_token", 4096), document


def _hub_access_token(data: dict[str, Any], secret: str) -> str:
    channel = data.get("channel")
    normalized = (
        channel.strip().lower() if isinstance(channel, str) and channel.strip() else None
    )
    token, _document = _hub_credentials_document(
        data,
        secret,
        channel=normalized,
        require_envelope=False,
    )
    return token


def _numeric_asset(value: Any, field: str) -> str:
    text = _require_text(value, field, 32)
    if not _ASSET_RE.fullmatch(text):
        raise HTTPException(422, f"invalid {field}")
    return text


def _optional_expiry(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 64:
        raise HTTPException(422, "invalid token_expires_at")
    text = value.strip()
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, "invalid token_expires_at") from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return (
        moment.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _hub_scopes(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 64:
        raise HTTPException(422, "invalid granted_scopes")
    scopes: set[str] = set()
    for item in value:
        if (
            not isinstance(item, str)
            or not item.strip()
            or len(item) > 128
            or any(ord(char) < 32 or ord(char) == 127 for char in item)
            or any(char.isspace() for char in item.strip())
        ):
            raise HTTPException(422, "invalid granted_scopes")
        scopes.add(item.strip())
    return sorted(scopes)


def _hub_label(value: Any, field: str, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 256:
        raise HTTPException(422, f"invalid {field}")
    cleaned = "".join(
        " " if ord(char) < 32 or ord(char) == 127 else char for char in value
    )
    cleaned = " ".join(cleaned.split())
    return cleaned[:limit] if cleaned else None


def _social_bind_payload(
    data: dict[str, Any],
    channel: str,
    secret: str,
    tenant_id: str,
) -> dict[str, Any]:
    """Validate one signed social envelope and persist it via the social store."""
    asset_id = _numeric_asset(data.get("asset_id"), "asset_id")
    raw_parent = data.get("parent_asset_id")
    mode = data.get("mode")
    if mode is not None and (
        not isinstance(mode, str) or mode.strip().lower() != "social"
    ):
        raise HTTPException(422, "invalid hub mode")
    access_token, document = _hub_credentials_document(
        data,
        secret,
        channel=channel,
        require_envelope=True,
    )
    if not is_valid_access_token(access_token):
        raise HTTPException(422, "invalid access_token")
    parent_asset_id: str | None
    if channel == "instagram":
        parent_asset_id = _numeric_asset(raw_parent, "parent_asset_id")
    else:
        parent_asset_id = None
        if raw_parent not in (None, ""):
            candidate = _numeric_asset(raw_parent, "parent_asset_id")
            if candidate != asset_id:
                raise HTTPException(422, "invalid parent_asset_id")
    token_kind = data.get("token_kind")
    if token_kind is None and document is not None:
        token_kind = document.get("token_kind")
    token_kind = "page" if token_kind in (None, "") else token_kind
    if not isinstance(token_kind, str) or token_kind.strip() != "page":
        raise HTTPException(422, "invalid token_kind")
    onboarding_source = data.get("onboarding_source")
    if onboarding_source is None and document is not None:
        onboarding_source = document.get("onboarding_source")
    onboarding_source = (
        "tech_provider"
        if onboarding_source in (None, "")
        else onboarding_source
    )
    if (
        not isinstance(onboarding_source, str)
        or onboarding_source.strip() not in _ONBOARDING_SOURCES
    ):
        raise HTTPException(422, "invalid onboarding_source")
    token_expires_at = _optional_expiry(data.get("token_expires_at"))
    granted_scopes = _hub_scopes(data.get("granted_scopes"))
    asset_name = _hub_label(data.get("asset_name"), "asset_name", 128)
    asset_handle = _hub_label(data.get("asset_handle"), "asset_handle", 64)
    # The encrypted credential document repeats the linkage metadata; a
    # disagreement means two deliveries were mixed.
    if document is not None:
        inner_channel = document.get("channel")
        if (
            inner_channel is not None
            and str(inner_channel).strip().lower() != channel
        ):
            raise HTTPException(422, "hub credentials channel mismatch")
        inner_asset = document.get("asset_id")
        if inner_asset is not None and str(inner_asset).strip() != asset_id:
            raise HTTPException(422, "hub credentials mismatch")
        if "parent_asset_id" in document:
            inner_parent = document.get("parent_asset_id")
            inner_parent_text = (
                str(inner_parent).strip() if inner_parent not in (None, "") else None
            )
            if inner_parent_text != parent_asset_id:
                raise HTTPException(422, "hub credentials mismatch")
        inner_kind = document.get("token_kind")
        if inner_kind is not None and str(inner_kind).strip() != token_kind:
            raise HTTPException(422, "hub credentials mismatch")
        inner_source = document.get("onboarding_source")
        if inner_source is not None:
            if str(inner_source).strip() not in _ONBOARDING_SOURCES:
                raise HTTPException(422, "hub credentials mismatch")
            if str(inner_source).strip() != str(onboarding_source).strip():
                raise HTTPException(422, "hub credentials mismatch")
        inner_expiry = _optional_expiry(document.get("token_expires_at"))
        if inner_expiry is not None and token_expires_at is not None:
            if inner_expiry != token_expires_at:
                raise HTTPException(422, "hub credentials mismatch")
    status = meta_social_channel.save_hub_binding(
        tenant_id,
        channel=channel,
        asset_id=asset_id,
        parent_asset_id=parent_asset_id,
        access_token=access_token,
        token_expires_at=token_expires_at,
        granted_scopes=granted_scopes,
        onboarding_source=str(onboarding_source).strip(),
        token_kind="page",
        asset_name=asset_name,
        asset_handle=asset_handle,
    )
    return {
        "bound": True,
        "channel": channel,
        "tenant_id": tenant_id,
        "asset_id": asset_id,
        "parent_asset_id": parent_asset_id,
        "connected": bool(status.get("connected")),
        "verified": bool(status.get("verified")),
    }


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

    raw_channel = data.get("channel")
    channel: str | None = None
    if raw_channel is not None:
        if (
            not isinstance(raw_channel, str)
            or raw_channel.strip().lower() not in _HUB_CHANNELS
        ):
            raise HTTPException(422, "unsupported hub channel")
        channel = raw_channel.strip().lower()

    tenant_id = _hub_tenant_id(data)
    if channel in _SOCIAL_CHANNELS:
        result = _social_bind_payload(data, channel, secret, tenant_id)
        request.state.audit_detail = {
            "source": "meta_hub",
            "tenant_id": tenant_id,
            "channel": channel,
            "asset_id": result["asset_id"],
        }
        return result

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
        if mode == "social":
            raise HTTPException(409, "hub forwarding is not configured")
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


def _safe_text(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = "".join(
        " " if ord(char) < 32 or ord(char) == 127 else char for char in value
    )
    cleaned = " ".join(cleaned.split())
    return cleaned[:limit] if cleaned else None


def _safe_asset(value: Any) -> str | None:
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip()
    return text if _ASSET_RE.fullmatch(text) else None


def _sanitize_hub_social_routes(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Whitelist Hub route status fields; tokens/ciphertext are never copied."""
    raw_routes = payload.get("routes")
    if not isinstance(raw_routes, list):
        return []
    routes: list[dict[str, Any]] = []
    for item in raw_routes[:100]:
        if not isinstance(item, dict):
            continue
        channel = item.get("channel")
        if channel not in _SOCIAL_CHANNELS:
            continue
        asset_id = _safe_asset(item.get("asset_id"))
        if asset_id is None:
            continue
        route_status = item.get("status")
        if route_status not in _SOCIAL_ROUTE_STATUSES:
            route_status = "unknown"
        effective = item.get("route_status")
        if effective not in _SOCIAL_ROUTE_STATUSES:
            effective = None
        scopes_raw = item.get("granted_scopes")
        scopes = (
            [
                scope
                for scope in (scopes_raw if isinstance(scopes_raw, list) else [])
                if isinstance(scope, str) and len(scope) <= 128
            ][:64]
        )
        routes.append(
            {
                "channel": channel,
                "asset_id": asset_id,
                "asset_name": _safe_text(item.get("asset_name"), 128),
                "asset_handle": _safe_text(item.get("asset_handle"), 64),
                "parent_asset_id": _safe_asset(item.get("parent_asset_id")),
                "token_kind": (
                    "page" if item.get("token_kind") == "page" else None
                ),
                "mode": "social" if item.get("mode") == "social" else None,
                "status": route_status,
                "route_status": effective,
                "granted_scopes": scopes,
                "token_expires_at": _safe_text(item.get("token_expires_at"), 64),
                "reauth_due_at": _safe_text(item.get("reauth_due_at"), 64),
                "has_credentials": item.get("has_credentials") is True,
            }
        )
    return routes


def _local_social_state(tenant_id: str, channel: str) -> dict[str, Any]:
    """Secret-free local binding projection (no verify token, no ciphertext)."""
    try:
        status = meta_social_channel.public_status(tenant_id, channel)
    except HTTPException:
        status = {"connected": False, "channel": channel, "readiness": "store_unavailable"}
    return {
        "connected": bool(status.get("connected")),
        "asset_id": status.get("asset_id"),
        "page_id": status.get("page_id"),
        "display_name": _safe_text(status.get("display_name"), 128),
        "status": status.get("status"),
        "verified": bool(status.get("verified")),
        "readiness": status.get("readiness"),
        "source": _safe_text(status.get("source"), 32),
        "token_kind": status.get("token_kind"),
        "onboarding_source": _safe_text(status.get("onboarding_source"), 32),
        "asset_name": _safe_text(status.get("asset_name"), 128),
        "asset_handle": _safe_text(status.get("asset_handle"), 64),
        "token_expires_at": _safe_text(status.get("token_expires_at"), 64),
        "granted_scopes": list(status.get("granted_scopes") or [])[:64],
    }


def _merge_local_social_state(
    tenant_id: str, routes: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    local = {
        channel: _local_social_state(tenant_id, channel)
        for channel in _SOCIAL_CHANNELS
    }
    merged: list[dict[str, Any]] = []
    for route in routes:
        state = local[route["channel"]]
        matches = bool(
            state["connected"] and state.get("asset_id") == route["asset_id"]
        )
        entry = dict(route)
        entry["asset_name"] = route.get("asset_name") or state.get("asset_name")
        entry["asset_handle"] = route.get("asset_handle") or state.get("asset_handle")
        entry["display_name"] = (
            entry.get("asset_name")
            or entry.get("asset_handle")
            or state.get("display_name")
        )
        entry["local"] = {
            **state,
            "matches_local": matches,
            "local_connected": bool(state["connected"] and matches),
            "local_verified": bool(state["verified"] and matches),
            "local_status": state.get("status"),
        }
        entry["matches_local"] = matches
        entry["local_connected"] = bool(state["connected"] and matches)
        entry["local_verified"] = bool(state["verified"] and matches)
        entry["local_status"] = state.get("status")
        merged.append(entry)
    return merged, local


@router.get("/integrations/meta/hub-social/status")
async def hub_social_status(request: Request) -> JSONResponse:
    """Owner-only Hub Social route status merged with local binding state."""
    actor = _facade._owner(request)
    if not meta_hub.hub_configured():
        raise HTTPException(404, "hub forwarding is not configured")
    workspace_id = _workspace_id_or_503(str(actor.tenant_id))
    workspace_origin = _workspace_origin_or_503(request)
    now = int(time.time())
    try:
        token = meta_hub.mint_action_token(
            meta_hub.hub_secret(),
            workspace_id=workspace_id,
            workspace_origin=workspace_origin,
            action="status",
            ttl=meta_hub.ACTION_TOKEN_MAX_TTL_SECONDS,
            now=now,
        )
    except ValueError:
        raise _config_error("Meta Hub social action token") from None
    try:
        status_code, payload = await meta_hub.social_action_request("status", token)
    except meta_hub.HubUnavailableError:
        raise HTTPException(502, "Meta Hub social status unavailable") from None
    if status_code == 409:
        raise HTTPException(409, "Meta Hub social onboarding is not available")
    if not 200 <= status_code < 300:
        raise HTTPException(502, "Meta Hub social status unavailable")
    routes = _sanitize_hub_social_routes(payload)
    merged, local = _merge_local_social_state(actor.tenant_id, routes)
    return JSONResponse(
        {
            "configured": True,
            "mode": "social",
            "workspace_id": workspace_id,
            "routes": merged,
            "local": local,
            "count": len(merged),
        },
        headers={"Cache-Control": "no-store"},
    )


@router.post("/integrations/meta/hub-social/disconnect")
async def hub_social_disconnect(request: Request) -> JSONResponse:
    """Owner-only disconnect for one Hub-owned social route (clears local token)."""
    actor = _facade._owner(request)
    if not meta_hub.hub_configured():
        raise HTTPException(404, "hub forwarding is not configured")
    data = await _json_object(request)
    channel = data.get("channel")
    if not isinstance(channel, str) or channel.strip().lower() not in _SOCIAL_CHANNELS:
        raise HTTPException(422, "invalid channel")
    channel = channel.strip().lower()
    raw_asset = data.get("asset_id")
    if isinstance(raw_asset, bool) or raw_asset is None:
        raise HTTPException(422, "invalid asset_id")
    asset_id = _numeric_asset(str(raw_asset), "asset_id")
    local = _local_social_state(actor.tenant_id, channel)
    if not local["connected"] or local.get("asset_id") != asset_id:
        raise HTTPException(404, "social channel not found")
    workspace_id = _workspace_id_or_503(str(actor.tenant_id))
    workspace_origin = _workspace_origin_or_503(request)
    try:
        token = meta_hub.mint_action_token(
            meta_hub.hub_secret(),
            workspace_id=workspace_id,
            workspace_origin=workspace_origin,
            action="disconnect",
            channel=channel,
            asset_id=asset_id,
            ttl=meta_hub.ACTION_TOKEN_MAX_TTL_SECONDS,
            now=int(time.time()),
        )
    except ValueError:
        raise _config_error("Meta Hub social action token") from None
    try:
        status_code, payload = await meta_hub.social_action_request("disconnect", token)
    except meta_hub.HubUnavailableError:
        raise HTTPException(502, "Meta Hub social disconnect unavailable") from None
    if status_code == 409:
        raise HTTPException(409, "Meta Hub social action was rejected")
    if status_code == 404:
        hub_route_found = False
        hub_disconnected = False
    elif 200 <= status_code < 300:
        hub_route_found = True
        hub_disconnected = payload.get("disconnected") is not False
    else:
        raise HTTPException(502, "Meta Hub social disconnect unavailable")
    cleared = meta_social_channel.delete_binding(
        actor.tenant_id, channel=channel, asset_id=asset_id
    )
    request.state.audit_detail = {
        "source": "meta_hub",
        "tenant_id": actor.tenant_id,
        "channel": channel,
        "asset_id": asset_id,
    }
    return JSONResponse(
        {
            "disconnected": True,
            "channel": channel,
            "asset_id": asset_id,
            "local_cleared": bool(cleared),
            "hub_route_found": hub_route_found,
            "hub_disconnected": bool(hub_disconnected),
            "unsubscribed": bool(payload.get("unsubscribed"))
            if hub_route_found
            else False,
        },
        headers={"Cache-Control": "no-store"},
    )


__all__ = [
    "hub_bind",
    "hub_handoff",
    "hub_social_disconnect",
    "hub_social_status",
    "router",
]

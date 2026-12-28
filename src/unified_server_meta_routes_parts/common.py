"""Meta routes — transport, auth helpers and the shared Meta config seams.

Imported by :mod:`src.unified_server_meta_routes`; see the package docstring of
:mod:`src.unified_server_meta_routes_parts` for the split layout.
"""
from __future__ import annotations

import hmac
import logging
import os
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

import src.unified_server_meta_routes as _facade  # late-bound patch seam
from src import meta_channel, meta_webhook_tokens
from src.meta_onboarding import service as onboarding
from src.tenant_staff_access import resolve_staff_access


log = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["official-whatsapp"])

MAX_WEBHOOK_BYTES = 2_000_000
GRAPH_DEFAULT_VERSION = "v23.0"

# Non-secret configuration hints shown next to the provider status panel. The
# values are env *names*, never credentials.
PROVIDER_ENV_HINTS: dict[str, list[str]] = {
    "llm": ["LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"],
    "stt": ["STT_PROVIDER", "FASTER_WHISPER_MODEL"],
    "tts": ["TTS_PROVIDER", "KOKORO_VOICE", "PIPER_VOICE"],
    "realtime": ["REALTIME_PROVIDER"],
}


def _actor(request: Request):
    """Any authenticated tenant actor (owner or staff)."""
    if os.environ.get("VN_TENANT_RUNTIME") == "1":
        raise HTTPException(403, "gateway required")
    return resolve_staff_access(request)


def _owner(request: Request):
    """Hanya pemilik tenant yang boleh membaca/mengubah status kanal resmi."""
    actor = _facade._actor(request)
    if actor.role != "owner":
        raise HTTPException(403, "owner access required")
    return actor


def _verify_token() -> str:
    return os.environ.get("META_WEBHOOK_VERIFY_TOKEN", "")


def _handshake_token_valid(provided: str | None) -> bool:
    """Accept the operator env token (fallback) or any tenant's own token.

    The env comparison is a constant-time byte compare and runs first so an
    operator that prefers the single env value never depends on the database.
    Tenant tokens are looked up by their unique column, so no token is ever
    compared in application code.
    """
    token = str(provided or "").strip()
    if not token:
        return False
    env_token = _verify_token().strip()
    if env_token and hmac.compare_digest(token.encode(), env_token.encode()):
        return True
    try:
        return meta_webhook_tokens.tenant_for_token(token) is not None
    except HTTPException:
        # A database hiccup must not turn a wrong token into an accepted one.
        log.warning("tenant webhook token lookup unavailable during handshake")
        return False


async def _json_object(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except ValueError as exc:
        raise HTTPException(400, "invalid json") from exc
    if not isinstance(data, dict):
        raise HTTPException(422, "invalid request body")
    return data


async def _raw_body(request: Request, *, max_bytes: int = MAX_WEBHOOK_BYTES) -> bytes:
    """Exact request bytes for signature checks, with a hard size ceiling."""
    body = bytearray()
    async for part in request.stream():
        body.extend(part)
        if len(body) > max_bytes:
            raise HTTPException(413, "callback too large")
    return bytes(body)


def _configured_public_base_url() -> str:
    return (
        os.environ.get("PUBLIC_BASE_URL")
        or os.environ.get("APP_BASE_URL")
        or os.environ.get("NEXT_PUBLIC_APP_URL")
        or ""
    ).strip()


def _public_base_url(request: Request) -> str:
    return (_configured_public_base_url() or str(request.base_url)).rstrip("/")


def _webhook_url(request: Request) -> str:
    return f"{_public_base_url(request)}/api/meta/webhook"


def _app_secret_configured(tenant_id: str | None = None) -> bool:
    """True when the signature key exists: env first, then the wizard's stored copy.

    `META_APP_SECRET` keeps precedence so an existing install behaves exactly
    as before. Without it, the value the wizard saved is decrypted, which is
    what makes it usable without recreating the container (D8).
    """
    if os.environ.get("META_APP_SECRET", "").strip():
        return True
    if not tenant_id:
        return False
    try:
        return bool(onboarding.app_secret_for_tenant(tenant_id))
    except Exception:  # noqa: BLE001 - an unreadable store must not accept events
        return False


def _webhook_env_ready(tenant_id: str | None = None) -> bool:
    return bool(_verify_token().strip() and _app_secret_configured(tenant_id))


def _webhook_secret(tenant_id: str | None) -> str:
    env_secret = os.environ.get("META_APP_SECRET", "").strip()
    if env_secret:
        return env_secret
    if not tenant_id:
        return ""
    try:
        return onboarding.app_secret_for_tenant(tenant_id) or ""
    except Exception:  # noqa: BLE001 - fail closed
        return ""


def _webhook_tenant(payload: dict[str, Any]) -> str | None:
    """Resolve the business from the delivery's own phone_number_id.

    The payload is read before the signature check only to pick the key the
    signature must be checked with. Nothing in it is acted on until the HMAC
    matches, and an unknown number simply leaves the env-only path in place.
    """
    if isinstance(payload, dict) and payload.get("object") in ("page", "instagram"):
        from src import meta_social_channel

        channel = "messenger" if payload.get("object") == "page" else "instagram"
        entries = payload.get("entry")
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            asset_id = str(entry.get("id") or "").strip()
            if not asset_id:
                messaging = entry.get("messaging")
                for item in messaging if isinstance(messaging, list) else []:
                    recipient = item.get("recipient") if isinstance(item, dict) else None
                    if isinstance(recipient, dict) and recipient.get("id"):
                        asset_id = str(recipient.get("id")).strip()
                        break
            if not asset_id:
                continue
            tenant = meta_social_channel.tenant_for_asset(channel, asset_id)
            if tenant:
                return tenant
        return None
    entries = payload.get("entry") if isinstance(payload, dict) else None
    for entry in entries if isinstance(entries, list) else []:
        changes = entry.get("changes") if isinstance(entry, dict) else None
        for change in changes if isinstance(changes, list) else []:
            value = change.get("value") if isinstance(change, dict) else None
            metadata = value.get("metadata") if isinstance(value, dict) else None
            phone = str((metadata or {}).get("phone_number_id") or "").strip()
            if not phone:
                continue
            try:
                tenant = meta_channel.tenant_for_phone_number_id(phone)
            except HTTPException:
                tenant = None
            if tenant:
                return tenant
    return None


def _webhook_token_payload(request: Request, entry: dict[str, Any], *, rotated: bool) -> JSONResponse:
    """Owner-visible handshake values; never cached by a browser or proxy."""
    return JSONResponse(
        {
            "callback_url": _webhook_url(request),
            "verify_token": entry["token"],
            "created_at": entry.get("created_at"),
            "rotated_at": entry.get("rotated_at"),
            "rotated": rotated,
            "origin_configured": bool(_configured_public_base_url()),
            "env_fallback_configured": bool(_verify_token().strip()),
            "app_secret_configured": bool(os.environ.get("META_APP_SECRET", "").strip()),
        },
        headers={"Cache-Control": "no-store"},
    )


def _verify_token_check(provided: str | None) -> dict[str, Any]:
    server = _verify_token().strip()
    configured = bool(server)
    matches = bool(
        configured
        and provided
        and hmac.compare_digest(str(provided).strip().encode(), server.encode())
    )
    return {"configured": configured, "matches": matches}


def _graph_transport() -> httpx.BaseTransport | None:
    """Transport seam for the Graph setup calls (real network by default)."""
    return None


def _fetch_phone_profile(
    phone_number_id: str,
    token: str,
    *,
    graph_version: str | None = None,
) -> dict[str, Any]:
    """Fetch the phone display profile from Meta Graph API (patchable in tests).

    Raises ``httpx.HTTPError`` on transport/HTTP failures and ``ValueError`` on
    an unexpected payload. The access token is only sent in the Authorization
    header and never included in raised error messages.
    """
    version = (graph_version or os.environ.get("META_GRAPH_VERSION") or GRAPH_DEFAULT_VERSION).strip()
    url = f"https://graph.facebook.com/{version}/{phone_number_id}"
    timeout = httpx.Timeout(10.0, connect=5.0)
    with httpx.Client(timeout=timeout) as client:
        response = client.get(
            url,
            params={"fields": "display_phone_number,verified_name,quality_rating"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("invalid Meta Graph API response")
    return payload

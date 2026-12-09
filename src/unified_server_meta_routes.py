"""Callback Cloud API Meta + status kanal resmi untuk owner (stateless D-24).

Tidak ada lagi endpoint jembatan container (`/internal/tenant/*`), tidak ada
kontrol cutover QR (`start-validation`/`promote`/`restore-qr`), dan tidak ada
rekonsiliasi dual-writer. Satu webhook terverifikasi, satu status kanal, satu
katalog kanal, dan satu daftar pekerjaan staf yang menunggu.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from src import (
    inbox_wa,
    meta_channel,
    meta_events,
    meta_graph_setup,
    meta_voice,
    meta_webhook_tokens,
)
from src.meta_onboarding import service as onboarding
from src.channels import gate
from src.channels.registry import channel_catalog
from src.providers.registry import get_registry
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
    actor = _actor(request)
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


@router.post("/integrations/meta/byo/save")
async def byo_save(request: Request) -> dict[str, Any]:
    """Save self-hosted BYO Meta credentials for the owner (never echoes tokens)."""
    actor = _owner(request)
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
    actor = _owner(request)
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
        profile = _fetch_phone_profile(phone_number_id, token)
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
    actor = _owner(request)
    report = _setup_report(actor.tenant_id, subscribe=True, transport=_graph_transport())
    return _setup_response(request, report, actor.tenant_id, provision=True)


@router.get("/integrations/meta/graph-status")
def meta_graph_status(request: Request) -> JSONResponse:
    """Read-only Graph status for the panel to poll (no subscribe, no writes)."""
    actor = _owner(request)
    report = _setup_report(actor.tenant_id, subscribe=False, transport=_graph_transport())
    return _setup_response(request, report, actor.tenant_id, provision=False)


@router.get("/providers/status")
def providers_status(request: Request) -> dict[str, Any]:
    """Non-secret provider availability for self-hosted operators (authenticated)."""
    _actor(request)
    status = get_registry().status()
    return {
        **status,
        "env_hints": {kind: list(PROVIDER_ENV_HINTS.get(kind, [])) for kind in status},
    }


@router.get("/integrations/meta/webhook-token")
def webhook_token(request: Request) -> JSONResponse:
    """Owner-only callback URL + tenant verify token for the Meta MCP path.

    The token is generated on first read (and kept across restarts). It is only
    a handshake value: accepting a webhook event still requires the app secret.
    """
    actor = _owner(request)
    entry = meta_webhook_tokens.provision(actor.tenant_id)
    return _webhook_token_payload(request, entry, rotated=False)


@router.post("/integrations/meta/webhook-token/rotate")
def rotate_webhook_token(request: Request) -> JSONResponse:
    """Replace the tenant verify token; the previous one stops matching at once."""
    actor = _owner(request)
    entry = meta_webhook_tokens.rotate(actor.tenant_id)
    return _webhook_token_payload(request, entry, rotated=True)


@router.get("/meta/webhook", response_class=PlainTextResponse)
def verify_callback(request: Request):
    """Handshake `hub.mode=subscribe` dari Meta (challenge dikembalikan apa adanya).

    Accepts the per-tenant dashboard token as well as the operator env token.
    """
    query = request.query_params
    token = query.get("hub.verify_token", "")
    if query.get("hub.mode") != "subscribe" or not _handshake_token_valid(token):
        raise HTTPException(403, "verification unavailable")
    return query.get("hub.challenge", "")


@router.post("/meta/webhook")
async def webhook(request: Request):
    """Terima notifikasi Meta setelah verifikasi HMAC atas **raw body**.

    Fail-closed: secret kosong, tanda tangan hilang/salah, atau body kebesaran →
    403/413. The body is parsed once to resolve which business the delivery
    belongs to, because that business may hold the App secret saved by the
    wizard (D8). The HMAC is checked against that key before the adapter or the
    runtime sees anything, so an unsigned delivery is still rejected.
    """
    signature = request.headers.get("X-Hub-Signature-256", "")
    if len(signature) != 71 or not signature.startswith("sha256="):
        raise HTTPException(403, "invalid signature")
    body = bytearray()
    async for part in request.stream():
        body.extend(part)
        if len(body) > MAX_WEBHOOK_BYTES:
            raise HTTPException(413, "callback too large")
    raw = bytes(body)
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(400, "invalid callback") from exc
    if not isinstance(data, dict) or not isinstance(data.get("entry"), list):
        raise HTTPException(400, "invalid callback")
    tenant = _webhook_tenant(data)
    secret = _webhook_secret(tenant)
    if not secret:
        raise HTTPException(403, "invalid signature")
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature.encode(), expected.encode()):
        raise HTTPException(403, "invalid signature")
    return await meta_events.ingest_async(data)


@router.get("/integrations/meta")
def status(request: Request) -> dict[str, Any]:
    """Status kanal resmi + katalog kanal + status panggilan (tanpa token)."""
    actor = _owner(request)
    try:
        channel_status = meta_channel.public_status(actor.tenant_id)
    except HTTPException as exc:
        if exc.status_code >= 500:
            raise
        channel_status = {"connected": False, "enabled": meta_channel.meta_enabled()}
    ready, reason = inbox_wa.readiness(actor.tenant_id)
    return {
        **channel_status,
        "inbox": {"ready": ready, "reason": reason},
        "calling": meta_voice.calling_status(),
        "seam": meta_voice.seam_status(),
        "channels": channel_catalog(),
        "concurrency": gate.global_concurrency_pressure(),
    }


@router.get("/integrations/channels")
def channels(request: Request) -> dict[str, Any]:
    """Katalog kanal untuk kartu Integrasi (WhatsApp aktif, lainnya Segera Hadir)."""
    _owner(request)
    return {"items": channel_catalog()}


@router.get("/integrations/meta/pending")
def pending(request: Request) -> dict[str, Any]:
    """Pekerjaan staf yang menunggu: thread human/opt-out + pesan keluar gagal."""
    actor = _owner(request)
    threads: list[dict[str, Any]] = []
    try:
        threads = inbox_wa.pending_threads(actor.tenant_id)
    except inbox_wa.InboxStoreUnavailable:
        raise HTTPException(503, "inbox unavailable") from None
    except inbox_wa.InboxError:
        raise HTTPException(422, "invalid tenant") from None
    return {
        # `items` dipertahankan untuk klien lama (dulu: intent rekonsiliasi kirim).
        "items": [],
        "incoming": threads,
        "reason": "official_only",
    }


__all__ = ["router"]

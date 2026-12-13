"""Meta routes — provider/channel status panel and the Meta webhook callback.

Imported by :mod:`src.unified_server_meta_routes`; see the package docstring of
:mod:`src.unified_server_meta_routes_parts` for the split layout.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

import src.unified_server_meta_routes as _facade  # late-bound patch seam
from src import inbox_wa, meta_channel, meta_events, meta_voice, meta_webhook_tokens
from src.channels import gate
from src.channels.registry import channel_catalog

from src.unified_server_meta_routes_parts.common import (
    MAX_WEBHOOK_BYTES,
    PROVIDER_ENV_HINTS,
    _handshake_token_valid,
    _webhook_secret,
    _webhook_tenant,
    _webhook_token_payload,
    router,
)

@router.get("/providers/status")
def providers_status(request: Request) -> dict[str, Any]:
    """Non-secret provider availability for self-hosted operators (authenticated)."""
    _facade._actor(request)
    status = _facade.get_registry().status()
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
    actor = _facade._owner(request)
    entry = meta_webhook_tokens.provision(actor.tenant_id)
    return _webhook_token_payload(request, entry, rotated=False)


@router.post("/integrations/meta/webhook-token/rotate")
def rotate_webhook_token(request: Request) -> JSONResponse:
    """Replace the tenant verify token; the previous one stops matching at once."""
    actor = _facade._owner(request)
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
    actor = _facade._owner(request)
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
    _facade._owner(request)
    return {"items": channel_catalog()}


@router.get("/integrations/meta/pending")
def pending(request: Request) -> dict[str, Any]:
    """Pekerjaan staf yang menunggu: thread human/opt-out + pesan keluar gagal."""
    actor = _facade._owner(request)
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

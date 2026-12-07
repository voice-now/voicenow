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

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse

from src import inbox_wa, meta_channel, meta_events, meta_voice
from src.channels import gate
from src.channels.registry import channel_catalog
from src.channels.whatsapp_meta import ADAPTER as whatsapp_adapter
from src.tenant_staff_access import resolve_staff_access

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["official-whatsapp"])

MAX_WEBHOOK_BYTES = 2_000_000


def _owner(request: Request):
    """Hanya pemilik tenant yang boleh membaca/mengubah status kanal resmi."""
    if os.environ.get("VN_TENANT_RUNTIME") == "1":
        raise HTTPException(403, "gateway required")
    actor = resolve_staff_access(request)
    if actor.role != "owner":
        raise HTTPException(403, "owner access required")
    return actor


def _verify_token() -> str:
    return os.environ.get("META_WEBHOOK_VERIFY_TOKEN", "")


@router.get("/meta/webhook", response_class=PlainTextResponse)
def verify_callback(request: Request):
    """Handshake `hub.mode=subscribe` dari Meta (challenge dikembalikan apa adanya)."""
    query = request.query_params
    secret = _verify_token()
    token = query.get("hub.verify_token", "")
    if (
        not secret
        or query.get("hub.mode") != "subscribe"
        or not hmac.compare_digest(token.encode(), secret.encode())
    ):
        raise HTTPException(403, "verification unavailable")
    return query.get("hub.challenge", "")


@router.post("/meta/webhook")
async def webhook(request: Request):
    """Terima notifikasi Meta setelah verifikasi HMAC atas **raw body**.

    Fail-closed: secret kosong, tanda tangan hilang/salah, atau body kebesaran →
    403/413 sebelum satu byte pun diparse.
    """
    secret = os.environ.get("META_APP_SECRET", "")
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not secret or len(signature) != 71:
        raise HTTPException(403, "invalid signature")
    body = bytearray()
    async for part in request.stream():
        body.extend(part)
        if len(body) > MAX_WEBHOOK_BYTES:
            raise HTTPException(413, "callback too large")
    raw = bytes(body)
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature.encode(), expected.encode()):
        raise HTTPException(403, "invalid signature")
    # Adapter memakai jalur verifikasi yang sama; keduanya harus setuju.
    if not whatsapp_adapter.verify_signature(request.headers, raw):
        raise HTTPException(403, "invalid signature")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(400, "invalid callback") from exc
    if not isinstance(data, dict) or not isinstance(data.get("entry"), list):
        raise HTTPException(400, "invalid callback")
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

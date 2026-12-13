"""Inbox routes — identity/scope seams and channel readiness guards.

Imported by :mod:`src.unified_server_inbox_routes`; see the package docstring of
:mod:`src.routes.inbox` for the split layout.
"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Request

import src.unified_server_inbox_routes as _facade  # late-bound patch seam
from src import inbox_wa
from src.control_plane import ai_inbox_consent
from src.tenant_scope import TenantResolutionError, _sub_from_request, resolve_tenant_strict


router = APIRouter(prefix="/api/inbox", tags=["inbox"])


# ---------------------------------------------------------------------------
# Identitas & akses
# ---------------------------------------------------------------------------


def _tenant(request: Request) -> str:
    try:
        return resolve_tenant_strict(request)
    except TenantResolutionError as exc:
        raise HTTPException(
            status_code=503 if exc.kind == "infra" else 403, detail="tenant unavailable"
        ) from exc


def _owner(request: Request) -> str:
    # Resolver tenant punya fallback anonim khusus dev; consent tidak boleh
    # memakai fallback itu sebagai identitas pemilik.
    owner = _sub_from_request(request)
    if owner is None:
        raise HTTPException(status_code=401, detail="authenticated owner required")
    return owner


def _channel(value: str | None) -> str | None:
    """Channel for inbox reads/writes; unknown values are rejected, not guessed.

    ``None`` means "every channel" for channel-agnostic reads.
    """
    if value is None or not str(value).strip():
        return None
    channel = str(value).strip().lower()
    if channel not in ("whatsapp", "webchat", "messenger", "instagram", "tiktok"):
        raise HTTPException(status_code=422, detail="invalid channel")
    return channel


def _inbox_ready(tenant: str, channel: str | None = None) -> None:
    """Prasyarat kanal; tanpa binding/kredensial inbox tidak boleh menulis."""
    if channel is None:
        ready, reason, _channels = inbox_wa.readiness_any(tenant)
        if ready:
            return
        if reason in ("store_unavailable", "credential_storage_unavailable"):
            raise HTTPException(status_code=503, detail="inbox unavailable")
        raise HTTPException(status_code=409, detail=reason)
    ready, reason = inbox_wa.readiness(tenant, channel=channel)
    if ready:
        return
    if reason in ("store_unavailable", "credential_storage_unavailable"):
        raise HTTPException(status_code=503, detail="inbox unavailable")
    raise HTTPException(status_code=409, detail=reason)


def _tenant_scope(request: Request) -> str:
    """Tenant + proses lokal tidak boleh menyajikan tenant lain."""
    tenant = _facade._tenant(request)
    configured = os.environ.get("TENANT_ID", "").strip()
    if configured and configured != tenant:
        raise HTTPException(status_code=403, detail="tenant unavailable")
    return tenant


def _consent_activation(tenant: str, owner: str) -> bool:
    """Konsen tercatat + tenant aktif. Gagal baca = tidak aktif (fail-closed)."""
    from src.control_plane import inbox_entitlement

    try:
        return bool(
            ai_inbox_consent.activation_allowed(tenant_id=tenant, owner_id=owner)
            and inbox_entitlement.inbox_entitled(tenant_id=tenant)
        )
    except Exception:  # noqa: BLE001 — status UI tidak boleh 500
        return False

"""Ticket routes — tenant/locale helpers, ops events and staff proxy seams.

Imported by :mod:`src.unified_server_tickets_routes`; see the package docstring
of :mod:`src.routes.tickets` for the split layout.
"""
from __future__ import annotations

import os
import sys

from fastapi import APIRouter, HTTPException, Request

import src.unified_server_tickets_routes as _facade  # late-bound patch seam
from src import storage
from src.prompts.locales import normalize_locale
from src.storage import ticket_wa as twa


router = APIRouter(prefix="/api/tickets", tags=["tickets"])

_WA_ACTIONS = ("confirm", "follow_up")
_MAX_WA_MESSAGE_LEN = 1000


def _tenant_locale(tid: str) -> str:
    """Tenant language from ``tenants.agent_config.language`` (English fallback).

    The ticket draft is tenant-facing text, so it must follow the tenant record
    rather than the process default. An unreadable row or an unset language
    falls back to English; the reader never breaks the draft endpoint.
    """
    try:
        from src.control_plane import db

        out = db.psql(
            "SELECT coalesce(agent_config->>'language', '') FROM public.tenants "
            f"WHERE id = {db.sql_literal(tid)}::uuid",
            tuples_only=True,
        )
    except Exception:
        return "en"
    for line in (out or "").splitlines():
        value = line.strip()
        if value:
            return normalize_locale(value)
    return "en"


def _reviewed_message(message: str | None) -> str:
    """Reject oversized drafts rather than altering the text staff reviewed."""
    value = message or ""
    if not value.strip():
        raise HTTPException(status_code=422, detail={"code": "empty_message"})
    if len(value) > _MAX_WA_MESSAGE_LEN:
        raise HTTPException(status_code=422, detail={"code": "message_too_long"})
    return value


def _emit_ops_event(evt: dict) -> None:
    """Lazy push to unified_server SSE queue — no circular import at import time."""
    try:
        from src.unified_server import push_event

        push_event(evt)
    except Exception as e:
        print(f"[server] suppressed exception: {e}", file=sys.stderr)


# ---------------------------------------------------------------------------
# N02 — tindakan staf → intent pesan WhatsApp (kontrak contracts.md §4–§7)
# ---------------------------------------------------------------------------


def _intent_payload(intent: dict, with_events: bool = False) -> dict:
    d = dict(intent)
    d.pop("attempt_token", None)
    if d.get("status") == "unknown" and d.get("attempt_at"):
        # Rekonsiliasi staf ditolak selama lease attempt masih segar (R2) —
        # beri tahu UI kapan peninjauan bisa disimpan, bukan 409 misterius.
        from datetime import datetime, timedelta

        try:
            started = datetime.fromisoformat(str(d["attempt_at"]))
            d["reconcile_after"] = (started + timedelta(seconds=twa.attempt_lease_seconds())).isoformat()
        except ValueError:
            pass
    if with_events:
        d["events"] = twa.list_intent_events(intent["id"], limit=20)
    return d


def _wa_staff_email(request: Request) -> str | None:
    """Store a verified JWT subject for dispatch. Historical owner rows may carry an email."""
    try:
        from src.auth import get_bearer_token, verify_jwt

        token = get_bearer_token(request)
        if not token:
            return None
        from uuid import UUID
        return "user:" + str(UUID(str(verify_jwt(token)["sub"])))
    except Exception:
        return None


def _ticket_source(tid: str, ticket: dict) -> str:
    try:
        return twa.ticket_source(tid, ticket['call_id'], int(ticket['id']))
    except ValueError:
        raise HTTPException(status_code=409, detail={'code': 'ticket_source_ambiguous'})


def _sender_info() -> dict:
    """Status transport tiket. D-24: baca kanal Meta stateless, bukan file sesi WA-Web."""
    try:
        from src.ticket_wa import ticket_sender_enabled
        from src import meta_runtime
        from src.tenant_status import wa_status_for_tenant

        tenant = os.environ.get("TENANT_ID", "")
        if tenant and meta_runtime.managed(tenant) and meta_runtime.writer(tenant) in ("official", "validation"):
            return {"enabled": ticket_sender_enabled(), "wa_status": "official"}
        status = wa_status_for_tenant(tenant) if tenant else "offline"
        return {"enabled": ticket_sender_enabled(), "wa_status": status}
    except Exception:
        return {"enabled": False, "wa_status": "unknown"}


def _local_fallback_allowed() -> bool:
    """REVIEW-01 R3: fallback SQLite host HANYA dev fixture eksplisit —
    SUPABASE_URL tidak ter-set (dev tanpa deployment) ATAU env
    N02_LOCAL_WA_FALLBACK=1 (fixture lokal; jangan set di deployment)."""
    if os.environ.get("N02_LOCAL_WA_FALLBACK", "") == "1":
        return True
    return not os.environ.get("SUPABASE_URL")


async def _proxy_tenant_wa(request: Request, method: str, path: str, payload: dict | None):
    """DEPRECATED — dulu meneruskan aksi tiket ke container tenant.

    D-24 (28 November 2026) menghapus container per-tenant, tunnel SSH, dan placement
    host, jadi tidak ada endpoint container untuk diproxy. Seluruh state tiket tinggal
    di host (SQLite/DB) dan ditangani langsung oleh handler di modul ini. Fungsi
    dipertahankan (return ``None`` = "tangani lokal") supaya ketujuh call-site lama
    tidak perlu berubah, dan tidak ada lagi import mati ``src.control_plane.hosts``.

    Pengiriman WhatsApp untuk tiket kini lewat seam kanal Meta
    (:func:`src.ticket_wa.send_via_channel`).
    """
    return None


# --- staff-facing (host; proxy ke container bila termap) ---------------------


def _ticket_for_staff_or_404(request: Request, ticket_id: int) -> tuple[str, dict]:
    tid = _facade.resolve_tenant(request)
    if tid is None:
        raise HTTPException(status_code=403, detail="no tenant")
    t = storage.get_ticket_by_id(ticket_id)
    if not t:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    if t.get("tenant_id") != tid:
        raise HTTPException(status_code=404, detail={"error": "not found"})
    if t.get('call_id'):
        try:
            twa.ticket_source(tid, t['call_id'], ticket_id)
        except ValueError:
            raise HTTPException(status_code=409, detail={"code": "ambiguous_call_ticket"})
    return tid, t


def _recipient_of(call_id: str, tenant_id: str) -> str | None:
    try:
        from src.ticket_wa import resolve_recipient

        return resolve_recipient(call_id, tenant_id)
    except Exception:
        return None


def _proxied_json(r) -> dict:
    try:
        return r.json()
    except Exception:
        return {"ok": True}


def _proxied_response(r):
    """Teruskan respons container DENGAN status code aslinya (REVIEW-01 R3):
    409/422/404 container tidak boleh diratakan jadi 200 oleh FastAPI — staf
    harus melihat penolakan yang sama (idempotensi/validasi) tanpa disamarkan."""
    from fastapi import Response as _Response

    return _Response(
        content=r.content,
        status_code=r.status_code,
        media_type=r.headers.get("content-type", "application/json"),
    )

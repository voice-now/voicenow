"""Agent routes — integrations and business settings (INT-08).

Imported by :mod:`src.unified_server_agent_routes`; see the package docstring of
:mod:`src.routes.agent` for the split layout.
"""
from __future__ import annotations

import os
from typing import Any

import httpx
from fastapi import HTTPException, Request

from src.routes.agent.shared import (
    _fetch_tenant_row,
    _read_wa_status,
    _sb_headers,
    _supabase_ready,
    _tid_or_http,
    _update_tenant_cols,
    router,
)
from src.unified_server_agent_routes import SettingsBusinessPatch


def _fetch_switches(tenant_id: str, *, strict: bool = False) -> dict[str, Any]:
    """Owner switches in one tolerant read: settings keep working before migrations
    20261104091000 (notify_prefs) / 20261104110000 (pause, reply scope) land.
    strict=True raises when the row cannot be read (bridge activation fails closed)."""
    url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/tenants"
    row: dict | None = None
    # The last select only proves the row is readable: before the migrations land the
    # switch columns do not exist and their defaults (not paused, all chats) apply.
    for select in ("notify_prefs,agent_paused,inbox_reply_scope", "notify_prefs", "id"):
        try:
            r = httpx.get(url, params={"select": select, "id": f"eq.{tenant_id}", "limit": "1"},
                          headers=_sb_headers(), timeout=10.0)
        except Exception:
            break
        if r.status_code < 400:
            row = (r.json() or [{}])[0] or {}
            break
        if r.status_code != 400:
            break  # 5xx/auth: not "column missing" — strict callers must fail closed
    if row is None:
        if strict:
            raise RuntimeError("tenant switches unavailable")
        row = {}
    prefs = row.get("notify_prefs")
    return {
        "notify_prefs": {k: bool(v) for k, v in prefs.items()} if isinstance(prefs, dict) else {},
        "agent_paused": row.get("agent_paused") is True,
        "inbox_reply_scope": "unsaved" if row.get("inbox_reply_scope") == "unsaved" else "all",
    }


def _fetch_notify_prefs(tenant_id: str) -> dict[str, bool]:
    return _fetch_switches(tenant_id)["notify_prefs"]


@router.get("/api/integrations")
def integrations(request: Request):
    wa = _read_wa_status(request)
    webhook_url = str(request.base_url).rstrip("/") + "/api/internal/events"
    # B-02: status kalender per-tenant — dari agent_config TERBITKAN (runtime
    # membaca yang terbit, bukan draft). Tanpa tenant / tanpa Supabase →
    # not_connected (jujur, tanpa crash — halaman tetap tampil).
    calendar_status: dict[str, Any] = {"status": "not_connected", "enabled": False, "calendar_id": None, "draft": None}
    try:
        tid = _tid_or_http(request)
        if _supabase_ready():
            row = _fetch_tenant_row(tid)
            if row:
                published = row.get("agent_config") if isinstance(row.get("agent_config"), dict) else {}
                draft = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
                cal_p = published.get("calendar") if isinstance(published.get("calendar"), dict) else {}
                cal_d = draft.get("calendar") if isinstance(draft.get("calendar"), dict) else None
                connected = bool(cal_p.get("enabled") and str(cal_p.get("calendar_id") or "").strip())
                calendar_status = {
                    "status": "connected" if connected else "not_connected",
                    "enabled": bool(cal_p.get("enabled")),
                    "calendar_id": cal_p.get("calendar_id"),
                    "draft": cal_d,
                }
    except HTTPException:
        pass  # user tanpa tenant — tetap not_connected
    return {
        "whatsapp": {"status": wa, "connected": wa == "logged_in"},
        "webrtc": {"enabled": True},
        "pos": {"status": "not_connected"},
        "calendar": calendar_status,
        "webhook_url": webhook_url,
    }


@router.get("/api/settings/business")
def get_settings_business(request: Request):
    tid = _tid_or_http(request)
    if not _supabase_ready():
        raise HTTPException(status_code=503, detail="SUPABASE_URL is not set (dev mode)")
    row = _fetch_tenant_row(tid)
    if row is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    draft = row.get("agent_config_draft") or {}
    return {
        "tenant_id": row.get("id"),
        "name": row.get("name"),
        "vertical": row.get("vertical"),
        "status": row.get("status"),
        "address": draft.get("address"),
        "address_register": draft.get("address_register"),
        "business_hours": draft.get("business_hours"),
        "services": (draft.get("kb_basic") or {}).get("services", []) if isinstance(draft.get("kb_basic"), dict) else draft.get("services", []),
        **_fetch_switches(tid),
    }


@router.patch("/api/settings/business")
def patch_settings_business(request: Request, body: SettingsBusinessPatch):
    tid = _tid_or_http(request)
    if not _supabase_ready():
        raise HTTPException(status_code=503, detail="SUPABASE_URL is not set (dev mode)")
    if body.name is None and body.vertical is None and body.address is None \
            and body.address_register is None and body.business_hours is None and body.notify_prefs is None \
            and body.agent_paused is None and body.inbox_reply_scope is None \
            and body.services is None:
        raise HTTPException(status_code=422, detail="no fields were sent")

    row = _fetch_tenant_row(tid)
    if row is None:
        raise HTTPException(status_code=404, detail="tenant not found")

    cols: dict[str, Any] = {}
    if body.name is not None:
        cols["name"] = body.name
    if body.vertical is not None:
        cols["vertical"] = body.vertical
    if body.address is not None or body.address_register is not None or body.business_hours is not None or body.services is not None:
        draft = dict(row.get("agent_config_draft") or {})
        kb = dict(draft.get("kb_basic")) if isinstance(draft.get("kb_basic"), dict) else {}
        if body.address is not None:
            draft["address"] = body.address
        if body.address_register is not None:
            draft["address_register"] = body.address_register
        if body.business_hours is not None:
            draft["business_hours"] = body.business_hours
            kb["business_hours"] = body.business_hours
        if body.services is not None:
            kb["services"] = [str(item).strip() for item in body.services if str(item).strip()][:50]
        if kb:
            draft["kb_basic"] = kb
        cols["agent_config_draft"] = draft
    if body.notify_prefs is not None:
        cols["notify_prefs"] = {**_fetch_notify_prefs(tid), **body.notify_prefs}
    if body.agent_paused is not None:
        cols["agent_paused"] = body.agent_paused
    if body.inbox_reply_scope is not None:
        cols["inbox_reply_scope"] = body.inbox_reply_scope

    if not _update_tenant_cols(tid, cols):
        raise HTTPException(status_code=502, detail="could not save the settings")

    row = _fetch_tenant_row(tid) or row
    draft = row.get("agent_config_draft") or {}
    return {
        "ok": True,
        "name": row.get("name"),
        "vertical": row.get("vertical"),
        "status": row.get("status"),
        "address": draft.get("address"),
        "address_register": draft.get("address_register"),
        "business_hours": draft.get("business_hours"),
        "services": (draft.get("kb_basic") or {}).get("services", []) if isinstance(draft.get("kb_basic"), dict) else draft.get("services", []),
        **_fetch_switches(tid),
    }

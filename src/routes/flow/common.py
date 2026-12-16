"""Flow routes — transport, tenant context and automation-webhook settings.

Imported by :mod:`src.unified_server_flow_routes`; see the package docstring of
:mod:`src.routes.flow` for the split layout.
"""
from __future__ import annotations

import os
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, SecretStr

import src.unified_server_flow_routes as _facade  # late-bound patch seam
from src.tenant_scope import TenantResolutionError


router = APIRouter(prefix="/api", tags=["flow"])

_TENANT_COLS = (
    "id,name,vertical,status,agent_config,agent_config_draft,workflow_config,"
    "config_published_at,automation_enabled"
)
_AUTOMATION_COLS = "id,tenant_id,template_id,status,live,draft,audience,created_at,updated_at,activated_at"


# --------------------------------------------------------------- transport --


def _tid(request: Request) -> str:
    try:
        return _facade.resolve_tenant_strict(request)
    except TenantResolutionError as exc:
        if exc.kind == "infra":
            raise HTTPException(status_code=503, detail="tenant store unreachable — reload the page")
        raise HTTPException(status_code=403, detail="no tenant")


def _headers() -> dict[str, str]:
    key = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
           or os.environ.get("SUPABASE_ANON_KEY", "").strip())
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def _rest(path: str) -> str:
    return f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/{path}"


def _tenant_row(tenant_id: str) -> dict[str, Any] | None:
    r = httpx.get(_rest("tenants"), params={"select": _TENANT_COLS, "id": f"eq.{tenant_id}",
                                           "limit": "1"}, headers=_headers(), timeout=10.0)
    if r.status_code >= 400:
        return None
    rows = r.json() or []
    return rows[0] if rows else None


def _patch_tenant(tenant_id: str, cols: dict[str, Any]) -> bool:
    r = httpx.patch(_rest("tenants"), params={"id": f"eq.{tenant_id}"}, headers=_headers(),
                    json=cols, timeout=10.0)
    return r.status_code < 300


def _select(table: str, params: dict[str, Any]) -> list[dict[str, Any]] | None:
    r = httpx.get(_rest(table), params=params, headers=_headers(), timeout=10.0)
    if r.status_code >= 400:
        return None
    return r.json() or []


def _insert(table: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    headers = dict(_headers())
    headers["Prefer"] = "return=representation"
    r = httpx.post(_rest(table), headers=headers, json=payload, timeout=10.0)
    if r.status_code >= 300:
        return None
    rows = r.json() or []
    return rows[0] if rows else None


def _update(table: str, row_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    headers = dict(_headers())
    headers["Prefer"] = "return=representation"
    r = httpx.patch(_rest(table), params={"id": f"eq.{row_id}"}, headers=headers,
                    json=payload, timeout=10.0)
    if r.status_code >= 300:
        return None
    rows = r.json() or []
    return rows[0] if rows else None


def _delete(table: str, row_id: str) -> bool:
    r = httpx.delete(_rest(table), params={"id": f"eq.{row_id}"}, headers=_headers(), timeout=10.0)
    return r.status_code < 300


# ------------------------------------------------------- konteks & kesiapan --


def _hours_ready(agent: dict[str, Any], workflow: dict[str, Any]) -> bool:
    kb = agent.get("kb_basic") if isinstance(agent.get("kb_basic"), dict) else {}
    if str(kb.get("business_hours") or "").strip():
        return True
    hours = workflow.get("hours") if isinstance(workflow.get("hours"), dict) else {}
    return bool(hours.get("open") and hours.get("close")) or hours.get("mode") == "24"


def _tenant_context(row: dict[str, Any]) -> dict[str, Any]:
    """Fakta tenant untuk pemeriksaan otomasi. Dipakai server, bukan UI."""
    published = row.get("agent_config") if isinstance(row.get("agent_config"), dict) else {}
    draft = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
    workflow = row.get("workflow_config") if isinstance(row.get("workflow_config"), dict) else {}
    agent = {**published, **draft}
    hours_ready = _hours_ready(agent, workflow)
    # D-B: rilis pertama mengabari tim lewat email pemilik, yang selalu ada selama
    # akun punya email. WhatsApp admin baru dipakai setelah nomornya terverifikasi.
    admin_channel_ready = True
    return {
        "id": row.get("id"),
        "name": row.get("name"),
        "vertical": row.get("vertical") or "",
        "status": row.get("status"),
        "language": str(agent.get("language") or ""),
        "hours_ready": hours_ready,
        "admin_channel_ready": admin_channel_ready,
        "admin_channel": "email",
        "automation_enabled": bool(row.get("automation_enabled", True)),
    }


def _webhook_configured(tenant: str) -> bool:
    rows = _facade._select('automation_webhook_credentials', {'select': 'tenant_id', 'tenant_id': f'eq.{tenant}', 'limit': '1'})
    if rows is None:
        raise HTTPException(503, detail='webhook_settings_unavailable')
    return bool(rows)


def _webhook_owner(request: Request) -> str:
    from src.tenant_scope import _sub_from_request

    actor = _sub_from_request(request)
    if not actor:
        raise HTTPException(401, detail='authenticated_owner_required')
    tenant = _tid(request)
    rows = _facade._select('tenants', {'select': 'id', 'id': f'eq.{tenant}', 'owner_id': f'eq.{actor}', 'limit': '1'})
    if rows is None:
        raise HTTPException(503, detail='webhook_settings_unavailable')
    if not rows:
        raise HTTPException(403, detail='owner_required')
    return tenant


class WebhookSigningKey(BaseModel):
    signing_key: SecretStr


@router.get('/integrations/automation-webhook')
def webhook_settings(request: Request):
    return {'configured': _webhook_configured(_webhook_owner(request))}


@router.put('/integrations/automation-webhook')
def save_webhook_settings(request: Request, body: WebhookSigningKey):
    tenant = _webhook_owner(request)
    key = body.signing_key.get_secret_value()
    if not 32 <= len(key) <= 256 or not key.isascii() or not key.isprintable() or key != key.strip():
        raise HTTPException(422, detail='invalid_signing_key')
    r = httpx.post(_rest('automation_webhook_credentials'), params={'on_conflict': 'tenant_id'},
                   headers={**_headers(), 'Prefer': 'resolution=merge-duplicates,return=minimal'},
                   json={'tenant_id': tenant, 'signing_key': key}, timeout=10)
    if r.status_code >= 300:
        raise HTTPException(503, detail='webhook_settings_unavailable')
    return {'configured': True}

"""Agent routes — tenant resolution, PostgREST access and payload helpers.

Imported by :mod:`src.unified_server_agent_routes`; see the package docstring of
:mod:`src.routes.agent` for the split layout.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Request

from src.auth import get_bearer_token
from src.contracts.d24 import DEFAULT_REALTIME_MODEL
from src.tenant_scope import TenantResolutionError, resolve_tenant_strict


# The agent contract exposes one neutral realtime-model placeholder; providers
# may override it at publish time. Keeping it in the shared contract means the
# dashboard, provisioning and tests can never disagree.
DEFAULT_AGENT_MODEL = DEFAULT_REALTIME_MODEL


router = APIRouter(tags=["agents"])


def _tid_or_http(request: Request) -> str:
    """Resolve tenant atau raise HTTP yang jujur (FIX-01 opsi 2).

    403 = user valid tapi benar-benar tanpa tenant (UI: arahkan onboarding).
    503 = store tak terjangkau di semua jalur (UI: tombol muat ulang).
    """
    try:
        return resolve_tenant_strict(request)
    except TenantResolutionError as exc:
        if exc.kind == "infra":
            raise HTTPException(status_code=503, detail="tenant store unreachable — reload the page")
        raise HTTPException(status_code=403, detail="no tenant")

_AGENT_CONFIG_SECTIONS = ("persona", "greeting", "voice", "rules")


# ---------- data access (PostgREST, service role) -----------------------------

def _supabase_ready() -> bool:
    return bool(os.environ.get("SUPABASE_URL", "").strip())


def _sb_headers() -> dict[str, str]:
    key = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
           or os.environ.get("SUPABASE_ANON_KEY", "").strip())
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


_TENANT_COLS = ("id,name,vertical,status,agent_config,agent_config_draft,"
                "workflow_config,config_published_at,owner_id,console_agent_publications(confirmed_at,agent_id)")


def _fetch_tenant_row(tenant_id: str) -> dict[str, Any] | None:
    """Ambil satu baris tenants (kolom draft/publish) via PostgREST."""
    url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/tenants"
    r = httpx.get(url, params={"select": _TENANT_COLS, "id": f"eq.{tenant_id}", "limit": "1"},
                  headers=_sb_headers(), timeout=10.0)
    if r.status_code >= 400:
        return None
    rows = r.json() or []
    return rows[0] if rows else None


def _update_tenant_cols(tenant_id: str, cols: dict[str, Any]) -> bool:
    """PATCH kolom tenants (hanya draft/workflow — published lewat RPC saja)."""
    url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/tenants"
    r = httpx.patch(url, params={"id": f"eq.{tenant_id}"}, headers=_sb_headers(),
                    json=cols, timeout=10.0)
    return r.status_code < 300


def _begin_console_publish(tenant_id: str, attempt: str, token: str) -> dict[str, Any]:
    headers = {**_sb_headers(), "Authorization": f"Bearer {token}"}
    url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/rpc/begin_console_agent_publish"
    try:
        response = httpx.post(url, headers=headers, json={"p_tenant": tenant_id, "p_attempt": attempt}, timeout=10)
    except httpx.HTTPError as exc:
        raise HTTPException(503, "The publish gate is unreachable.") from exc
    if response.is_success:
        return response.json()
    for reason in ("consent_required", "publish_in_progress"):
        if reason in response.text:
            raise HTTPException(409, reason)
    if "publish_not_permitted" in response.text:
        raise HTTPException(403, "Publish access denied.")
    if response.status_code in (401, 403):
        raise HTTPException(response.status_code, "Publish access denied.")
    raise HTTPException(503, "The draft could not be prepared for publishing.")


def _finish_console_publish(tenant_id: str, attempt: str, agent_id: str | None) -> dict[str, Any] | None:
    from src.control_plane import db

    sql = (f"SELECT public.finish_console_agent_publish('{UUID(tenant_id)}','{UUID(attempt)}',"
           f"{db.sql_literal(agent_id)})")
    raw = db.psql_service(sql)
    return json.loads(raw) if raw else None


def _publish_identity(snapshot: dict[str, Any]) -> str | None:
    """Hand the identity snapshot to a bound realtime provider, when present.

    The open-source core ships no voice provider, so publishing without one
    simply records the local publication; ``provider_synced`` reports that.
    """
    from src.providers.registry import get_registry

    provider = get_registry().resolve_or_none("realtime")
    publish = getattr(provider, "publish_identity", None)
    if provider is None or not callable(publish):
        return None
    return publish(snapshot)


def _read_wa_status(request: Request) -> str:
    """Status WA PER-TENANT (container milik pemanggil) — bukan file global
    host yang basi & salah tenant (bug 27 Sep: readiness/integrasi abadi
    'Menunggu scan' walau WA sudah login)."""
    try:
        from src.tenant_status import wa_status_for_token

        return wa_status_for_token(get_bearer_token(request))
    except Exception:
        return "offline"


# ---------- helpers ------------------------------------------------------------

def _canonical(obj: Any) -> str:
    return json.dumps(obj or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _readiness(draft: dict, workflow: dict, wa_status: str) -> list[dict[str, Any]]:
    """Checklist siap terbit (docs/17 §7) — dihitung server."""
    voice = draft.get("voice") or {}
    rules = draft.get("rules") or {}
    items = [
        {"id": "template", "label": "Template dipilih", "done": bool(workflow.get("template"))},
        # LF-024/093: auto-routing was never read by the prompt (item removed); labels
        # say what is checked — chosen/filled, not "tested"/"verified".
        {"id": "voice", "label": "Suara dipilih", "done": bool(draft.get("voice_id") or voice.get("style"))},
        {"id": "prompt", "label": "Kepribadian agen diisi", "done": bool(draft.get("persona") or draft.get("personality"))},
        {"id": "escalation", "label": "Eskalasi disetel",
         "done": rules.get("unsure") is not None or rules.get("human_request") is not None},
        # Kontrak server hanya qr_pending|logged_in|offline — 'connected' tak
        # pernah diproduksi sehingga item ini dulu tak pernah done.
        {"id": "integration", "label": "WhatsApp terhubung", "done": wa_status == "logged_in"},
    ]
    return items


def _empty_payload(tenant_id: str | None, wa_status: str) -> dict[str, Any]:
    return {
        "tenant_id": tenant_id, "name": None, "status": None,
        "draft": {}, "published": {}, "workflow": {}, "published_at": None,
        "dirty": False, "readiness": [], "wa_status": wa_status,
    }


def _tenant_flow_of(row: dict | None) -> dict | None:
    """Alur agen yang sudah tersimpan (draf menang atas terbit), atau None."""
    src = row if isinstance(row, dict) else {}
    for key in ("agent_config_draft", "agent_config"):
        cfg = src.get(key)
        if isinstance(cfg, dict):
            flow = cfg.get("flow")
            if isinstance(flow, dict) and flow.get("needs"):
                return flow
    return None


def _knowledge_document_count(tenant_id: str) -> int | None:
    """Jumlah dokumen RAG aktual untuk tenant.

    Dashboard tidak boleh bergantung pada ``agent_config_draft.knowledge.documentCount``
    yang hanya pernah ditulis oleh wizard lama: upload RAG menyimpan ke
    ``rag_documents`` dan tidak menyentuh draft. Hitung dari sumber dokumen setiap
    kali /api/agents/me dibaca; ``None`` berarti gagal dibaca (pertahankan nilai
    draft lama sebagai fallback), angka 0 tetap menimpa cache lama.
    """
    if not _supabase_ready():
        return None
    try:
        url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/rag_documents"
        r = httpx.get(
            url,
            params={"select": "id", "tenant_id": f"eq.{tenant_id}", "limit": "1"},
            headers={**_sb_headers(), "Prefer": "count=exact"},
            timeout=5.0,
        )
        if r.status_code >= 400:
            return None
        content_range = r.headers.get("content-range", "")
        if "/" in content_range:
            total = content_range.rsplit("/", 1)[-1]
            return int(total) if total.isdigit() else None
        return len(r.json() or [])
    except Exception as e:
        print(f"[agents/me] knowledge count unavailable: {type(e).__name__}", file=sys.stderr)
        return None


def _with_knowledge_count(draft: dict[str, Any], count: int) -> dict[str, Any]:
    out = dict(draft or {})
    knowledge = out.get("knowledge")
    knowledge = dict(knowledge) if isinstance(knowledge, dict) else {}
    knowledge["documentCount"] = count
    out["knowledge"] = knowledge
    return out


def _payload_from_row(row: dict[str, Any], wa_status: str) -> dict[str, Any]:
    draft = row.get("agent_config_draft") or {}
    published = row.get("agent_config") or {}
    workflow = row.get("workflow_config") or {}
    receipt = row.get("console_agent_publications") or {}
    confirmed = receipt.get("confirmed_at") if isinstance(receipt, dict) else None
    agent_id = receipt.get("agent_id") if isinstance(receipt, dict) else None
    provider_at = confirmed if agent_id else None
    return {
        "tenant_id": row.get("id"),
        "name": row.get("name"),
        "status": row.get("status"),
        "draft": draft,
        "published": published,
        "workflow": workflow,
        "published_at": row.get("config_published_at"), "provider_published_at": provider_at,
        "dirty": _canonical(draft) != _canonical(published) or bool(
            row.get("config_published_at") and confirmed != row["config_published_at"]
        ),
        "readiness": _readiness(draft, workflow, wa_status),
        "wa_status": wa_status,
    }


def _merge_dicts(base: dict, patch: dict) -> dict:
    """Deep-merge untuk section dict (voice/rules); nilai None = hapus key."""
    out = dict(base or {})
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge_dicts(out[k], v)
        elif v is None:
            out.pop(k, None)
        else:
            out[k] = v
    return {k: v for k, v in out.items() if v is not None}


def _validate_persona_id(raw: Any) -> str | None:
    """Normalize an opaque persona id.

    The open-source core ships no persona catalogue: a persona id is deployment
    data, accepted as-is after trimming and length validation. ``None`` clears.
    """
    if raw is None:
        return None
    value = str(raw).strip()
    if not value:
        return None
    if len(value) > 120:
        raise HTTPException(status_code=422, detail="persona id is too long")
    return value

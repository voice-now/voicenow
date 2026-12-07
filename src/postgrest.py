"""Helper PostgREST host-side untuk modul yang dulu memakai jembatan container.

``src/unified_server_inbox_bridge_routes.py`` melayani dua peran: (a) route
internal untuk container tenant — dihapus D-24, dan (b) helper baca PostgREST
yang sebenarnya berjalan di host (config tenant, otomasi, timezone). Peran (b)
dipindah ke sini supaya tiket/otomasi tetap berfungsi tanpa container.

Semua fungsi fail-closed: ``None`` berarti "tidak terbaca / tabel belum ada",
bukan "kosong".
"""

from __future__ import annotations

import os
import sys
from typing import Any

import httpx
from fastapi import HTTPException

# Satu klien keep-alive: DNS/TLS tidak diulang tiap panggilan (resolver lambat
# terukur 5/10/15 dtk vs budget 4 dtk). keepalive_expiry harus > interval poll.
_PGRST = httpx.Client(
    timeout=10.0,
    limits=httpx.Limits(max_connections=20, max_keepalive_connections=5, keepalive_expiry=60.0),
)


def _base_url() -> str | None:
    url = (os.environ.get("SUPABASE_URL") or "").strip()
    return f"{url.rstrip('/')}/rest/v1" if url else None


def tenant_owner(tenant_id: str) -> str:
    """owner_id tenant; 404 bila tidak terbaca (pola route internal lama)."""
    from src.unified_server_agent_routes import _fetch_tenant_row

    row = _fetch_tenant_row(tenant_id)
    owner = (row or {}).get("owner_id")
    if not owner:
        raise HTTPException(status_code=404, detail="tenant owner unavailable")
    return str(owner)


def published_config_row(tenant: str, *, include_identity: bool = False) -> dict[str, Any] | None:
    """status + agent_config + pause dalam SATU pembacaan baris tenant."""
    from src.unified_server_agent_routes import _sb_headers

    base = _base_url()
    if base is None:
        return None
    url = f"{base}/tenants"
    select = "status,agent_config,agent_paused,automation_enabled"
    if include_identity:
        select = "name,vertical,timezone," + select
    # 400 = kolom opsional belum ada di DB lama → coba varian lebih kecil.
    for attempt in (
        select,
        "status,agent_config,agent_paused",
        "status,agent_config",
    ):
        try:
            r = _PGRST.get(
                url,
                params={"select": attempt, "id": f"eq.{tenant}", "limit": "1"},
                headers=_sb_headers(),
            )
        except Exception as exc:  # noqa: BLE001 - jaringan: konfigurasi tak terbaca
            print(f"[postgrest] config tenant gagal: {type(exc).__name__}", file=sys.stderr)
            return None
        if r.status_code == 400:
            continue
        if r.status_code >= 400:
            return None
        rows = r.json() or []
        return rows[0] if rows else None
    return None


def tenant_timezone_name(tenant: str) -> str:
    """Nama timezone tenant (IANA) atau string kosong bila tidak terbaca."""
    row = published_config_row(tenant, include_identity=True) or {}
    return str(row.get("timezone") or "").strip()


def automation_rows(tenant: str) -> list[dict[str, Any]] | None:
    """Otomasi aktif milik tenant; ``None`` = tabel belum ada / tidak terbaca."""
    from src.unified_server_agent_routes import _sb_headers

    base = _base_url()
    if base is None:
        return None
    try:
        r = _PGRST.get(
            f"{base}/automations",
            params={
                "select": "id,template_id,status,audience,live",
                "tenant_id": f"eq.{tenant}",
                "status": "eq.active",
                "limit": "100",
            },
            headers=_sb_headers(),
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[postgrest] automations gagal: {type(exc).__name__}", file=sys.stderr)
        return None
    if r.status_code >= 400:
        return None
    rows = r.json() or []
    return [row for row in rows if isinstance(row, dict)]


# Alias nama lama agar pemanggil pra-pivot tetap jalan.
_tenant_owner = tenant_owner
_published_config_row = published_config_row
_tenant_timezone_name = tenant_timezone_name
_automation_rows = automation_rows

__all__ = [
    "_PGRST",
    "_automation_rows",
    "_published_config_row",
    "_tenant_owner",
    "_tenant_timezone_name",
    "automation_rows",
    "published_config_row",
    "tenant_owner",
    "tenant_timezone_name",
]

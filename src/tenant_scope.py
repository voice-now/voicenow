"""SUD-02 — resolve_tenant + scoping helper.

Rules (MUTLAK):
- SUPABASE_URL unset → return TENANT_ID env default (dev fallback only).
- token verified → SELECT id FROM tenants WHERE owner_id=sub AND status<>'deleted' ORDER BY created_at ASC LIMIT 1
  validated as uuid, LIMIT 1 ORDER BY created_at ASC; return None if 0 rows.
- NEVER fallback env for token'd requests.
"""
from __future__ import annotations

import os
import re
import time

from fastapi import Request

from src.control_plane import db

_psql = db.psql
_psql_service = db.psql_service  # compat for tests that patch <module>._psql

_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

# FIX-01: pooler Supabase menggugurkan koneksi psql sekali-tembak
# ("server closed the connection unexpectedly" — flake INT-03). Retry hanya
# untuk marker transient; error SQL lain langsung raise (bukan masalah koneksi).
_TRANSIENT_PSQL_MARKERS = (
    "server closed the connection",
    "connection refused",
    "could not connect",
    "connection reset",
    "timeout",
    "timed out",
)
_PSQL_ATTEMPTS = 3
_PSQL_BACKOFF_S = (0.2, 0.5)


class TenantResolutionError(Exception):
    """Strict resolve failure. kind = "no_tenant" (genuine) | "infra" (store unreachable)."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        super().__init__(kind)


def _sub_from_request(request: Request) -> str | None:
    from src.auth import get_bearer_token

    token = get_bearer_token(request)
    if not token:
        return None
    try:
        from src.auth import verify_jwt

        payload = verify_jwt(token)
    except Exception:
        return None
    sub = payload.get("sub")
    if not sub or not _UUID_RE.match(str(sub)):
        return None
    return str(sub)


def _psql_with_retry(sql: str) -> str:
    last: Exception | None = None
    for attempt in range(_PSQL_ATTEMPTS):
        try:
            return _psql(sql, tuples_only=True)
        except Exception as exc:
            msg = str(exc).lower()
            if not any(m in msg for m in _TRANSIENT_PSQL_MARKERS):
                raise
            last = exc
            if attempt < _PSQL_ATTEMPTS - 1:
                time.sleep(_PSQL_BACKOFF_S[attempt])
    assert last is not None
    raise last


def _postgrest_lookup(sub: str) -> str | None:
    """Fallback via PostgREST service_role (transport HTTPS yang terbukti sehat).

    Dipakai bila psql gagal (pooler flake) atau psql kosong tapi diragukan.
    Service key hanya hidup server-side — pola sama seperti agent_routes.
    """
    import httpx

    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not key:
        raise RuntimeError("postgrest fallback unavailable: missing url/service key")
    r = httpx.get(
        f"{url}/rest/v1/tenants",
        params={"select": "id", "owner_id": f"eq.{sub}", "status": "neq.deleted",
                "order": "created_at.asc", "limit": "1"},
        headers={"apikey": key, "Authorization": f"Bearer {key}"},
        timeout=5.0,
    )
    r.raise_for_status()
    data = r.json() or []
    if data and isinstance(data[0], dict) and data[0].get("id"):
        return str(data[0]["id"])
    return None


def _first_row(out: str) -> str | None:
    for line in out.splitlines():
        line = line.strip()
        if line:
            return line
    return None


def resolve_tenant_strict(request: Request) -> str:
    """Seperti resolve_tenant tapi membedakan kegagalan.

    - return tenant id bila ditemukan (psql, atau fallback PostgREST).
    - raise TenantResolutionError("no_tenant") bila user valid tapi tak punya tenant.
    - raise TenantResolutionError("infra") bila store tak terjangkau di semua jalur.
    """
    if os.environ.get("VN_TENANT_RUNTIME", "") == "1":
        # LF-001: the container has no DB credentials. verify_jwt (inside
        # _sub_from_request) already bound the token's mandatory tenant claim to
        # this container's TENANT_ID (LF-007), so the tenant is that id.
        if _sub_from_request(request) is None:
            raise TenantResolutionError("no_tenant")
        tenant = os.environ.get("TENANT_ID", "").strip()
        if not _UUID_RE.match(tenant):
            raise TenantResolutionError("infra")
        return tenant
    if not os.environ.get("SUPABASE_URL"):
        return os.environ.get("TENANT_ID", "default") or "default"
    sub = _sub_from_request(request)
    if sub is None:
        # Pasca-middleware token selalu ada+valid; tanpa sub = tak ada tenant yang bisa di-resolve.
        raise TenantResolutionError("no_tenant")
    # The owner resolver still owns all settings/billing/consent endpoints. Only
    # the enumerated operational routes may fall back to an active staff login.
    def member_or_missing() -> str:
        from src.tenant_staff_access import actor_for, operational_path

        scope = getattr(request, "scope", {}) or {}
        if operational_path(scope.get("method", ""), scope.get("path", "")):
            try:
                actor = actor_for(sub)
            except Exception as exc:
                raise TenantResolutionError("infra") from exc
            if actor:
                request.state.team_actor = actor
                return actor.tenant_id
        raise TenantResolutionError("no_tenant")

    # validated uuid — escape single quote per admin.py L46-47 pattern
    sub_esc = sub.replace("'", "''")
    # LF-106: a deleted business must never be the one an owner's requests resolve to.
    sql = (f"SELECT id::text FROM public.tenants WHERE owner_id='{sub_esc}' AND status <> 'deleted' "
           "ORDER BY created_at ASC LIMIT 1")
    try:
        out = _psql_with_retry(sql)
    except Exception:
        out = None
    if out is not None:
        row = _first_row(out)
        if row:
            return row
        # psql kosong: klaim genuine, tapi verifikasi via fallback (asuransi salah-DB).
        try:
            fb = _postgrest_lookup(sub)
        except Exception:
            fb = None
        if fb:
            return fb
        return member_or_missing()
    try:
        fb = _postgrest_lookup(sub)
    except Exception as exc:
        raise TenantResolutionError("infra") from exc
    if fb:
        return fb
    return member_or_missing()


def resolve_tenant(request: Request) -> str | None:
    """Resolve tenant_id for request.

    - If SUPABASE_URL unset → dev fallback to TENANT_ID env (default 'default').
    - Else: verify JWT, extract sub, validate uuid, psql lookup tenants.
      Returns tenant id string or None if user has no tenant.
      NEVER falls back to env for token'd requests.

    Kontrak legacy dipertahankan: return None (bukan raise) untuk semua
    kegagalan, sehingga caller lama (ops_routes) dan test lama tak berubah.
    Bedanya hanya pemulihan: flake transient kini di-retry + fallback
    PostgREST sebelum menyerah menjadi None (itulah FIX-01).
    """
    try:
        return resolve_tenant_strict(request)
    except TenantResolutionError:
        return None
    except Exception:
        return None

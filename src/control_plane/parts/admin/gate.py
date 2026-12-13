"""Admin — the JWT + profiles.role gate and its router.

Part of the :mod:`src.control_plane.admin` split; the facade re-exports every name here.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Header, HTTPException
from starlette.concurrency import run_in_threadpool

from src.control_plane import db

_psql = db.psql
_psql_service = db.psql_service  # compat for tests that patch <module>._psql


_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _query_role(sub: str) -> str:
    """Query profiles.role for sub via psql. Returns role string or ''.

    Raises on psql failure so caller can fail-closed → 401.
    """
    from src.control_plane.admin import _psql  # late-bound: tests patch it on the facade

    sub_esc = sub.replace("'", "''")
    sql = f"SELECT role FROM public.profiles WHERE id='{sub_esc}' LIMIT 1"
    out = _psql(sql, tuples_only=True)
    for line in out.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


async def require_admin(authorization: str | None = Header(None)) -> dict:
    """FastAPI dependency: require valid JWT with profiles.role='admin'.

    Fail-closed: any verification or env error → 401; non-admin → 403.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="missing bearer token")

    try:
        from src.auth import verify_jwt

        payload = await run_in_threadpool(verify_jwt, token)
    except PermissionError as e:
        # tenant mismatch etc. — treat as 403 per middleware semantics
        raise HTTPException(status_code=403, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        # Any verify failure (expired, bad sig, jwks missing, env missing) → 401 fail-closed
        raise HTTPException(status_code=401, detail=f"invalid token: {e}")

    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="invalid token: missing sub")

    # psql role check — fail-closed on DB error
    try:
        role = await run_in_threadpool(_query_role, str(sub))
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"auth unavailable: {e}")

    if role != "admin":
        raise HTTPException(status_code=403, detail="admin required")
    return payload


router = APIRouter(prefix="/control/v1/admin", dependencies=[Depends(require_admin)], tags=["control-admin"])

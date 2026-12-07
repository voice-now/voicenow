"""Single _require_admin for /api/* admin routes (P2-1).

Canonical gate, verbatim from src/unified_server_tts_routes.py: JWT path
honours the us._verify_jwt monkeypatch shim (tests) + profiles.role check;
without SUPABASE_URL → local dev bypass. Re-exports
control_plane.admin.require_admin for the JWT path.
"""

from __future__ import annotations

import os
import sys

from fastapi import Header, HTTPException, Request

from src.control_plane.admin import require_admin

__all__ = ["_require_admin", "require_admin"]


async def _require_admin(
    request: Request,
    authorization: str | None = Header(None),
) -> dict:
    if not os.environ.get("SUPABASE_URL"):
        return {"sub": "local", "dev_bypass": True}
    try:
        import src.unified_server as _us  # type: ignore

        if "_verify_jwt" in _us.__dict__:
            if not authorization or not authorization.startswith("Bearer "):
                raise HTTPException(status_code=401, detail="missing bearer token")
            token = authorization[7:].strip()
            if not token:
                raise HTTPException(status_code=401, detail="missing bearer token")
            try:
                payload = _us.__dict__["_verify_jwt"](token)
            except PermissionError as e:
                raise HTTPException(status_code=403, detail=str(e))
            except HTTPException:
                raise
            except Exception as e:
                raise HTTPException(status_code=401, detail=f"invalid token: {e}")
            if not payload.get("sub"):
                raise HTTPException(status_code=401, detail="invalid token: missing sub")
            try:
                from src.control_plane.admin import _query_role

                role = _query_role(str(payload.get("sub")))
            except Exception as e:
                raise HTTPException(status_code=401, detail=f"auth unavailable: {e}")
            if role != "admin":
                raise HTTPException(status_code=403, detail="admin required")
            return payload
    except HTTPException:
        raise
    except Exception as e:
        print(f"[server] suppressed exception: {e}", file=sys.stderr)
    return await require_admin(authorization=authorization)

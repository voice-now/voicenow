"""Kontrak auth antar-tenant untuk route internal (D-24).

Dulu tinggal di ``src/unified_server_inbox_bridge_routes.py`` — jembatan ke
container tenant yang dihapus bersama model container per-tenant. Dua bagian yang
masih dipakai route internal stateless (mis. ``unified_server_team_routes``)
dipisah ke sini:

* :class:`TenantRequest` — body minimal berisi ``tenant_id`` (UUID).
* :func:`require_tenant_key` — Bearer = INGEST_KEY tenant itu sendiri; kunci
  tidak pernah membuka tenant lain (LAUNCH-FINAL LF-003).
"""

from __future__ import annotations

import re
import uuid

from fastapi import HTTPException
from pydantic import BaseModel, Field

_TENANT_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


class TenantRequest(BaseModel):
    """Body minimal route internal: satu tenant UUID."""

    tenant_id: str = Field(min_length=36, max_length=36)


def validated_tenant(tenant_id: str) -> str:
    """Normalisasi UUID tenant; 422 bila bukan UUID yang sah."""
    if not _TENANT_UUID.fullmatch(tenant_id or ""):
        raise HTTPException(status_code=422, detail="invalid tenant")
    return str(uuid.UUID(tenant_id))


def require_tenant_key(tenant_id: str, authorization: str | None) -> str:
    """Bearer = INGEST_KEY milik tenant; mengembalikan tenant yang terverifikasi."""
    from src.control_plane.usage import _verify_ingest_key

    tenant = validated_tenant(tenant_id)
    if not authorization or not authorization.startswith("Bearer ") or not authorization[7:].strip():
        raise HTTPException(status_code=401, detail="invalid or missing bearer token")
    try:
        ok = _verify_ingest_key(authorization[7:].strip(), tenant)
    except (RuntimeError, ValueError):
        raise HTTPException(status_code=503, detail="auth unavailable") from None
    if not ok:
        raise HTTPException(status_code=401, detail="invalid ingest key or unknown tenant")
    return tenant


# Nama lama dipertahankan sebagai alias agar pemanggil pra-pivot tetap jalan.
_require_tenant_key = require_tenant_key
_validated_tenant = validated_tenant

__all__ = [
    "TenantRequest",
    "_require_tenant_key",
    "_validated_tenant",
    "require_tenant_key",
    "validated_tenant",
]

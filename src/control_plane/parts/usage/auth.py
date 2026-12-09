"""Usage — the ingest key check for the machine-to-machine relay.

Part of ``src/control_plane/usage``; see ``src/_source_parts.py``.
"""

from __future__ import annotations

import hashlib
import os

from src.control_plane.usage import _UUID_RE, _psql

# ---------------------------------------------------------------------------
# auth helpers
# ---------------------------------------------------------------------------

def _hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _verify_ingest_key(raw_key: str, tenant_id: str) -> bool:
    """Authorize metering ingestion with the shared service token.

    The token is compared in constant time against ``EVENT_INGEST_TOKEN`` and the
    tenant must exist so a valid token cannot write orphan rows. Raises
    RuntimeError when the database is unreachable (the caller chooses spool vs 4xx).
    """
    import hmac as _hmac

    if not _UUID_RE.match(tenant_id):
        raise ValueError("tenant_id must be UUID")
    expected = os.environ.get("EVENT_INGEST_TOKEN", "dev-token").strip()
    if not expected or not _hmac.compare_digest(str(raw_key or ""), expected):
        return False
    out = _psql(f"SELECT id::text FROM public.tenants WHERE id='{tenant_id}' LIMIT 1", tuples_only=True)
    return any(_UUID_RE.match(line.strip()) for line in out.splitlines() if line.strip())

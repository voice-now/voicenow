"""Usage — POST /usage and the protected spool flush/read routes.

Part of the :mod:`src.control_plane.usage` split; the facade re-exports every name here.
"""

from __future__ import annotations

from fastapi import Header, HTTPException, Request
from fastapi.responses import JSONResponse

from src.control_plane.parts.usage.config import SPOOL_PATH, _is_db_unreachable
from src.control_plane.parts.usage.ingest_routes import router
from src.control_plane.parts.usage.metering import (
    _append_spool,
    _insert_events,
    _normalize_payload,
    flush_spool,
)

@router.post("/usage")
async def post_usage(request: Request, authorization: str | None = Header(None)) -> JSONResponse:
    from src.control_plane.usage import _verify_ingest_key  # late-bound: patched on the facade

    if not authorization or not authorization.startswith("Bearer "):
        return JSONResponse({"detail": "missing bearer token"}, status_code=401)
    raw_key = authorization[7:].strip()
    if not raw_key or len(raw_key) < 8:
        return JSONResponse({"detail": "missing bearer token"}, status_code=401)

    # parse body
    try:
        raw_body = await request.json()
    except Exception:
        return JSONResponse({"detail": "invalid json"}, status_code=400)

    # normalize first to extract tenant_id for auth
    try:
        events = _normalize_payload(raw_body)
    except HTTPException as he:
        return JSONResponse({"detail": he.detail}, status_code=he.status_code)

    tenant_id = events[0]["tenant_id"]
    # auth: verify ingest key against containers row for this tenant
    try:
        ok = _verify_ingest_key(raw_key, tenant_id)
    except RuntimeError as re:
        if _is_db_unreachable(re):
            # DB down → spool + 202 (auth cannot be verified, but metering must survive)
            # We still queue to preserve metering; caller will retry via flush.
            _append_spool(events)
            return JSONResponse({"queued": len(events), "reason": "db_unreachable"}, status_code=202)
        return JSONResponse({"detail": f"db error: {re}"}, status_code=503)
    except ValueError as ve:
        return JSONResponse({"detail": str(ve)}, status_code=400)

    if not ok:
        return JSONResponse({"detail": "invalid ingest key or unknown tenant"}, status_code=401)

    # try insert, spool on DB unreachable
    try:
        _insert_events(events)
    except RuntimeError as re:
        if _is_db_unreachable(re):
            _append_spool(events)
            return JSONResponse({"queued": len(events), "reason": "db_unreachable"}, status_code=202)
        return JSONResponse({"detail": f"db error: {re}"}, status_code=503)
    except Exception as e:
        return JSONResponse({"detail": f"insert failed: {e}"}, status_code=500)

    return JSONResponse({"ok": True, "inserted": len(events)}, status_code=200)


def ingest_default_token_refusal() -> str:
    """LR-10: alasan penolakan bila EVENT_INGEST_TOKEN masih default 'dev-token'
    dalam mode produksi (SUPABASE_URL ter-set, tanpa ALLOW_OPEN_API).
    Mengembalikan '' bila boleh jalan. Dibaca saat request agar perubahan env
    tanpa restart tetap dihormati."""
    import os as _os

    tok = _os.environ.get("EVENT_INGEST_TOKEN", "dev-token").strip()
    if tok and tok != "dev-token":
        return ""
    if not _os.environ.get("SUPABASE_URL"):
        return ""
    if _os.environ.get("ALLOW_OPEN_API", "").strip().lower() in ("1", "true", "yes"):
        return ""
    return (
        "EVENT_INGEST_TOKEN masih default 'dev-token' — set env EVENT_INGEST_TOKEN unik "
        "sebelum menjalankan mode produksi (LR-10)"
    )


def _check_ingest_token(authorization: str | None) -> bool:
    """LR-04: flush/spool hanya untuk pemegang EVENT_INGEST_TOKEN (dibaca saat request)."""
    import hmac as _hmac
    import os as _os

    expected = _os.environ.get("EVENT_INGEST_TOKEN", "dev-token").strip()
    if not authorization or not authorization.startswith("Bearer "):
        return False
    raw = authorization[7:].strip()
    return bool(raw) and _hmac.compare_digest(raw, expected)


@router.post("/usage/flush")
async def post_flush(authorization: str | None = Header(None)) -> JSONResponse:
    reason = ingest_default_token_refusal()
    if reason:
        return JSONResponse({"detail": reason}, status_code=503)
    if not _check_ingest_token(authorization):
        return JSONResponse({"detail": "missing or invalid bearer token"}, status_code=401)
    result = flush_spool()
    if result.get("remaining", 0) > 0 and result.get("flushed", 0) == 0 and "error" in result:
        return JSONResponse(result, status_code=503)
    return JSONResponse(result, status_code=200)


@router.get("/usage/spool")
async def get_spool(authorization: str | None = Header(None)) -> JSONResponse:
    reason = ingest_default_token_refusal()
    if reason:
        return JSONResponse({"detail": reason}, status_code=503)
    if not _check_ingest_token(authorization):
        return JSONResponse({"detail": "missing or invalid bearer token"}, status_code=401)
    if not SPOOL_PATH.exists():
        return JSONResponse({"entries": 0, "path": str(SPOOL_PATH)}, status_code=200)
    try:
        lines = [l for l in SPOOL_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    except Exception:
        lines = []
    return JSONResponse({"entries": len(lines), "path": str(SPOOL_PATH)}, status_code=200)

"""Usage — payload validation, the idempotent insert and the offline spool.

Part of the :mod:`src.control_plane.usage` split; the facade re-exports every name here.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

from fastapi import HTTPException

from src.control_plane.parts.usage.config import (
    SPOOL_PATH,
    _UUID_RE,
    _is_db_unreachable,
    logger,
)

# ---------------------------------------------------------------------------
# payload validation + normalization
# ---------------------------------------------------------------------------


def _normalize_payload(raw) -> list[dict]:
    """Accept dict or list[dict]. Returns list of normalized event dicts.
    Raises HTTPException 400/422 on invalid shape.
    """
    if raw is None:
        raise HTTPException(status_code=400, detail="empty body")
    items = raw if isinstance(raw, list) else [raw]
    if not isinstance(items, list) or not items:
        raise HTTPException(status_code=400, detail="payload must be object or non-empty array")
    if len(items) > 100:
        raise HTTPException(status_code=400, detail="batch too large (max 100)")
    out: list[dict] = []
    for idx, it in enumerate(items):
        if not isinstance(it, dict):
            raise HTTPException(status_code=400, detail=f"item {idx} must be object")
        tid = str(it.get("tenant_id") or "").strip()
        if not _UUID_RE.match(tid):
            raise HTTPException(status_code=400, detail=f"item {idx}: tenant_id must be UUID")
        call_id = it.get("call_id")
        if call_id is not None:
            call_id = str(call_id).strip()
            if not call_id:
                call_id = None
            elif len(call_id) > 128:
                raise HTTPException(status_code=400, detail=f"item {idx}: call_id too long")
            # escape single quote for psql — we later quote via '' escaping
        seconds = it.get("seconds")
        if seconds is None:
            raise HTTPException(status_code=400, detail=f"item {idx}: seconds required")
        try:
            seconds = int(seconds)
        except Exception:
            raise HTTPException(status_code=400, detail=f"item {idx}: seconds must be int")
        if seconds < 0 or seconds > 86400 * 7:
            raise HTTPException(status_code=400, detail=f"item {idx}: seconds out of range")
        kind = str(it.get("kind") or "call_seconds").strip() or "call_seconds"
        if kind not in ("call_seconds", "adjustment"):
            raise HTTPException(status_code=400, detail=f"item {idx}: kind must be call_seconds|adjustment")
        conversation_id = it.get("conversation_id")
        if conversation_id is not None:
            conversation_id = str(conversation_id).strip() or None
            if conversation_id and len(conversation_id) > 160:
                raise HTTPException(status_code=400, detail=f"item {idx}: conversation_id too long")
        reported_at = it.get("reported_at")
        if reported_at is None:
            reported_at = datetime.now(UTC).isoformat()
        else:
            reported_at = str(reported_at).strip()
            # light validation: try parse, fall back to raw iso check
            try:
                # allow any iso-ish, store as-is; psql will cast ::timestamptz
                datetime.fromisoformat(reported_at.replace("Z", "+00:00"))
            except Exception:
                raise HTTPException(status_code=400, detail=f"item {idx}: reported_at must be ISO8601")
        out.append({
            "tenant_id": tid,
            "call_id": call_id,
            "conversation_id": conversation_id,
            "seconds": seconds,
            "kind": kind,
            "reported_at": reported_at,
        })
    # enforce single tenant per batch (auth is per-tenant)
    tids = {e["tenant_id"] for e in out}
    if len(tids) > 1:
        raise HTTPException(status_code=400, detail="batch must have single tenant_id")
    return out


def _sql_escape(s: str | None) -> str:
    if s is None:
        return "NULL"
    return "'" + s.replace("'", "''") + "'"


def _insert_events(events: list[dict]) -> int:
    """Insert events into ``usage_events``. Return the number of NEW rows.

    Idempotent: rows that already exist (unique ``usage_events_call_once``) are not
    counted again, so a retried relay never double-counts usage.
    Raises RuntimeError on DB failure (caller decides spool).
    """
    from src.control_plane.usage import _psql  # late-bound: tests patch it on the facade

    if not events:
        return 0
    vals: list[str] = []
    for e in events:
        tid = e["tenant_id"]  # validated UUID
        call_id_sql = _sql_escape(e["call_id"])
        secs = int(e["seconds"])
        kind_sql = _sql_escape(e["kind"])
        reported_sql = _sql_escape(e["reported_at"])
        vals.append(f"('{tid}'::uuid, {call_id_sql}, {secs}, {kind_sql}, {reported_sql}::timestamptz)")
    # LF-004: container/channel retries a relay whose answer was lost — the partial unique
    # index usage_events_call_once (tenant, call_id, kind='call_seconds') + DO NOTHING
    # keeps a retried call from being counted twice. RETURNING tells us which rows are
    # new, so usage is only recorded for events that really landed.
    sql = (
        "INSERT INTO public.usage_events (tenant_id, call_id, seconds, kind, reported_at) VALUES "
        + ", ".join(vals)
        + " ON CONFLICT DO NOTHING RETURNING tenant_id::text, call_id, seconds::text"
    )
    out = _psql(sql, tuples_only=True)
    inserted: list[tuple[str, str | None, int]] = []
    for line in (out or "").splitlines():
        if not line.strip():
            continue
        parts = line.split("|")
        if len(parts) < 3:
            continue
        tid = parts[0].strip()
        if not _UUID_RE.match(tid):
            continue
        secs_s = parts[-1].strip()
        call_id = "|".join(parts[1:-1]).strip() or None
        inserted.append((tid, call_id, int(secs_s) if secs_s.lstrip("-").isdigit() else 0))
    return len(inserted)


# ---------------------------------------------------------------------------
# spool
# ---------------------------------------------------------------------------


def _append_spool(events: list[dict]) -> None:
    SPOOL_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(SPOOL_PATH, "a", encoding="utf-8") as f:
        f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in events)


def flush_spool() -> dict:
    """Drain spool into usage_events (delete-after-success).

    Returns {flushed: int, remaining: int, errors: []}.
    If DB unreachable, flushed=0 and file untouched.
    """
    if not SPOOL_PATH.exists():
        return {"flushed": 0, "remaining": 0}
    try:
        lines = [l for l in SPOOL_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    except FileNotFoundError:
        return {"flushed": 0, "remaining": 0}
    if not lines:
        try:
            SPOOL_PATH.unlink(missing_ok=True)
        except Exception as e:
            logger.warning("flush_spool unlink swallow: %s", e)
        return {"flushed": 0, "remaining": 0}
    events: list[dict] = []
    for line in lines:
        try:
            obj = json.loads(line)
            # re-validate minimal shape
            if isinstance(obj, dict) and _UUID_RE.match(str(obj.get("tenant_id") or "")):
                events.append(obj)
        except Exception as e:
            logger.warning("flush_spool json swallow: %s", e)
            continue
    if not events:
        try:
            SPOOL_PATH.unlink(missing_ok=True)
        except Exception as e:
            logger.warning("flush_spool unlink swallow: %s", e)
        return {"flushed": 0, "remaining": 0}
    # normalize/validate again (seconds int etc.)
    try:
        norm = _normalize_payload(events if len(events) > 1 else events[0] if len(events)==1 else [])
        # _normalize_payload expects single-tenant; spool may have mixed tenants across lines
        # So we handle mixed by grouping per tenant — insert per batch per tenant
        # Re-group manually if _normalize fails due to multi-tenant
    except HTTPException as he:
        if "single tenant_id" in str(he.detail):
            # mixed tenants across spool lines — flush per tenant group
            from collections import defaultdict
            grouped: dict[str, list[dict]] = defaultdict(list)
            for e in events:
                grouped[e["tenant_id"]].append(e)
            flushed = 0
            errors: list[str] = []
            unreachable = ""
            pending: list[dict] = []  # grup yang BELUM masuk DB
            for tid, grp in grouped.items():
                if unreachable:
                    pending.extend(grp)
                    continue
                try:
                    sub = _normalize_payload(grp if len(grp) > 1 else grp[0])
                    _insert_events(sub)
                    flushed += len(sub)
                except Exception as ex:
                    pending.extend(grp)
                    if _is_db_unreachable(ex):
                        unreachable = str(ex)
                    else:
                        errors.append(str(ex))
            if not pending:
                try:
                    SPOOL_PATH.unlink(missing_ok=True)
                except Exception as e:
                    logger.warning("flush_spool unlink swallow: %s", e)
                return {"flushed": flushed, "remaining": 0}
            # NLC-B7c: grup yang sudah di-INSERT tidak boleh ikut flush berikutnya (dulu
            # file utuh dipertahankan → hitung ganda). ponytail: baris yang di-append
            # selama flush tetap bisa hilang saat replace — sama seperti unlink lama;
            # upgrade = lock file bersama endpoint usage.
            if flushed:
                tmp = SPOOL_PATH.with_suffix(".tmp")
                tmp.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in pending), encoding="utf-8")
                os.replace(tmp, SPOOL_PATH)
            res: dict = {"flushed": flushed, "remaining": len(pending)}
            if unreachable:
                res["error"] = unreachable
            if errors:
                res["errors"] = errors
            return res
        else:
            raise
    try:
        _insert_events(norm)
    except Exception as ex:
        if _is_db_unreachable(ex):
            return {"flushed": 0, "remaining": len(events), "error": str(ex)}
        raise
    # success → delete spool
    try:
        SPOOL_PATH.unlink(missing_ok=True)
    except Exception as e:
        logger.warning("flush_spool unlink swallow: %s", e)
    return {"flushed": len(norm), "remaining": 0}

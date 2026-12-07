"""Usage metering relay: channels -> control plane -> ``usage_events``.

The relay stores append-only voice seconds per tenant; the self-hosted quota
module derives credit consumption (``ceil(seconds / 3)``) from the same rows on
read, so metering and quota never disagree.

POST /control/v1/usage  (machine-to-machine, ingest key - NOT JWT)
  Auth: Authorization: Bearer <raw-key>, compared in constant time against
        ``EVENT_INGEST_TOKEN``; the tenant named in the payload must exist.
  Payload: {tenant_id, call_id, seconds, kind?, reported_at?} or an array.
  Relay: INSERT into public.usage_events through the shared SQL transport.
  When the database is unreachable: append to cache/usage_spool.jsonl (JSONL)
        and return 202 {queued: n}.

Flush: drains the spool into usage_events (delete-after-success). A retried
  relay is idempotent thanks to the partial unique index on
  ``(tenant_id, call_id, kind)`` for ``kind = 'call_seconds'``.

Usage:
  python -m src.control_plane.usage flush
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from datetime import datetime, UTC
from pathlib import Path

logger = logging.getLogger(__name__)

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from src.control_plane import db

_psql = db.psql
_psql_service = db.psql_service  # compat for tests that patch <module>._psql

# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------
SPOOL_PATH = Path(os.environ.get("USAGE_SPOOL_PATH", "cache/usage_spool.jsonl"))
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")




def _is_db_unreachable(exc: Exception) -> bool:
    # NLC-B7: db.psql kini menyanitasi stderr → kenali dari kelasnya, bukan teks.
    if isinstance(exc, (db.DatabaseUnavailableError, db.DatabaseTimeoutError)):
        return True
    msg = str(exc).lower()
    # psql connection errors: could not connect, connection refused, no route to host, timeout
    needles = ["could not connect", "connection refused", "no route to host", "timeout", "could not translate host", "server closed the connection"]
    return any(n in msg for n in needles)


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
    """Insert events ke ``usage_events`` + debit kredit D-24. Return jumlah BARU masuk.

    Idempoten: baris yang sudah ada (unique ``usage_events_call_once``) tidak dihitung
    dan **tidak** didebit lagi, jadi retry relay tidak menggandakan tagihan.
    Raises RuntimeError on DB failure (caller decides spool).
    """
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
    # keeps a retried call from being billed twice. RETURNING tells us which rows are new
    # so kredit hanya didebit untuk event yang benar-benar masuk.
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


# ---------------------------------------------------------------------------
# router
# ---------------------------------------------------------------------------
router = APIRouter(prefix="/control/v1", tags=["control"])


_CALL_ID_RE = re.compile(r"^[\w.:-]{1,80}$")
_VERTICAL_RE = re.compile(r"^[a-z_]{1,32}$")
# Provider-derived/legacy request IDs remain closed. The terminal application
# event CALL_END_REQUEST_EVENT is admitted separately after tenant authentication.
_FOLLOWUP_RELAY_READY = False


@router.post("/tickets")
async def post_ticket(request: Request, authorization: str | None = Header(None)) -> JSONResponse:
    """NR-17: tiket panggilan WA (container tenant) → SQLite host → dashboard /api/tickets.

    Dulu tiket hanya di SQLite container sehingga "saya teruskan ke tim" tak pernah
    sampai ke pemilik. Auth = kunci ingest container (sama dengan /usage).
    """
    if not authorization or not authorization.startswith("Bearer ") or len(authorization) < 15:
        return JSONResponse({"detail": "missing bearer token"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "invalid json"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"detail": "payload must be object"}, status_code=400)
    tenant_id = str(body.get("tenant_id") or "").strip()
    call_id = str(body.get("call_id") or "").strip()
    vertical = str(body.get("vertical") or "").strip()
    status = str(body.get("status") or "open").strip()
    slots = body.get("slots")
    notes = body.get("notes")
    reason = body.get("escalation_reason")
    summary = body.get("ai_summary")
    has_followup = "followup_event_id" in body
    followup_id = body.get("followup_event_id")
    if (not _UUID_RE.match(tenant_id) or not _CALL_ID_RE.match(call_id) or not _VERTICAL_RE.match(vertical)
            or status not in ("open", "escalated") or not isinstance(slots, dict) or len(slots) > 20
            or not all(isinstance(k, str) and len(k) <= 40 and len(str(v)) <= 1000 for k, v in slots.items())
            or (notes is not None and (not isinstance(notes, str) or len(notes) > 1000))
            or (has_followup and (not isinstance(followup_id, str) or not followup_id.strip()
                                  or len(followup_id) > 160 or status != 'open'
                                  or not isinstance(slots.get('kebutuhan'), str)
                                  or not slots['kebutuhan'].strip()
                                  or notes is not None or reason is not None or summary is not None))
            or any(value is not None and (not isinstance(value, str) or len(value) > 1000)
                   for value in (reason, summary))):
        return JSONResponse({"detail": "invalid ticket payload"}, status_code=400)
    try:
        ok = _verify_ingest_key(authorization[7:].strip(), tenant_id)
    except (RuntimeError, ValueError) as e:
        return JSONResponse({"detail": f"auth unavailable: {e}"}, status_code=503)
    if not ok:
        return JSONResponse({"detail": "invalid ingest key or unknown tenant"}, status_code=401)
    from src.telemetry import CALL_END_REQUEST_EVENT
    if has_followup and not _FOLLOWUP_RELAY_READY and followup_id != CALL_END_REQUEST_EVENT:
        return JSONResponse({"detail": "followup event source is not verified"}, status_code=503)
    from src import storage

    try:
        if has_followup:
            tid, changed, stored = storage.create_followup_ticket_with_snapshot(
                tenant_id, call_id, followup_id, vertical, json.dumps(slots, ensure_ascii=False))
        else:
            tid, changed, stored = storage.upsert_call_ticket_with_snapshot(
                tenant_id, call_id, vertical, json.dumps(slots, ensure_ascii=False), status, notes, reason, summary
            )
    except ValueError:
        return JSONResponse({"detail": "followup event conflict or unavailable" if has_followup
                             else "ambiguous call ticket"}, status_code=409)
    if changed:
        try:
            from src.sse_bus import push_event

            push_event({"type": "ticket_created", "ticket_id": tid, "call_id": stored["call_id"],
                        "vertical": stored["vertical"], "slots": json.loads(stored["slots_json"]),
                        "tenant_id": stored["tenant_id"], "status": stored["status"]})
        except Exception as e:
            logger.warning("post_ticket push_event swallow: %s", e)
        if stored.get("status") == "escalated":
            # LF-011: the owner hears about a hand-off even when not watching the dashboard
            # (Resend idempotency key per call dedups relay retries).
            try:
                from src.control_plane import notify

                notify.escalation(tenant_id, str(stored["call_id"]), json.loads(stored["slots_json"] or "{}"),
                                  stored.get("escalation_reason"))
            except Exception as e:
                logger.warning("post_ticket notify swallow: %s", e)
    return JSONResponse({"ok": True, "id": tid}, status_code=200)


@router.post("/calls")
async def post_call(request: Request, authorization: str | None = Header(None)) -> JSONResponse:
    """WA-TIME (3 Nov): baris `calls` panggilan WA (container tenant) → SQLite
    host → dashboard /api/calls + analytics.

    Dulu panggilan WA hanya di SQLite container; halaman Calls membaca SQLite
    host sehingga selalu kosong. Auth = kunci ingest container (sama dengan
    /tickets, /usage). Upsert idempoten by call_id — replay aman. Tanpa isi
    percakapan: baris calls memang metrik saja (transkrip tidak disimpan).
    """
    if not authorization or not authorization.startswith("Bearer ") or len(authorization) < 15:
        return JSONResponse({"detail": "missing bearer token"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "invalid json"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"detail": "payload must be object"}, status_code=400)
    tenant_id = str(body.get("tenant_id") or "").strip()
    call_id = str(body.get("call_id") or "").strip()
    started_at = str(body.get("started_at") or "").strip()
    ended_at = body.get("ended_at")
    caller = body.get("caller")
    turns = body.get("turns")
    e2e = body.get("e2e_median_ms")
    _ts_re = re.compile(r"^\d{4}-\d{2}-\d{2}[T ][0-9:.+Z-]{4,40}$")
    if (not _UUID_RE.match(tenant_id) or not _CALL_ID_RE.match(call_id)
            or not _ts_re.match(started_at)
            or (ended_at is not None and (not isinstance(ended_at, str) or not _ts_re.match(ended_at.strip())))
            or (caller is not None and (not isinstance(caller, str) or len(caller) > 200))
            or (turns is not None and (not isinstance(turns, int) or not 0 <= turns <= 100000))
            or (e2e is not None and (not isinstance(e2e, int) or not 0 <= e2e <= 10_000_000))):
        return JSONResponse({"detail": "invalid call payload"}, status_code=400)
    try:
        ok = _verify_ingest_key(authorization[7:].strip(), tenant_id)
    except (RuntimeError, ValueError) as e:
        return JSONResponse({"detail": f"auth unavailable: {e}"}, status_code=503)
    if not ok:
        return JSONResponse({"detail": "invalid ingest key or unknown tenant"}, status_code=401)
    from src import storage

    try:
        written = storage.upsert_call_record(
            tenant_id, call_id, started_at,
            ended_at=ended_at.strip() if isinstance(ended_at, str) else None,
            caller=caller if isinstance(caller, str) else None,
            turns=turns if isinstance(turns, int) else 0,
            e2e_median_ms=e2e if isinstance(e2e, int) else None,
        )
    except ValueError:
        # call_id sudah tercatat milik tenant lain — tolak tanpa bocor detail
        return JSONResponse({"detail": "call belongs to another tenant"}, status_code=409)
    except Exception as e:
        logger.warning("post_call upsert swallow: %s", e)
        return JSONResponse({"detail": "call upsert failed"}, status_code=500)
    if not written:
        return JSONResponse({"detail": "invalid call payload"}, status_code=400)
    return JSONResponse({"ok": True, "call_id": call_id}, status_code=200)


@router.post("/usage")
async def post_usage(request: Request, authorization: str | None = Header(None)) -> JSONResponse:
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


# ---------------------------------------------------------------------------
# cli: python -m src.control_plane.usage flush
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="python -m src.control_plane.usage", description="Usage spool flush")
    sub = p.add_subparsers(dest="cmd", required=True)
    fl = sub.add_parser("flush", help="drain cache/usage_spool.jsonl into usage_events")
    fl.set_defaults(func=lambda _a: _cli_flush())
    sp = sub.add_parser("spool", help="show spool entries")
    sp.set_defaults(func=lambda _a: _cli_spool())
    args = p.parse_args(argv)
    return args.func(args)


def _cli_flush() -> int:
    res = flush_spool()
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("remaining", 0) == 0 else 1


def _cli_spool() -> int:
    if not SPOOL_PATH.exists():
        print(json.dumps({"entries": 0, "path": str(SPOOL_PATH)}))
        return 0
    lines = [l for l in SPOOL_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    print(json.dumps({"entries": len(lines), "path": str(SPOOL_PATH)}))
    for l in lines[:20]:
        print(l)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

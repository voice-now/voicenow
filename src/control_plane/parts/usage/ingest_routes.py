"""Usage — the /tickets and /calls relay routes used by tenant containers.

Part of the :mod:`src.control_plane.usage` split; the facade re-exports every name here.
"""

from __future__ import annotations

import json
import re

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from src.control_plane.parts.usage.config import _UUID_RE, logger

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
    from src.control_plane.usage import _verify_ingest_key  # late-bound: patched on the facade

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
    from src.control_plane.usage import _verify_ingest_key  # late-bound: patched on the facade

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

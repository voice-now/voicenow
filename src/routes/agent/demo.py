"""Agent routes — DEMO-TRACK admin: traffic and demo analytics (C-ADMIN).

Imported by :mod:`src.unified_server_agent_routes`; see the package docstring of
:mod:`src.routes.agent` for the split layout.
"""
from __future__ import annotations

import csv as _csv
import io as _io
import os
import re as _re
from datetime import datetime as _datetime

from fastapi import Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from src.web_admin_auth import _require_admin

from src.routes.agent.shared import router


# ---------- DEMO-TRACK admin: traffic & demo analytics (C-ADMIN) ---------------
# Read-only admin endpoints. Guard = _require_admin (pola /api/admin/tts, /api/admin/personas).
# Data anonim dari src.storage (demo_sessions/demo_events/demo_page_views). Fail terbuka
# untuk halaman tanpa data (DB belum ada → nol/kosong), jujur 500 bila query error (pola existing).


def _demo_db_ready() -> bool:
    from src import storage

    return storage.DB_PATH.exists()


def _demo_empty_summary(days: int) -> dict:
    return {
        "days": days,
        "start_date": None,
        "end_date": None,
        "total_sessions": 0,
        "completed": 0,
        "active": 0,
        "errors": 0,
        "avg_turns": 0.0,
        "avg_duration": 0.0,
        "by_context": {},
        "by_device": {},
        "funnel": {"pv_total": 0, "pv_sessions": 0, "demo_started": 0, "demo_30s": 0, "pct_demo": 0.0},
    }


def _demo_valid_date(v: str | None) -> str | None:
    """Validasi ringan YYYY-MM-DD (dipakai utk filter tanggal & nama file CSV)."""
    v = (v or "").strip()
    if not v:
        return None
    try:
        _datetime.strptime(v, "%Y-%m-%d")
    except ValueError:
        return None
    return v


def _demo_summary_payload(days: int, status: str | None = None, ctx: str | None = None,
                          device: str | None = None, q: str | None = None) -> dict:
    from src import storage

    if not _demo_db_ready():
        return {"summary": _demo_empty_summary(days), "funnel_daily": [], "top_pages": []}
    try:
        return {
            "summary": storage.demo_traffic_summary(days, status=status, ctx=ctx, device=device, q=q),
            "funnel_daily": storage.demo_funnel_daily(days, status=status, ctx=ctx, device=device, q=q),
            "top_pages": storage.demo_top_pages(days),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"could not read demo data: {e}")


@router.get("/api/admin/demo/traffic", dependencies=[Depends(_require_admin)])
def demo_traffic(request: Request, days: int = 7, status: str | None = None,
                 ctx: str | None = None, device: str | None = None, q: str | None = None):
    """Ringkasan traffic demo: summary + funnel harian + halaman teratas.

    UI-A14: periode kalender WIB + SATU predicate (status/ctx/device/q)
    identik summary/chart/table/sessions/CSV. `pct_demo` = rasio percobaan
    demo atas pageview session_keys (BUKAN konversi signup; dapat >100%).
    """
    days = 30 if int(days) == 30 else 7
    return _demo_summary_payload(days, status=(status or "").strip() or None,
                                 ctx=(ctx or "").strip() or None,
                                 device=(device or "").strip() or None,
                                 q=(q or "").strip() or None)


@router.get("/api/admin/demo/sessions", dependencies=[Depends(_require_admin)])
def demo_sessions(
    request: Request,
    limit: int = 50,
    offset: int = 0,
    date_from: str | None = None,
    date_to: str | None = None,
    status: str | None = None,
    days: int | None = None,
    ctx: str | None = None,
    device: str | None = None,
    q: str | None = None,
):
    """Daftar sesi demo + total (utk pagination). Filter opsional.

    UI-A14: `days` (7|30) dihormati bila date_from/date_to kosong (default
    periode WIB yang sama dengan summary); predicate identik dengan count/CSV.
    """
    from src import storage

    limit = max(1, min(200, int(limit)))
    offset = max(0, int(offset))
    if not _demo_db_ready():
        return {"rows": [], "total": 0, "limit": limit, "offset": offset}
    try:
        page = storage.list_demo_sessions(
            limit=limit,
            offset=offset,
            date_from=_demo_valid_date(date_from),
            date_to=_demo_valid_date(date_to),
            status=(status or "").strip() or None,
            days=(30 if int(days) == 30 else 7) if days is not None else None,
            ctx=(ctx or "").strip() or None,
            device=(device or "").strip() or None,
            q=(q or "").strip() or None,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"could not read demo sessions: {e}")
    page["limit"] = limit
    page["offset"] = offset
    return page


async def _require_demo_history_admin(request: Request, authorization: str | None = Header(None)):
    # No unauthenticated local bypass for durable conversation contents.
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="admin bearer token required")
    if not os.environ.get("SUPABASE_URL"):
        raise HTTPException(status_code=503, detail="admin authentication unavailable")
    return await _require_admin(request, authorization)


@router.get("/api/admin/demo/sessions/{session_id}", dependencies=[Depends(_require_demo_history_admin)])
def demo_session_detail_endpoint(request: Request, session_id: str):
    """Detail satu sesi + timeline events (transcript ringkas dari event detail)."""
    from src import storage

    if not _re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(session_id)):
        raise HTTPException(status_code=404, detail="session not found")
    if not _demo_db_ready():
        raise HTTPException(status_code=404, detail="session not found")
    try:
        detail = storage.demo_session_detail(session_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"could not read the session detail: {e}")
    if not detail.get("session"):
        raise HTTPException(status_code=404, detail="session not found")
    from src.storage.demo_transcripts import read
    detail["transcript"] = read(session_id)
    with storage._conn() as c:
        metric = c.execute('SELECT * FROM demo_call_metrics WHERE session_id=?', (session_id,)).fetchone()
    detail['call_metrics'] = dict(metric) if metric else None
    return JSONResponse(detail, headers={"Cache-Control": "no-store"})


# D-24: /api/admin/demo/prewarm-greeting (cache frasa Omni) DIHAPUS. Sapaan demo
# adalah `first_message` milik ElevenLabs agent, tidak ada audio lokal untuk
# dihangatkan di control plane.


@router.get("/api/admin/demo/sessions/{session_id}/transcript.json", dependencies=[Depends(_require_demo_history_admin)])
def demo_transcript_export(request: Request, session_id: str):
    if not _re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session_id):
        raise HTTPException(status_code=404, detail="session not found")
    from src import storage
    from src.storage.demo_transcripts import read
    if not storage.demo_session_detail(session_id).get("session"):
        raise HTTPException(status_code=404, detail="session not found")
    return JSONResponse(read(session_id), headers={"Cache-Control": "no-store",
        "Content-Disposition": f'attachment; filename="demo-{session_id}.json"'})


@router.get("/api/admin/demo/export.csv", dependencies=[Depends(_require_admin)])
def demo_export_csv(request: Request, days: int = 7, date_from: str | None = None,
                    date_to: str | None = None, status: str | None = None,
                    ctx: str | None = None, device: str | None = None,
                    q: str | None = None):
    """CSV ringkas sesi demo (satu baris per sesi) — file diunduh admin.

    UI-A14: predicate SAMA dengan list/count (periode WIB + filter); cap
    eksplisit 10.000 + baris notice `# truncated:` + header X-Export-* —
    tidak ada silent truncation.
    """
    from src import storage

    days = 30 if int(days) == 30 else 7
    data: dict = {"rows": [], "total": 0, "truncated": False}
    if _demo_db_ready():
        try:
            data = storage.demo_export_rows(
                days,
                date_from=_demo_valid_date(date_from),
                date_to=_demo_valid_date(date_to),
                status=(status or "").strip() or None,
                ctx=(ctx or "").strip() or None,
                device=(device or "").strip() or None,
                q=(q or "").strip() or None,
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"could not prepare the export: {e}")
    rows: list[dict] = data.get("rows", [])

    buf = _io.StringIO()
    w = _csv.writer(buf)
    w.writerow(["id", "started_at", "context", "device", "turns", "duration_sec", "status"])
    for r in rows:
        w.writerow([
            r.get("id"),
            r.get("started_at"),
            r.get("context") or "",
            r.get("device_class") or "",
            r.get("turn_count") if r.get("turn_count") is not None else 0,
            r.get("duration_sec") if r.get("duration_sec") is not None else "",
            r.get("status") or "",
        ])
    if data.get("truncated"):
        w.writerow([f"# truncated: exported {len(rows)} of {data.get('total', 0)} matching rows "
                    f"— narrow filters (days/status/ctx/device/q)"])
    filename = f"demo-sessions-{_datetime.now().strftime('%Y-%m-%d')}.csv"
    return Response(
        content="\ufeff" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                 "X-Export-Total-Matching": str(data.get("total", 0)),
                 "X-Exported-Rows": str(len(rows)),
                 "X-Export-Truncated": "true" if data.get("truncated") else "false"},
    )

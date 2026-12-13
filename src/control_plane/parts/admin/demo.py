"""Admin — the read-only analytics demo endpoints and the CSV cell guard.

Part of the :mod:`src.control_plane.admin` split; the facade re-exports every name here.
"""

from __future__ import annotations

from fastapi import HTTPException
from fastapi.responses import Response

from src.control_plane.parts.admin.gate import router

# ---------- DEMO-TRACK-01: analytics demo publik (admin-only) ----------
# UI-A14: SATU predicate periode WIB + filter (status/ctx/device/q) dipakai
# IDENTIK oleh summary/count/chart/table/sessions/CSV. `days` 7|30 dihormati
# semua endpoint (sessions + CSV mengirim days hari ini — diperbaiki).
# `pct_demo` = demo_started / DISTINCT pageview session_keys (BUKAN konversi
# signup; dapat >100%) — label jujur milik UI (UI-A15).

_DEMO_EXPORT_MAX = 10000


def _demo_days(v: object) -> int:
    try:
        return 30 if int(v) == 30 else 7  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 7


@router.get("/demo/traffic")
def demo_traffic(days: int = 7, status: str | None = None, ctx: str | None = None,
                 device: str | None = None, q: str | None = None):
    from src import storage

    if not storage.DB_PATH.exists():
        return {"summary": {"days": days, "total_sessions": 0, "completed": 0, "active": 0, "errors": 0,
                            "avg_turns": 0, "avg_duration": 0, "by_context": {}, "by_device": {},
                            "funnel": {"pv_total": 0, "pv_sessions": 0, "demo_started": 0, "demo_30s": 0, "pct_demo": 0}},
                "funnel_daily": [], "top_pages": []}
    days = _demo_days(days)
    summary = storage.demo_traffic_summary(days, status=status, ctx=ctx, device=device, q=q)
    return {"summary": summary, "funnel_daily": storage.demo_funnel_daily(days, status=status, ctx=ctx,
            device=device, q=q), "top_pages": storage.demo_top_pages(days)}


@router.get("/demo/sessions")
def demo_sessions(limit: int = 50, offset: int = 0, date_from: str | None = None,
                  date_to: str | None = None, status: str | None = None,
                  days: int | None = None, ctx: str | None = None,
                  device: str | None = None, q: str | None = None):
    from src import storage

    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    if not storage.DB_PATH.exists():
        return {"rows": [], "total": 0}
    return storage.list_demo_sessions(limit=limit, offset=offset, date_from=date_from or None,
                                      date_to=date_to or None, status=status or None,
                                      days=_demo_days(days) if days is not None else None,
                                      ctx=ctx or None, device=device or None, q=q or None)


@router.get("/demo/sessions/{session_id}")
def demo_session(session_id: str):
    from src import storage

    out = storage.demo_session_detail(session_id)
    if out.get("session") is None:
        raise HTTPException(status_code=404, detail="session not found")
    return out


def _csv_safe(cell: object) -> object:
    """Prefix CSV-formula cells (= + - @, tab/CR) with ' so spreadsheets don't execute them."""
    if cell is None:
        return ""
    s = str(cell)
    if s[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


@router.get("/demo/export.csv")
def demo_export(days: int = 7, date_from: str | None = None, date_to: str | None = None,
                status: str | None = None, ctx: str | None = None,
                device: str | None = None, q: str | None = None):
    """CSV sesi demo — predicate SAMA dengan list/count (UI-A07 pola tenants).

    Cap eksplisit 10.000 + baris notice `# truncated:` + header X-Export-*;
    tidak ada silent truncation. Chunked via LIMIT/OFFSET loop di storage.
    """
    from src import storage

    days = _demo_days(days)
    data = storage.demo_export_rows(days, date_from=date_from or None, date_to=date_to or None,
                                    status=status or None, ctx=ctx or None,
                                    device=device or None, q=q or None)
    rows = data.get("rows", [])
    import csv
    import io
    from datetime import date as _date

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "started_at", "context", "device", "turns", "duration_sec", "status"])
    for r in rows:
        w.writerow([_csv_safe(r.get("id")), _csv_safe(r.get("started_at")), _csv_safe(r.get("context") or ""),
                    _csv_safe(r.get("device_class") or ""), r.get("turn_count") or 0,
                    r.get("duration_sec") if r.get("duration_sec") is not None else "",
                    _csv_safe(r.get("status") or "")])
    if data.get("truncated"):
        w.writerow([f"# truncated: exported {len(rows)} of {data['total']} matching rows "
                    f"— narrow filters (days/status/ctx/device/q)"])
    fname = f"demo-sessions-{_date.today().isoformat()}.csv"
    return Response(content="\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"',
                             "X-Export-Total-Matching": str(data.get("total", 0)),
                             "X-Exported-Rows": str(len(rows)),
                             "X-Export-Truncated": "true" if data.get("truncated") else "false"})


@router.get("/ping")
async def admin_ping():
    return {"ok": True}


@router.get("/")
async def admin_root():
    return {"ok": True}

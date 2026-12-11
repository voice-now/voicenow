"""Demo analytics: traffic summary, top pages, funnel and CSV export rows.

Pure read-side aggregation over the demo tables defined in `demo.py`.
Formerly part of src/storage.py (DEMO-TRACK-01).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .connections import _conn
from .demo import (
    _demo_range_where,
    _sql_like_esc_demo,
    _valid_demo_ctx,
    _valid_demo_date,
    _valid_demo_device,
    _valid_demo_q,
    _valid_demo_status,
    demo_period_days,
)


def demo_traffic_summary(
    days: int = 7,
    status: str | None = None,
    ctx: str | None = None,
    device: str | None = None,
    q: str | None = None,
) -> dict:
    """Ringkasan traffic demo untuk admin: sesi, funnel kunjungan→demo, rasio.

    Periode = kalender WIB via demo_period_days (SATU cutoff dengan
    count/chart/table/sessions/CSV). `funnel.pct_demo` = demo_started /
    pv_sessions × 100 — denominator = DISTINCT pageview session_keys,
    BUKAN konversi signup; dapat >100%, label jujur di UI ("rasio percobaan
    demo"). Sesi memakai predicate penuh (status/ctx/device/q); pageview
    memakai periode saja (status tidak berlaku utk kunjungan — dijelaskan).
    """
    start_date, end_date, d = demo_period_days(days)
    st = _valid_demo_status(status)
    cx = _valid_demo_ctx(ctx)
    dv = _valid_demo_device(device)
    qq = _valid_demo_q(q)
    sw, sp = _demo_range_where("started_at", start_date, end_date, st, cx, dv)
    extra, xp = "", []
    if qq:
        like = f"%{_sql_like_esc_demo(qq)}%"
        extra = (
            " AND (id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\') "
            "OR id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\'))"
        )
        xp = [like, like]
    swhere = f" WHERE {sw}{extra}" if sw or extra else ""
    sparams = [*sp, *xp]
    pw, pp = _demo_range_where("ts", start_date, end_date)
    pwhere = f" WHERE {pw}" if pw else ""
    with _conn() as c:
        q1 = lambda sql, *a: c.execute(sql, a).fetchone()[0]  # noqa: E731
        total = q1(f"SELECT COUNT(*) FROM demo_sessions{swhere}", *sparams)
        completed = q1(f"SELECT COUNT(*) FROM demo_sessions{swhere} AND status='ended'"
                       if swhere else "SELECT COUNT(*) FROM demo_sessions WHERE status='ended'", *sparams)
        active = q1(f"SELECT COUNT(*) FROM demo_sessions{swhere} AND status='active'"
                    if swhere else "SELECT COUNT(*) FROM demo_sessions WHERE status='active'", *sparams)
        errors = q1(f"SELECT COUNT(*) FROM demo_sessions{swhere} AND status='error'"
                    if swhere else "SELECT COUNT(*) FROM demo_sessions WHERE status='error'", *sparams)
        avg_turns = q1(f"SELECT COALESCE(AVG(turn_count),0) FROM demo_sessions{swhere}" if swhere
                       else "SELECT COALESCE(AVG(turn_count),0) FROM demo_sessions", *sparams)
        avg_duration = q1(
            f"SELECT COALESCE(AVG(duration_sec),0) FROM demo_sessions{swhere} "
            f"{'AND' if swhere else 'WHERE'} duration_sec IS NOT NULL", *sparams)
        pv_total = q1(f"SELECT COUNT(*) FROM demo_page_views{pwhere}", *pp)
        pv_sess = q1(f"SELECT COUNT(DISTINCT session_key) FROM demo_page_views{pwhere} "
                     f"{'AND' if pwhere else 'WHERE'} session_key IS NOT NULL", *pp)
        demo_30s = q1(
            f"SELECT COUNT(*) FROM demo_sessions{swhere} {'AND' if swhere else 'WHERE'} duration_sec >= 30",
            *sparams)
        by_context = {r[0] or "(tanpa konteks)": r[1] for r in c.execute(
            f"SELECT context, COUNT(*) FROM demo_sessions{swhere} GROUP BY context", sparams)}
        by_device = {r[0] or "unknown": r[1] for r in c.execute(
            f"SELECT device_class, COUNT(*) FROM demo_sessions{swhere} GROUP BY device_class", sparams)}
    pct = round(100.0 * total / pv_sess, 1) if pv_sess else 0.0
    return {
        "days": d,
        "start_date": start_date,
        "end_date": end_date,
        "total_sessions": int(total),
        "completed": int(completed),
        "active": int(active),
        "errors": int(errors),
        "avg_turns": round(float(avg_turns), 1),
        "avg_duration": round(float(avg_duration), 1),
        "by_context": by_context,
        "by_device": by_device,
        "funnel": {
            "pv_total": int(pv_total),
            "pv_sessions": int(pv_sess),
            "demo_started": int(total),
            "demo_30s": int(demo_30s),
            "pct_demo": pct,
        },
    }


def demo_top_pages(days: int = 7, limit: int = 10) -> list[dict]:
    """Halaman teratas periode WIB. NULL referrer/UTM dihitung unik terpisah (NULL AS group)
    — jangan campur dengan string '' agar 'tanpa referrer' tidak jadi satu
    bucket sama dengan referrer kosong dari client lain."""
    start_date, end_date, _ = demo_period_days(days)
    pw, pp = _demo_range_where("ts", start_date, end_date)
    pwhere = f" WHERE {pw}" if pw else ""
    with _conn() as c:
        rows = c.execute(
            f"SELECT path, COUNT(*) AS views, COUNT(DISTINCT COALESCE(session_key, 'anon-' || id)) AS uniques "
            f"FROM demo_page_views{pwhere} "
            f"GROUP BY path ORDER BY views DESC LIMIT ?",
            (*pp, int(limit)),
        ).fetchall()
    return [dict(r) for r in rows]


def demo_funnel_daily(
    days: int = 7,
    status: str | None = None,
    ctx: str | None = None,
    device: str | None = None,
    q: str | None = None,
) -> list[dict]:
    """Deret harian periode WIB — SEMUA hari tercakup (zero-days = 0, bukan hilang).

    Sesi memakai predicate penuh; page_views memakai periode saja (kunjungan
    tak punya status/konteks/perangkat yang sebanding — dijelaskan di UI-A15).
    """
    start_date, end_date, d = demo_period_days(days)
    st = _valid_demo_status(status)
    cx = _valid_demo_ctx(ctx)
    dv = _valid_demo_device(device)
    qq = _valid_demo_q(q)
    sw, sp = _demo_range_where("started_at", start_date, end_date, st, cx, dv)
    extra, xp = "", []
    if qq:
        like = f"%{_sql_like_esc_demo(qq)}%"
        extra = (
            " AND (id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\') "
            "OR id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\'))"
        )
        xp = [like, like]
    swhere = f" WHERE {sw}{extra}" if sw or extra else ""
    sparams = [*sp, *xp]
    pw, pp = _demo_range_where("ts", start_date, end_date)
    pwhere = f" WHERE {pw}" if pw else ""
    with _conn() as c:
        pv = {r[0]: r[1] for r in c.execute(
            f"SELECT substr(ts, 1, 10) AS d, COUNT(*) FROM demo_page_views{pwhere} GROUP BY d", pp)}
        ds = {r[0]: r[1] for r in c.execute(
            f"SELECT substr(started_at, 1, 10) AS d, COUNT(*) FROM demo_sessions{swhere} GROUP BY d", sparams)}
        dn = {r[0]: r[1] for r in c.execute(
            f"SELECT substr(started_at, 1, 10) AS d, COUNT(*) FROM demo_sessions{swhere} "
            f"{'AND' if swhere else 'WHERE'} status='ended' GROUP BY d", sparams)}
    y, m, day = (int(p) for p in start_date.split("-"))
    base = datetime(y, m, day).date()
    out = []
    for i in range(d):
        dt = (base + timedelta(days=i)).isoformat()
        out.append({"date": dt, "page_views": pv.get(dt, 0),
                    "demo_started": ds.get(dt, 0), "completed": dn.get(dt, 0)})
    return out


_DEMO_EXPORT_MAX = 10000


def demo_export_rows(
    days: int = 7,
    date_from: str | None = None,
    date_to: str | None = None,
    status: str | None = None,
    ctx: str | None = None,
    device: str | None = None,
    q: str | None = None,
    limit: int = _DEMO_EXPORT_MAX,
) -> dict:
    """Baris CSV sesi demo — predicate SAMA dengan list/count (jujur, bukan 10k terbaru).

    Cap eksplisit `_DEMO_EXPORT_MAX` (10.000) + notice `truncated` + header
    `X-Export-*`; TIDAK ada silent truncation. Chunked: LIMIT/OFFSET loop di
    handler bila total > cap (UI-A15 streaming bila perlu).
    """
    df = _valid_demo_date(date_from)
    dt = _valid_demo_date(date_to)
    if not df and not dt:
        df, dt, _ = demo_period_days(days)
    st = _valid_demo_status(status)
    cx = _valid_demo_ctx(ctx)
    dv = _valid_demo_device(device)
    qq = _valid_demo_q(q)
    where, params = [], []
    if df:
        where.append("substr(started_at, 1, 10) >= ?")
        params.append(df)
    if dt:
        where.append("substr(started_at, 1, 10) <= ?")
        params.append(dt)
    if st:
        where.append("status = ?")
        params.append(st)
    if cx:
        where.append("context = ?")
        params.append(cx)
    if dv:
        where.append("device_class = ?")
        params.append(dv)
    if qq:
        like = f"%{_sql_like_esc_demo(qq)}%"
        where.append(
            "(id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\') "
            "OR id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\'))"
        )
        params.extend([like, like])
    wsql = (" WHERE " + " AND ".join(where)) if where else ""
    cap = max(1, min(int(limit), _DEMO_EXPORT_MAX))
    with _conn() as c:
        total = c.execute(f"SELECT COUNT(*) FROM demo_sessions{wsql}", params).fetchone()[0]
        rows = c.execute(
            f"SELECT * FROM demo_sessions{wsql} ORDER BY started_at DESC LIMIT ? OFFSET ?",
            (*params, cap + 1, 0),
        ).fetchall()
    rows = [dict(r) for r in rows]
    truncated = len(rows) > cap
    return {"rows": rows[:cap], "total": int(total), "truncated": truncated, "cap": cap}

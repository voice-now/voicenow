"""Demo session tracking: anonymous sessions, events, page views and detail.

WIB calendar helpers live here because every demo query defines its period in
Asia/Jakarta. Formerly part of src/storage.py (DEMO-TRACK-01).
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone

from .connections import _conn


DEMO_WIB = timezone(timedelta(hours=7))  # Asia/Jakarta, tanpa DST

_DEMO_STATUSES = ("active", "ended", "error")
_DEMO_CTX_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,63}$")
_DEMO_DEVICES = ("desktop", "mobile", "tablet", "unknown")


def _demo_now() -> datetime:
    return datetime.now(DEMO_WIB)


def _now_iso() -> str:
    return datetime.now().isoformat()


def demo_period_days(days: int = 7) -> tuple[str, str, int]:
    """Periode kalender WIB jujur: (start_date, end_date, days).

    start/end = tanggal WIB hari ini dan (days-1) hari sebelumnya, inklusif.
    days dinormalisasi ke 7|30 (kontrak UI-A14); start/end dipakai IDENTIK
    oleh summary/count/chart/table/sessions/CSV.
    """
    d = 30 if int(days) == 30 else 7
    today = _demo_now().date()
    start = today - timedelta(days=d - 1)
    return start.isoformat(), today.isoformat(), d


def _demo_range_where(
    col: str,
    start_date: str,
    end_date: str,
    status: str | None = None,
    ctx: str | None = None,
    device: str | None = None,
) -> tuple[str, list]:
    """SATU predicate periode+filter untuk semua query traffic demo.

    start_date/end_date = WIB YYYY-MM-DD inklusif, dibandingkan sebagai
    prefix ISO `YYYY-MM-DD` pada kolom `started_at`/`ts` (kedua kolom
    ditulis `_now_iso()` lokal; prefix tanggal kalender stabil tanpa
    konversi zona per-baris).
    """
    where = [f"substr({col}, 1, 10) >= ?", f"substr({col}, 1, 10) <= ?"]
    params: list = [start_date, end_date]
    if status:
        where.append("status = ?")
        params.append(status)
    if ctx:
        where.append("context = ?")
        params.append(ctx)
    if device:
        where.append("device_class = ?")
        params.append(device)
    return " AND ".join(where), params


def _demo_day_bounds_wib(day_iso: str) -> tuple[str, str]:
    """Batas [start, end) hari kalender WIB sebagai ISO lokal pembanding string.

    `_now_iso()` menulis `datetime.now()` NAIF lokal (tanpa offset); pada host
    UTC+7 (VPS Jakarta) nilainya == waktu WIB. Batas dibangun naif juga —
    perbandingan string vs nilai tersimpan konsisten pada host WIB, dan test
    membuktikan eksklusivitas tengah-malam (23:59:59.999999 < 00:00 besok).
    """
    y, m, d = (int(p) for p in day_iso.split("-"))
    start = datetime(y, m, d, 0, 0, 0)
    end = start + timedelta(days=1)
    return start.isoformat(), end.isoformat()


def _valid_demo_date(v: str | None) -> str | None:
    v = (v or "").strip()
    if not v:
        return None
    try:
        datetime.strptime(v, "%Y-%m-%d")
    except ValueError:
        return None
    return v


def _valid_demo_status(v: str | None) -> str | None:
    v = (v or "").strip()
    return v if v in _DEMO_STATUSES else None


def _valid_demo_ctx(v: str | None) -> str | None:
    v = (v or "").strip()
    if not v or len(v) > 64:
        return None
    return v if _DEMO_CTX_RE.match(v) else None


def _valid_demo_device(v: str | None) -> str | None:
    v = (v or "").strip().lower()
    return v if v in _DEMO_DEVICES else None


def _sql_like_esc_demo(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _valid_demo_q(v: str | None) -> str | None:
    """Search jujur: LIKE-escape atas teks yang server BENAR simpan.

    Sumber: kolom `demo_events.detail` JSON (cap 2000; turn text cap 500 via
    `demo_tracking._clean` di penulis). BUKAN transkrip utuh/audio (tidak ada
    sumbernya). Tabel `demo_tracking` TIDAK ADA di skema — JANGAN query.
    """
    v = (v or "").strip()
    if not v:
        return None
    return v[:100]


def start_demo_session(
    context: str | None = None,
    locale: str | None = None,
    device_class: str | None = None,
    ip_hash: str | None = None,
    user_agent_hash: str | None = None,
    session_key: str | None = None,
) -> str:
    """Buka sesi demo baru; return id (uuid4 hex)."""
    sid = uuid.uuid4().hex
    with _conn() as c:
        c.execute(
            "INSERT INTO demo_sessions (id, started_at, context, locale, device_class, "
            "ip_hash, user_agent_hash, status, session_key) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)",
            (sid, datetime.now(timezone.utc).isoformat(), context, locale, device_class, ip_hash, user_agent_hash, session_key),
        )
        c.commit()
    return sid


def end_demo_session(
    session_id: str | None,
    duration_sec: float | None = None,
    turns: int | None = None,
    status: str = "ended",
    ended_at: str | None = None,
) -> None:
    """Tutup sesi demo. Defensif: session_id None → no-op."""
    if not session_id:
        return
    with _conn() as c:
        row = c.execute('SELECT ended_at FROM demo_sessions WHERE id=?', (session_id,)).fetchone()
        if row and row[0] is not None:
            return
        ended_at = ended_at or datetime.now(timezone.utc).isoformat()
        c.execute(
            "UPDATE demo_sessions SET ended_at = ?, duration_sec = COALESCE(?, duration_sec), "
            "turn_count = COALESCE(?, turn_count), status = ? WHERE id = ?",
            (ended_at, duration_sec, turns, status, session_id),
        )
        c.execute(
            "INSERT INTO demo_events (session_id, ts, event_type, detail) VALUES (?, ?, ?, ?)",
            (session_id, ended_at, "ended", json.dumps({"duration_sec": duration_sec, "status": status})),
        )
        c.commit()


def add_demo_event(
    session_id: str | None,
    event_type: str,
    detail: dict | None = None,
    turn_index: int | None = None,
    session_key: str | None = None,
) -> None:
    """Catat satu event demo. detail dict → JSON (dipotong >2000 char)."""
    if not event_type:
        return
    payload = None
    if detail is not None:
        try:
            payload = json.dumps(detail, ensure_ascii=False, default=str)
        except Exception:
            payload = json.dumps({"_": str(detail)[:500]}, ensure_ascii=False)
        if len(payload) > 2000:
            payload = payload[:2000]
    with _conn() as c:
        c.execute(
            "INSERT INTO demo_events (session_id, session_key, ts, event_type, detail, turn_index) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, session_key, datetime.now(timezone.utc).isoformat(), event_type, payload, turn_index),
        )
        c.commit()


def bump_demo_turn(session_id: str | None, n: int = 1) -> None:
    if not session_id:
        return
    with _conn() as c:
        c.execute("UPDATE demo_sessions SET turn_count = turn_count + ? WHERE id = ?", (n, session_id))
        c.commit()


def add_demo_page_view(
    path: str,
    referrer_host: str | None = None,
    utm_source: str | None = None,
    utm_medium: str | None = None,
    utm_campaign: str | None = None,
    device_class: str | None = None,
    session_key: str | None = None,
    ip_hash: str | None = None,
) -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO demo_page_views (ts, path, referrer_host, utm_source, utm_medium, "
            "utm_campaign, device_class, session_key, ip_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (_now_iso(), path, referrer_host, utm_source, utm_medium, utm_campaign,
             device_class, session_key, ip_hash),
        )
        c.commit()


def list_demo_sessions(
    limit: int = 50,
    offset: int = 0,
    date_from: str | None = None,
    date_to: str | None = None,
    status: str | None = None,
    days: int | None = None,
    ctx: str | None = None,
    device: str | None = None,
    q: str | None = None,
) -> dict:
    """Daftar sesi demo terbaru + total — SATU predicate dengan summary/count/CSV.

    Tanpa `days/date_from/date_to` eksplisit: default periode kalender WIB
    (demo_period_days(7)) agar list selaras summary. `days` (7|30) diutamakan
    bila `date_from/date_to` kosong. Filter tak-valid → None (diabaikan),
    pola sama seperti UI-A07 `_parse_*` (defensif, bukan 422).
    `q` = LIKE-escape atas event detail JSON (turn text cap 500 di penulis).
    """
    df = _valid_demo_date(date_from)
    dt = _valid_demo_date(date_to)
    if not df and not dt and days is not None:
        df, dt, _ = demo_period_days(days)
    elif not df and not dt:
        df, dt, _ = demo_period_days(7)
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
    lim = max(1, min(int(limit), 200))
    off = max(0, int(offset))
    with _conn() as c:
        total = c.execute(f"SELECT COUNT(*) FROM demo_sessions{wsql}", params).fetchone()[0]
        rows = c.execute(
            f"SELECT * FROM demo_sessions{wsql} ORDER BY started_at DESC LIMIT ? OFFSET ?",
            (*params, lim, off),
        ).fetchall()
    return {"rows": [dict(r) for r in rows], "total": int(total)}


def demo_session_detail(session_id: str) -> dict:
    with _conn() as c:
        srow = c.execute("SELECT * FROM demo_sessions WHERE id = ?", (session_id,)).fetchone()
        erows = c.execute(
            "SELECT * FROM demo_events WHERE session_id = ? ORDER BY id ASC", (session_id,)
        ).fetchall()
    return {"session": dict(srow) if srow else None, "events": [dict(r) for r in erows]}

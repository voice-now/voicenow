"""Admin gating — require_admin via JWT + profiles.role check (psql).

Fail-closed: any verify or psql failure → 401 (never bypass).
Route prefix: /control/v1/admin — NOT covered by JWT middleware (middleware only guards /api/*),
so this dependency IS the sole guard.
"""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from src.control_plane import db

_psql = db.psql
_psql_service = db.psql_service  # compat for tests that patch <module>._psql

_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _query_role(sub: str) -> str:
    """Query profiles.role for sub via psql. Returns role string or ''.

    Raises on psql failure so caller can fail-closed → 401.
    """
    sub_esc = sub.replace("'", "''")
    sql = f"SELECT role FROM public.profiles WHERE id='{sub_esc}' LIMIT 1"
    out = _psql(sql, tuples_only=True)
    for line in out.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


async def require_admin(authorization: str | None = Header(None)) -> dict:
    """FastAPI dependency: require valid JWT with profiles.role='admin'.

    Fail-closed: any verification or env error → 401; non-admin → 403.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="missing bearer token")

    try:
        from src.auth import verify_jwt

        payload = await run_in_threadpool(verify_jwt, token)
    except PermissionError as e:
        # tenant mismatch etc. — treat as 403 per middleware semantics
        raise HTTPException(status_code=403, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        # Any verify failure (expired, bad sig, jwks missing, env missing) → 401 fail-closed
        raise HTTPException(status_code=401, detail=f"invalid token: {e}")

    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="invalid token: missing sub")

    # psql role check — fail-closed on DB error
    try:
        role = await run_in_threadpool(_query_role, str(sub))
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"auth unavailable: {e}")

    if role != "admin":
        raise HTTPException(status_code=403, detail="admin required")
    return payload


router = APIRouter(prefix="/control/v1/admin", dependencies=[Depends(require_admin)], tags=["control-admin"])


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


@router.get("/overview")
async def admin_overview():
    try:
        total_out = _psql("SELECT COUNT(*) FROM public.tenants", tuples_only=True)
        total = 0
        for line in total_out.splitlines():
            line = line.strip()
            if line.isdigit():
                total = int(line)
                break
            if line.lstrip("-").isdigit():
                total = int(line)
                break

        by_status: dict[str, int] = {}
        status_out = _psql("SELECT status, COUNT(*) FROM public.tenants GROUP BY status", tuples_only=True)
        for line in status_out.splitlines():
            line = line.strip()
            if not line or "|" not in line:
                continue
            k, v = [p.strip() for p in line.split("|", 1)]
            if k and v.lstrip("-").isdigit():
                by_status[k] = int(v)

        by_state: dict[str, int] = {}
        state_out = _psql("SELECT state, COUNT(*) FROM public.containers GROUP BY state", tuples_only=True)
        for line in state_out.splitlines():
            line = line.strip()
            if not line or "|" not in line:
                continue
            k, v = [p.strip() for p in line.split("|", 1)]
            if k and v.lstrip("-").isdigit():
                by_state[k] = int(v)

        rows: list[dict] = []
        cont_out = _psql(
            "SELECT container_name, state, port, last_heartbeat_at::text "
            "FROM public.containers ORDER BY created_at DESC LIMIT 20"
        , tuples_only=True)
        for line in cont_out.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 4:
                rows.append({
                    "name": parts[0],
                    "state": parts[1],
                    "port": int(parts[2]) if parts[2].lstrip("-").isdigit() else parts[2],
                    "last_heartbeat_at": parts[3] if parts[3] else None,
                })
            elif len(parts) == 3:
                rows.append({"name": parts[0], "state": parts[1], "port": parts[2], "last_heartbeat_at": None})

        usage_total_out = _psql("SELECT COALESCE(SUM(seconds)/60,0)::bigint FROM public.usage_events", tuples_only=True)
        minutes_total = 0
        for line in usage_total_out.splitlines():
            line = line.strip()
            if line.lstrip("-").isdigit():
                minutes_total = int(float(line))
                break

        usage_30d_out = _psql(
            "SELECT COALESCE(SUM(seconds)/60,0)::bigint FROM public.usage_events "
            "WHERE reported_at >= now() - interval '30 days'"
        , tuples_only=True)
        minutes_30d = 0
        for line in usage_30d_out.splitlines():
            line = line.strip()
            if line.lstrip("-").isdigit():
                minutes_30d = int(float(line))
                break

        inv_out = _psql(
            "SELECT COUNT(*), COALESCE(SUM(amount_idr),0) FROM public.invoices WHERE status='paid'"
        , tuples_only=True)
        paid_count = 0
        paid_amount_idr = 0
        for line in inv_out.splitlines():
            line = line.strip()
            if not line or "|" not in line:
                continue
            c, s = [p.strip() for p in line.split("|", 1)]
            if c.lstrip("-").isdigit():
                paid_count = int(c)
            if s.lstrip("-").isdigit():
                paid_amount_idr = int(float(s))
            break

        return {
            "tenants": {"total": total, "by_status": by_status},
            "containers": {"by_state": by_state, "rows": rows},
            "usage": {"minutes_total": minutes_total, "minutes_30d": minutes_30d},
            "invoices": {"paid_count": paid_count, "paid_amount_idr": paid_amount_idr},
        }
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"db unavailable: {e}")


# ---------- UI-A07: tenant list — server query/filter/sort/count/pagination + export ----------
#
# Schema truth (supabase/migrations, verified 2026-10-12): public.tenants has
# NO is_test / city / owner-email / readiness columns. Search covers name only
# (ILIKE); plan_code derives from subscriptions, minutes_used from usage_events.
# Missing contact/quota/readiness render as unknown client-side — never guessed.

_TENANT_SORTS = {
    "created_at": "t.created_at",
    "name": "t.name",
    "status": "t.status",
    "vertical": "t.vertical",
    "minutes_used": "minutes_used",
}
_TENANT_STATUSES = {"draft", "provisioning", "awaiting_qr", "active",
                    "suspended", "expired", "deleted"}
_TENANT_VERTICALS = {"villa", "restaurant", "clinic", "sales_meeting",
                     "retail", "properti", "logistik"}
_TENANT_EXPORT_MAX = 5000
_TENANT_EXPORT_IDS_MAX = 1000


def _sql_like_esc(value: str) -> str:
    return (value.replace("\\", "\\\\").replace("'", "''")
            .replace("%", "\\%").replace("_", "\\_"))


def _tenant_list_clause(q: str | None, status: str | None, vertical: str | None,
                        sort: str, order: str) -> tuple[str, str]:
    """Validate UI-A07 query params → (WHERE clause, ORDER BY clause). 422 on bad input."""
    if sort not in _TENANT_SORTS:
        raise HTTPException(status_code=422,
                            detail=f"sort must be one of {sorted(_TENANT_SORTS)}")
    direction = (order or "desc").lower()
    if direction not in ("asc", "desc"):
        raise HTTPException(status_code=422, detail="order must be 'asc' or 'desc'")
    conds: list[str] = []
    if q:
        if len(q) > 200:
            raise HTTPException(status_code=422, detail="q too long (max 200)")
        conds.append(f"t.name ILIKE '%{_sql_like_esc(q)}%' ESCAPE '\\'")
    if status and status != "all":
        if status not in _TENANT_STATUSES:
            raise HTTPException(status_code=422,
                                detail=f"status must be one of {sorted(_TENANT_STATUSES)}")
        conds.append(f"t.status = '{status}'")
    if vertical and vertical != "all":
        if vertical not in _TENANT_VERTICALS:
            raise HTTPException(status_code=422,
                                detail=f"vertical must be one of {sorted(_TENANT_VERTICALS)}")
        conds.append(f"t.vertical = '{vertical}'")
    where = (" WHERE " + " AND ".join(conds)) if conds else ""
    # tiebreak on id keeps ordering deterministic for equal keys (v3.0 §5: filter
    # before pagination; equal-key rows must not shuffle across pages).
    order_by = (f"{_TENANT_SORTS[sort]} {'ASC' if direction == 'asc' else 'DESC'}, "
                f"t.id {'ASC' if direction == 'asc' else 'DESC'}")
    return where, order_by


def _tenant_select_sql(where: str, order_by: str, limit: int, offset: int) -> str:
    return (
        "SELECT t.id::text, t.name, t.vertical, t.status, "
        "(SELECT plan_code FROM public.subscriptions WHERE tenant_id=t.id AND status='active' LIMIT 1) AS plan_code, "
        "COALESCE((SELECT SUM(seconds)/60 FROM public.usage_events WHERE tenant_id=t.id),0)::bigint AS minutes_used, "
        "t.created_at::text "
        f"FROM public.tenants t{where} ORDER BY {order_by} LIMIT {limit} OFFSET {offset}"
    )


def _tenant_count_sql(where: str) -> str:
    return f"SELECT COUNT(*) FROM public.tenants t{where}"


def _parse_tenant_list_rows(out: str) -> list[dict]:
    rows: list[dict] = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 7:
            continue
        tid, name, vertical, status, plan_code, minutes_used, created_at = parts[:7]
        rows.append({
            "id": tid,
            "name": name,
            "vertical": vertical,
            "status": status,
            "plan_code": plan_code if plan_code else None,
            "minutes_used": int(float(minutes_used)) if minutes_used.lstrip("-").replace(".", "", 1).isdigit() else 0,
            "created_at": created_at,
        })
    return rows


def _parse_count(out: str) -> int:
    for line in out.splitlines():
        line = line.strip()
        if line.lstrip("-").isdigit():
            return int(line)
    return 0


def _csv_safe(cell: object) -> object:
    """Prefix CSV-formula cells (= + - @, tab/CR) with ' so spreadsheets don't execute them."""
    if cell is None:
        return ""
    s = str(cell)
    if s[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


@router.get("/tenants")
async def admin_tenants(limit: int = 50, offset: int = 0,
                        q: str | None = None, status: str | None = None,
                        vertical: str | None = None,
                        sort: str = "created_at", order: str = "desc"):
    # Backward-compatible: old `?limit=` callers keep working, cap 1..100 preserved.
    limit = max(1, min(100, int(limit) if isinstance(limit, int) else 50))
    offset = max(0, int(offset) if isinstance(offset, int) else 0)
    where, order_by = _tenant_list_clause(q, status, vertical, sort, order)
    try:
        total = _parse_count(_psql(_tenant_count_sql(where), tuples_only=True))
        rows = _parse_tenant_list_rows(
            _psql(_tenant_select_sql(where, order_by, limit, offset), tuples_only=True))
        return {"tenants": rows, "total": total, "limit": limit, "offset": offset,
                "sort": sort, "order": (order or "desc").lower()}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"db unavailable: {e}")


@router.get("/tenants/export.csv")
async def admin_tenants_export(q: str | None = None, status: str | None = None,
                               vertical: str | None = None,
                               sort: str = "created_at", order: str = "desc",
                               ids: str | None = None, limit: int = _TENANT_EXPORT_MAX):
    """Server-scoped CSV honoring the SAME predicates as the list endpoint.

    All FILTERED rows (not just the downloaded page). `ids=` selects an explicit
    validated ID set; `limit` caps rows with an explicit truncation notice.
    """
    import csv
    import io
    from datetime import date as _date

    where, order_by = _tenant_list_clause(q, status, vertical, sort, order)
    if ids:
        id_list = [p.strip() for p in ids.split(",") if p.strip()]
        if len(id_list) > _TENANT_EXPORT_IDS_MAX:
            raise HTTPException(status_code=422,
                                detail=f"too many ids (max {_TENANT_EXPORT_IDS_MAX})")
        for tid in id_list:
            if not _UUID_RE.match(tid):
                raise HTTPException(status_code=422, detail=f"invalid tenant id: {tid[:36]}")
        in_list = ",".join(f"'{t}'" for t in id_list)
        where += (" AND " if where else " WHERE ") + f"t.id IN ({in_list})"
    cap = max(1, min(_TENANT_EXPORT_MAX, int(limit) if isinstance(limit, int) else _TENANT_EXPORT_MAX))
    try:
        total = _parse_count(_psql(_tenant_count_sql(where), tuples_only=True))
        rows = _parse_tenant_list_rows(
            _psql(_tenant_select_sql(where, order_by, cap, 0), tuples_only=True))
        truncated = total > len(rows)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["id", "name", "vertical", "status", "plan_code", "minutes_used", "created_at"])
        for r in rows:
            w.writerow([_csv_safe(r["id"]), _csv_safe(r["name"]), _csv_safe(r["vertical"]),
                        _csv_safe(r["status"]), _csv_safe(r.get("plan_code") or ""),
                        r["minutes_used"], _csv_safe(r["created_at"])])
        if truncated:
            w.writerow([f"# truncated: exported {len(rows)} of {total} matching rows "
                        f"— narrow filters or pass ids=..."])
        fname = f"tenants-export-{_date.today().isoformat()}.csv"
        return Response(content="\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{fname}"',
                                 "X-Export-Total-Matching": str(total),
                                 "X-Exported-Rows": str(len(rows)),
                                 "X-Export-Truncated": "true" if truncated else "false"})
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"db unavailable: {e}")


def _fetch_tenant(tenant_id: str) -> dict:
    t_sql = (
        f"SELECT id::text, name, vertical, status, COALESCE(plan_intent::text,''), "
        f"COALESCE(trial_ends_at::text,''), agent_config::text, created_at::text "
        f"FROM public.tenants WHERE id='{tenant_id}' LIMIT 1"
    )
    t_out = _psql(t_sql, tuples_only=True)
    t_line = ""
    for line in t_out.splitlines():
        line = line.strip()
        if line:
            t_line = line
            break
    if not t_line:
        raise HTTPException(status_code=404, detail="tenant not found")
    parts = [p.strip() for p in t_line.split("|")]
    if len(parts) < 8:
        raise HTTPException(status_code=404, detail="tenant not found")
    tid, name, vertical, status, plan_intent, trial_ends_at, agent_cfg_raw, created_at = parts[:8]
    try:
        agent_config = json.loads(agent_cfg_raw) if agent_cfg_raw else {}
    except Exception:
        agent_config = {}
    return {
        "id": tid,
        "name": name,
        "vertical": vertical,
        "status": status,
        "plan_intent": plan_intent if plan_intent else None,
        "trial_ends_at": trial_ends_at if trial_ends_at else None,
        "agent_config": agent_config,
        "created_at": created_at,
    }


def _fetch_subscriptions(tenant_id: str) -> list[dict]:
    s_out = _psql(
        f"SELECT id::text, tenant_id::text, plan_code, status, period_start::text, period_end::text, created_at::text "
        f"FROM public.subscriptions WHERE tenant_id='{tenant_id}' ORDER BY created_at DESC"
    , tuples_only=True)
    subs: list[dict] = []
    for line in s_out.splitlines():
        line = line.strip()
        if not line:
            continue
        p = [x.strip() for x in line.split("|")]
        if len(p) < 7:
            continue
        subs.append({
            "id": p[0],
            "tenant_id": p[1],
            "plan_code": p[2],
            "status": p[3],
            "period_start": p[4],
            "period_end": p[5],
            "created_at": p[6],
        })
    return subs


def _fetch_invoices(tenant_id: str) -> list[dict]:
    i_out = _psql(
        f"SELECT id::text, tenant_id::text, amount_idr, kind, COALESCE(plan_code::text,''), status, provider, COALESCE(paid_at::text,''), created_at::text "
        f"FROM public.invoices WHERE tenant_id='{tenant_id}' ORDER BY created_at DESC"
    , tuples_only=True)
    invs: list[dict] = []
    for line in i_out.splitlines():
        line = line.strip()
        if not line:
            continue
        p = [x.strip() for x in line.split("|")]
        if len(p) < 9:
            continue
        amt_raw = p[2]
        try:
            amt = int(float(amt_raw)) if amt_raw else 0
        except Exception:
            amt = 0
        invs.append({
            "id": p[0],
            "tenant_id": p[1],
            "amount_idr": amt,
            "kind": p[3],
            "plan_code": p[4] if p[4] else None,
            "status": p[5],
            "provider": p[6],
            "paid_at": p[7] if p[7] else None,
            "created_at": p[8],
        })
    return invs


def _fetch_usage(tenant_id: str) -> dict:
    u_total_out = _psql(f"SELECT COALESCE(SUM(seconds)/60,0)::bigint FROM public.usage_events WHERE tenant_id='{tenant_id}'", tuples_only=True)
    minutes_total = 0
    for line in u_total_out.splitlines():
        line = line.strip()
        if line.lstrip("-").isdigit():
            minutes_total = int(float(line))
            break
        if line.replace(".", "", 1).lstrip("-").isdigit():
            minutes_total = int(float(line))
            break
    u_30d_out = _psql(
        f"SELECT COALESCE(SUM(seconds)/60,0)::bigint FROM public.usage_events WHERE tenant_id='{tenant_id}' AND reported_at >= now() - interval '30 days'"
    , tuples_only=True)
    minutes_30d = 0
    for line in u_30d_out.splitlines():
        line = line.strip()
        if line.lstrip("-").isdigit():
            minutes_30d = int(float(line))
            break
        if line.replace(".", "", 1).lstrip("-").isdigit():
            minutes_30d = int(float(line))
            break
    return {"minutes_total": minutes_total, "minutes_30d": minutes_30d}


def _fetch_containers(tenant_id: str) -> list[dict]:
    c_out = _psql(
        f"SELECT id::text, tenant_id::text, container_name, port, state, COALESCE(last_heartbeat_at::text,''), created_at::text "
        f"FROM public.containers WHERE tenant_id='{tenant_id}'"
    , tuples_only=True)
    conts: list[dict] = []
    for line in c_out.splitlines():
        line = line.strip()
        if not line:
            continue
        p = [x.strip() for x in line.split("|")]
        if len(p) < 7:
            continue
        port_raw = p[3]
        try:
            port_val: int | str | None = int(port_raw) if port_raw.lstrip("-").isdigit() else (port_raw if port_raw else None)
        except Exception:
            port_val = port_raw
        conts.append({
            "id": p[0],
            "tenant_id": p[1],
            "container_name": p[2],
            "port": port_val,
            "state": p[4],
            "last_heartbeat_at": p[5] if p[5] else None,
            "created_at": p[6],
        })
    return conts


@router.get("/tenants/{tenant_id}")
async def admin_tenant_detail(tenant_id: str):
    if not _UUID_RE.match(tenant_id):
        raise HTTPException(status_code=400, detail="invalid tenant_id")
    try:
        tenant = _fetch_tenant(tenant_id)
        subs = _fetch_subscriptions(tenant_id)
        invs = _fetch_invoices(tenant_id)
        usage = _fetch_usage(tenant_id)
        conts = _fetch_containers(tenant_id)
        return {
            "tenant": tenant,
            "subscriptions": subs,
            "invoices": invs,
            "usage": usage,
            "containers": conts,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"db unavailable: {e}")


class AiInboxFlag(BaseModel):
    disabled: bool
    reason: str | None = Field(default=None, max_length=300)


def _ai_inbox_flag(tenant_id: str) -> dict:
    """Operator kill switch (tenant_admin_flags); absent table/row = not disabled."""
    if _psql("SELECT (to_regclass('public.tenant_admin_flags') IS NOT NULL)::text", tuples_only=True).strip() != "true":
        return {"disabled": False, "reason": None}
    out = _psql("SELECT json_build_object('disabled', COALESCE(ai_inbox_disabled, false), 'reason', reason)::text "
                f"FROM public.tenant_admin_flags WHERE tenant_id='{tenant_id}'::uuid", tuples_only=True).strip()
    return json.loads(out) if out else {"disabled": False, "reason": None}


@router.get("/tenants/{tenant_id}/ai-inbox")
async def admin_ai_inbox_get(tenant_id: str):
    if not _UUID_RE.match(tenant_id):
        raise HTTPException(status_code=400, detail="invalid tenant_id")
    try:
        return await run_in_threadpool(_ai_inbox_flag, tenant_id)
    except Exception:
        raise HTTPException(status_code=503, detail="db unavailable") from None


@router.post("/tenants/{tenant_id}/ai-inbox")
async def admin_ai_inbox_set(tenant_id: str, body: AiInboxFlag):
    """Stop (or allow again) AI Inbox for one tenant; takes effect at the container's
    next activation refresh (<=45 s). Owners cannot see or clear this switch."""
    if not _UUID_RE.match(tenant_id):
        raise HTTPException(status_code=400, detail="invalid tenant_id")
    reason = "NULL" if not body.reason else "'" + body.reason.replace("'", "''") + "'"
    sql = ("INSERT INTO public.tenant_admin_flags(tenant_id, ai_inbox_disabled, reason, updated_at) "
           f"VALUES ('{tenant_id}'::uuid, {'true' if body.disabled else 'false'}, {reason}, now()) "
           "ON CONFLICT (tenant_id) DO UPDATE SET ai_inbox_disabled=excluded.ai_inbox_disabled, "
           "reason=excluded.reason, updated_at=now()")
    try:
        await run_in_threadpool(_psql, sql)
        return await run_in_threadpool(_ai_inbox_flag, tenant_id)
    except Exception:
        raise HTTPException(status_code=503, detail="db unavailable") from None


# ---------- PRICE-02 (D-15): kode diskon (launching, referral, kupon) ----------
# Tabel service-role saja; validasi di sini sebelum SQL (pola validate_persona).
# Tanpa DELETE: kode dinonaktifkan agar riwayat invoice tetap utuh.
_CODE_RE = re.compile(r"^[A-Z0-9_-]{3,32}$")
_DISCOUNT_PLANS = {"starter", "pro", "business"}
_DISCOUNT_CYCLES = {"monthly", "annual"}
_DISCOUNT_SELECT = (
    "SELECT d.code, d.percent_off, coalesce(array_to_string(d.plan_codes, ','),''), "
    "coalesce(array_to_string(d.billing_cycles, ','),''), d.valid_from::text, coalesce(d.expires_at::text,''), "
    "d.active, coalesce(d.max_redemptions::text,''), d.discounted_payments, d.is_public_promo, "
    "coalesce(replace(replace(d.note, E'\\n', ' '), '|', '/'),''), d.created_at::text, "
    "(SELECT count(DISTINCT i.tenant_id) FROM public.invoices i WHERE i.discount_code=d.code AND i.status='paid'), "
    "public.discount_code_holders(d.code) FROM public.discount_codes d"
)


def _discount_row(line: str) -> dict:
    p = [x.strip() for x in line.split("|")]
    max_r = int(p[7]) if p[7].isdigit() else None
    holders = int(p[13])
    return {
        "code": p[0], "percent_off": int(p[1]),
        "plan_codes": p[2].split(",") if p[2] else None,
        "billing_cycles": p[3].split(",") if p[3] else None,
        "valid_from": p[4], "expires_at": p[5] or None, "active": p[6] == "t",
        "max_redemptions": max_r, "discounted_payments": int(p[8]), "is_public_promo": p[9] == "t",
        "note": p[10] or None, "created_at": p[11],
        "redeemed": int(p[12]), "reserved": holders - int(p[12]),
        "remaining": max(0, max_r - holders) if max_r else None,
    }


def _discount_fields(body: dict, partial: bool) -> dict[str, str]:
    """Validasi → {kolom: literal SQL}. ValueError → 422."""
    from datetime import datetime

    out: dict[str, str] = {}
    if not partial:
        code = str(body.get("code") or "").strip().upper()
        if not _CODE_RE.match(code):
            raise ValueError("kode harus 3–32 karakter A-Z, 0-9, - atau _")
        out["code"] = f"'{code}'"
    if not partial or "percent_off" in body:
        pct = body.get("percent_off")
        if isinstance(pct, bool) or not isinstance(pct, int) or not 1 <= pct <= 50:
            raise ValueError("percent_off harus bilangan bulat 1–50 (maksimal 50%)")
        out["percent_off"] = str(pct)
    for key, allowed in (("plan_codes", _DISCOUNT_PLANS), ("billing_cycles", _DISCOUNT_CYCLES)):
        if key in body:
            val = body[key]
            if val is None or val == []:
                out[key] = "NULL"
            elif isinstance(val, list) and val and all(isinstance(v, str) and v in allowed for v in val):
                out[key] = "ARRAY[" + ",".join(f"'{v}'" for v in sorted(set(val))) + "]::text[]"
            else:
                raise ValueError(f"{key} harus subset dari {sorted(allowed)}")
    for key in ("valid_from", "expires_at"):
        if key in body:
            val = body[key]
            if val in (None, ""):
                if key == "valid_from":
                    raise ValueError("valid_from wajib diisi")
                out[key] = "NULL"
                continue
            try:
                parsed = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
            except ValueError:
                raise ValueError(f"{key} harus tanggal ISO 8601") from None
            out[key] = f"'{parsed.isoformat()}'::timestamptz"
    if "max_redemptions" in body:
        val = body["max_redemptions"]
        if val is None:
            out["max_redemptions"] = "NULL"
        elif isinstance(val, bool) or not isinstance(val, int) or val < 1:
            raise ValueError("max_redemptions harus bilangan bulat ≥ 1 atau kosong")
        else:
            out["max_redemptions"] = str(val)
    if not partial or "discounted_payments" in body:
        val = body.get("discounted_payments", 1)
        if isinstance(val, bool) or not isinstance(val, int) or not 1 <= val <= 12:
            raise ValueError("discounted_payments harus 1–12 pembayaran")
        out["discounted_payments"] = str(val)
    for key in ("active", "is_public_promo"):
        if key in body:
            if not isinstance(body[key], bool):
                raise ValueError(f"{key} harus boolean")
            out[key] = "true" if body[key] else "false"
    if "note" in body:
        note = body["note"]
        if note is not None and (not isinstance(note, str) or len(note) > 200):
            raise ValueError("note maksimal 200 karakter")
        out["note"] = "NULL" if not note else "'" + note.replace("'", "''") + "'"
    return out


def _discount_get(code: str) -> dict | None:
    out = _psql(f"{_DISCOUNT_SELECT} WHERE d.code='{code}'", tuples_only=True)
    for line in out.splitlines():
        if line.strip():
            return _discount_row(line)
    return None


@router.get("/discount-codes")
async def admin_discount_codes_list():
    try:
        out = _psql(f"{_DISCOUNT_SELECT} ORDER BY d.created_at DESC", tuples_only=True)
    except Exception:
        raise HTTPException(status_code=503, detail="db unavailable")
    return {"codes": [_discount_row(line) for line in out.splitlines() if line.strip()]}


@router.post("/discount-codes", status_code=201)
async def admin_discount_codes_create(request: Request, admin: dict = Depends(require_admin)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="invalid json")
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="body must be object")
    try:
        fields = _discount_fields(body, partial=False)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    code = fields["code"].strip("'")
    sub = str(admin.get("sub") or "")
    if _UUID_RE.match(sub):
        fields["created_by"] = f"'{sub}'"
    cols, vals = ", ".join(fields), ", ".join(fields.values())
    # satu promo publik: lepas yang lama dalam statement yang sama (satu transaksi implisit)
    unset = ("UPDATE public.discount_codes SET is_public_promo=false WHERE is_public_promo; "
             if fields.get("is_public_promo") == "true" else "")
    try:
        if _discount_get(code):
            raise HTTPException(status_code=409, detail="kode sudah ada")
        _psql(f"{unset}INSERT INTO public.discount_codes ({cols}) VALUES ({vals})", tuples_only=True)
        return _discount_get(code)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=422, detail="kode ditolak database (cek tanggal dan isian)")


@router.patch("/discount-codes/{code}")
async def admin_discount_codes_update(code: str, request: Request):
    code = code.strip().upper()
    if not _CODE_RE.match(code):
        raise HTTPException(status_code=404, detail="kode tidak ditemukan")
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="invalid json")
    if not isinstance(body, dict) or "code" in body:
        raise HTTPException(status_code=422, detail="body must be object; kode tidak bisa diganti")
    try:
        fields = _discount_fields(body, partial=True)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if not fields:
        raise HTTPException(status_code=422, detail="tidak ada perubahan")
    sets = ", ".join(f"{k}={v}" for k, v in fields.items())
    unset = ("UPDATE public.discount_codes SET is_public_promo=false WHERE is_public_promo AND code<>'"
             f"{code}'; " if fields.get("is_public_promo") == "true" else "")
    try:
        if not _discount_get(code):
            raise HTTPException(status_code=404, detail="kode tidak ditemukan")
        _psql(f"{unset}UPDATE public.discount_codes SET {sets} WHERE code='{code}'", tuples_only=True)
        return _discount_get(code)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=422, detail="perubahan ditolak database (cek tanggal dan isian)")

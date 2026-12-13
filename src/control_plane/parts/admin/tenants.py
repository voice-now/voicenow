"""Admin — tenant list, filtered CSV export and the tenant detail view.

Part of the :mod:`src.control_plane.admin` split; the facade re-exports every name here.
"""

from __future__ import annotations

import json

from fastapi import HTTPException
from fastapi.responses import Response

from src.control_plane.parts.admin.demo import _csv_safe
from src.control_plane.parts.admin.gate import _UUID_RE, router

# ---------- UI-A07: tenant list — server query/filter/sort/count/pagination + export ----------
#
# Schema truth (migrations/0001_init.sql): public.tenants has no is_test / city /
# owner-email / readiness columns. Search covers name only (ILIKE); minutes_used
# derives from usage_events. Missing contact/usage/readiness render as unknown
# client-side — never guessed.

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
        if len(parts) < 6:
            continue
        tid, name, vertical, status, minutes_used, created_at = parts[:6]
        rows.append({
            "id": tid,
            "name": name,
            "vertical": vertical,
            "status": status,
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


@router.get("/tenants")
async def admin_tenants(limit: int = 50, offset: int = 0,
                        q: str | None = None, status: str | None = None,
                        vertical: str | None = None,
                        sort: str = "created_at", order: str = "desc"):
    from src.control_plane.admin import _psql  # late-bound: tests patch it on the facade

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

    from src.control_plane.admin import _psql  # late-bound: tests patch it on the facade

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
        w.writerow(["id", "name", "vertical", "status", "minutes_used", "created_at"])
        for r in rows:
            w.writerow([_csv_safe(r["id"]), _csv_safe(r["name"]), _csv_safe(r["vertical"]),
                        _csv_safe(r["status"]), r["minutes_used"], _csv_safe(r["created_at"])])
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
    from src.control_plane.admin import _psql  # late-bound: tests patch it on the facade

    t_sql = (
        f"SELECT id::text, name, vertical, status, agent_config::text, created_at::text "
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
    if len(parts) < 6:
        raise HTTPException(status_code=404, detail="tenant not found")
    tid, name, vertical, status, agent_cfg_raw, created_at = parts[:6]
    try:
        agent_config = json.loads(agent_cfg_raw) if agent_cfg_raw else {}
    except Exception:
        agent_config = {}
    return {
        "id": tid,
        "name": name,
        "vertical": vertical,
        "status": status,
        "agent_config": agent_config,
        "created_at": created_at,
    }


def _fetch_usage(tenant_id: str) -> dict:
    from src.control_plane.admin import _psql  # late-bound: tests patch it on the facade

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
    from src.control_plane.admin import _psql  # late-bound: tests patch it on the facade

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
        usage = _fetch_usage(tenant_id)
        conts = _fetch_containers(tenant_id)
        return {
            "tenant": tenant,
            "usage": usage,
            "containers": conts,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"db unavailable: {e}")

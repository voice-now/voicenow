"""Admin — the tenant/container/usage overview counters.

Part of the :mod:`src.control_plane.admin` split; the facade re-exports every name here.
"""

from __future__ import annotations

from fastapi import HTTPException

from src.control_plane.parts.admin.gate import router

@router.get("/overview")
async def admin_overview():
    from src.control_plane.admin import _psql  # late-bound: tests patch it on the facade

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

        return {
            "tenants": {"total": total, "by_status": by_status},
            "containers": {"by_state": by_state, "rows": rows},
            "usage": {"minutes_total": minutes_total, "minutes_30d": minutes_30d},
        }
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"db unavailable: {e}")

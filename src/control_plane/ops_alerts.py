"""Daily ops alerts + usage summary (read-only, self-hosted core).

CLI: ``python -m src.control_plane.ops_alerts``

Reads the same database path as :mod:`src.control_plane.usage` (superuser
``db.psql``; every query is a SELECT):
  a. ``usage_24h`` — seconds per tenant over the last 24h versus the operator's
     24h allowance ``OPS_USAGE_ALLOWANCE_MINUTES`` (unset = no usage alert).
     Threshold ``OPS_USAGE_WARN_PCT`` (default 80); reaching 100% marks the
     alert critical.
  b. ``wa_awaiting_qr`` — tenants stuck in ``awaiting_qr`` longer than
     ``OPS_AWAITING_MAX_H`` (default 24h).
  c. ``deletion_request_pending`` / ``retention_due`` — self-serve deletion
     requests waiting for verified registration, and ended accounts whose
     retention window has passed.

Results are written to ``data/ops-alerts.json`` (``OPS_ALERTS_PATH``):
  {generated_at, alerts:[{kind, tenant_id, tenant_name, detail, severity}],
   summary:{tenants, tenants_active, usage_24h_total,
            usage_24h_total_minutes, alerts_total, by_severity}}
Exit code: 0 = no alerts, 1 = alerts present, 2 = database failure.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from src.control_plane import db

_psql = db.psql

ALERTS_PATH = Path(os.environ.get("OPS_ALERTS_PATH", "data/ops-alerts.json"))


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def _warn_pct() -> float:
    return _env_float("OPS_USAGE_WARN_PCT", 80.0)


def _awaiting_max_h() -> float:
    return _env_float("OPS_AWAITING_MAX_H", 24.0)


def _allowance_minutes() -> int | None:
    """Operator-configured 24h call-minute allowance (``None`` = no usage alert)."""
    try:
        minutes = int(os.environ.get("OPS_USAGE_ALLOWANCE_MINUTES", "") or 0)
    except ValueError:
        minutes = 0
    return minutes if minutes > 0 else None


def _rows(sql: str) -> list[list[str]]:
    """``psql -t -A`` output → list of pipe-split rows (empty lines skipped)."""
    out = _psql(sql, tuples_only=True)
    rows: list[list[str]] = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        rows.append(line.split("|"))
    return rows


def _to_int(value: str | None, default: int = 0) -> int:
    try:
        return int(float(str(value).strip()))
    except Exception:  # noqa: BLE001 - malformed cell falls back to the default
        return default


def tenant_counts() -> tuple[int, int]:
    """(total tenants, active tenants)."""
    rows = _rows(
        "SELECT (SELECT COUNT(*) FROM public.tenants), "
        "(SELECT COUNT(*) FROM public.tenants WHERE status='active')"
    )
    if not rows:
        return (0, 0)
    return (_to_int(rows[0][0]), _to_int(rows[0][1] if len(rows[0]) > 1 else "0"))


def usage_24h_per_tenant() -> list[dict]:
    """Usage over the last 24h per tenant with the operator minute allowance."""
    sql = (
        "SELECT u.tenant_id::text, COALESCE(t.name,''), u.sec "
        "FROM (SELECT tenant_id, SUM(seconds)::bigint AS sec FROM public.usage_events "
        "      WHERE ingested_at > now() - interval '24 hours' GROUP BY tenant_id) u "
        "LEFT JOIN public.tenants t ON t.id = u.tenant_id "
        "ORDER BY u.sec DESC"
    )
    allowance = _allowance_minutes()
    out: list[dict] = []
    for row in _rows(sql):
        out.append(
            {
                "tenant_id": row[0],
                "name": row[1] if len(row) > 1 else "",
                "seconds": _to_int(row[2] if len(row) > 2 else "0"),
                "allowance_minutes": allowance,
            }
        )
    return out


def awaiting_qr_too_long() -> list[dict]:
    """Tenants waiting in ``awaiting_qr`` longer than ``OPS_AWAITING_MAX_H``."""
    max_h = _awaiting_max_h()
    sql = (
        "SELECT id::text, name, to_char(updated_at,'YYYY-MM-DD HH24:MI'), "
        "COALESCE(EXTRACT(EPOCH FROM (now() - updated_at))::bigint, 0) "
        "FROM public.tenants WHERE status='awaiting_qr' AND "
        f"updated_at < now() - (interval '1 hour') * {max_h} "
        "ORDER BY updated_at"
    )
    return [
        {
            "tenant_id": r[0],
            "name": r[1] if len(r) > 1 else "",
            "updated_at": r[2] if len(r) > 2 else "",
            "age_seconds": _to_int(r[3] if len(r) > 3 else "0"),
        }
        for r in _rows(sql)
    ]


def pending_deletions() -> list[dict]:
    """Deletion requests in the audit trail not yet registered (deadline +30 days)."""
    present = _rows("SELECT (to_regclass('public.audit_events') IS NOT NULL)::text")
    if not present or present[0][0] != "true":
        return []
    sql = (
        "SELECT a.tenant_id::text, COALESCE(t.name,''), to_char(min(a.created_at),'YYYY-MM-DD'), "
        "to_char(min(a.created_at) + interval '30 days','YYYY-MM-DD') "
        "FROM public.audit_events a LEFT JOIN public.tenants t ON t.id = a.tenant_id "
        "WHERE a.action = 'account.deletion_requested' AND NOT EXISTS ("
        "SELECT 1 FROM public.data_policy_delete_requests r WHERE r.tenant_id = a.tenant_id) "
        "GROUP BY a.tenant_id, t.name ORDER BY 3"
    )
    return [
        {
            "tenant_id": r[0],
            "name": r[1] if len(r) > 1 else "",
            "requested": r[2] if len(r) > 2 else "",
            "deadline": r[3] if len(r) > 3 else "",
        }
        for r in _rows(sql)
    ]


def retention_due() -> list[dict]:
    """Ended accounts whose 30-day retention window passed without registration."""
    present = _rows("SELECT (to_regclass('public.data_policy_delete_requests') IS NOT NULL)::text")
    if not present or present[0][0] != "true":
        return []
    sql = (
        "SELECT t.id::text, COALESCE(t.name,''), to_char(t.updated_at,'YYYY-MM-DD'), "
        "to_char(t.updated_at + interval '30 days','YYYY-MM-DD'), t.status "
        "FROM public.tenants t "
        "WHERE t.status IN ('expired','deleted') AND NOT EXISTS ("
        "SELECT 1 FROM public.data_policy_delete_requests r WHERE r.tenant_id = t.id) "
        "AND t.updated_at < now() - interval '30 days' ORDER BY 3"
    )
    return [
        {
            "tenant_id": r[0],
            "name": r[1] if len(r) > 1 else "",
            "ended": r[2] if len(r) > 2 else "",
            "due": r[3] if len(r) > 3 else "",
            "status": r[4] if len(r) > 4 else "",
        }
        for r in _rows(sql)
    ]


# ---------------------------------------------------------------------------
# Alert assembly
# ---------------------------------------------------------------------------


def _fmt_minutes(minutes: int) -> str:
    return f"{minutes:,}".replace(",", ".")


def build_alerts() -> dict:
    """Collect every alert and the summary (read-only)."""
    alerts: list[dict] = []
    tenants_total, tenants_active = tenant_counts()
    usage_rows = usage_24h_per_tenant()
    warn_pct = _warn_pct()

    total_seconds = 0
    for row in usage_rows:
        total_seconds += row["seconds"]
        allowance = row["allowance_minutes"]
        if not allowance or allowance <= 0:
            continue
        minutes = (row["seconds"] + 59) // 60 if row["seconds"] > 0 else 0
        if minutes <= 0:
            continue
        threshold_minutes = -(-int(allowance * warn_pct) // 100)
        if minutes < threshold_minutes:
            continue
        pct = round(minutes * 100.0 / allowance)
        name = row["name"] or row["tenant_id"]
        alerts.append(
            {
                "kind": "usage_24h",
                "tenant_id": row["tenant_id"],
                "tenant_name": row["name"] or None,
                "detail": (
                    f"Tenant '{name}': 24h usage {_fmt_minutes(minutes)} minutes of the "
                    f"{_fmt_minutes(allowance)}-minute allowance — {pct}% "
                    f"(threshold {int(warn_pct)}%)"
                ),
                "severity": "critical" if minutes >= allowance else "warning",
            }
        )

    for tenant in awaiting_qr_too_long():
        days = tenant["age_seconds"] // 86400
        hours = (tenant["age_seconds"] % 86400) // 3600
        alerts.append(
            {
                "kind": "wa_awaiting_qr",
                "tenant_id": tenant["tenant_id"],
                "tenant_name": tenant["name"] or None,
                "detail": (
                    f"Tenant '{tenant['name'] or tenant['tenant_id']}': awaiting_qr for "
                    f"{days}d {hours}h (since {tenant['updated_at']}) — channel not linked yet"
                ),
                "severity": "warning",
            }
        )

    for req in pending_deletions():
        alerts.append(
            {
                "kind": "deletion_request_pending",
                "tenant_id": req["tenant_id"],
                "tenant_name": req["name"] or None,
                "detail": (
                    f"Tenant '{req['name'] or req['tenant_id']}': deletion requested "
                    f"{req['requested']} — must finish by {req['deadline']}"
                ),
                "severity": "critical",
            }
        )

    for due in retention_due():
        alerts.append(
            {
                "kind": "retention_due",
                "tenant_id": due["tenant_id"],
                "tenant_name": due["name"] or None,
                "detail": (
                    f"Tenant '{due['name'] or due['tenant_id']}': account ended "
                    f"{due['ended']} — call/reservation data must be purged since "
                    f"{due['due']} (account + 30 days); register the verified deletion"
                ),
                "severity": "warning",
            }
        )

    by_severity: dict[str, int] = {}
    for alert in alerts:
        by_severity[alert["severity"]] = by_severity.get(alert["severity"], 0) + 1

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "alerts": alerts,
        "summary": {
            "tenants": tenants_total,
            "tenants_active": tenants_active,
            "usage_24h_total": total_seconds,
            "usage_24h_total_minutes": (total_seconds + 59) // 60 if total_seconds > 0 else 0,
            "alerts_total": len(alerts),
            "by_severity": by_severity,
        },
    }


def live_summary() -> dict:
    """Compact live summary for /api/admin/ops (no file writes)."""
    tenants_total, tenants_active = tenant_counts()
    rows = usage_24h_per_tenant()
    total_seconds = sum(row["seconds"] for row in rows)
    per_tenant = []
    for row in rows:
        minutes = (row["seconds"] + 59) // 60 if row["seconds"] > 0 else 0
        allowance = row["allowance_minutes"]
        pct = round(minutes * 100.0 / allowance) if allowance and allowance > 0 else None
        per_tenant.append(
            {
                "tenant_id": row["tenant_id"],
                "name": row["name"] or None,
                "minutes": minutes,
                "allowance_minutes": allowance,
                "percent": pct,
            }
        )
    return {
        "tenants": tenants_total,
        "tenants_active": tenants_active,
        "usage_24h_total": total_seconds,
        "usage_24h_total_minutes": (total_seconds + 59) // 60 if total_seconds > 0 else 0,
        "per_tenant": per_tenant,
    }


def read_alerts_file() -> dict | None:
    """Read ``data/ops-alerts.json`` when present and valid; otherwise ``None``."""
    if not ALERTS_PATH.exists():
        return None
    try:
        obj = json.loads(ALERTS_PATH.read_text(encoding="utf-8"))
        if isinstance(obj, dict) and isinstance(obj.get("alerts"), list):
            return obj
    except Exception as e:  # noqa: BLE001 - stale file is not fatal
        print(f"[ops-alerts] ignoring unreadable file: {e}", file=sys.stderr)
    return None


# ---------------------------------------------------------------------------
# CLI — python -m src.control_plane.ops_alerts
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="python -m src.control_plane.ops_alerts",
        description="Daily ops alerts -> data/ops-alerts.json",
    )
    parser.add_argument(
        "--print", action="store_true", help="also print the JSON result to stdout"
    )
    args = parser.parse_args(argv)
    try:
        data = build_alerts()
    except Exception as e:  # noqa: BLE001 - CLI contract: exit 2 on DB failure
        print(f"[ops-alerts] failed: {e}", file=sys.stderr)
        return 2
    ALERTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = ALERTS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ALERTS_PATH)
    if args.print:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(
            json.dumps(
                {
                    "alerts": data["summary"]["alerts_total"],
                    "file": str(ALERTS_PATH),
                    "summary": data["summary"],
                },
                ensure_ascii=False,
            )
        )
    return 1 if data["alerts"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Admin gating — require_admin via JWT + profiles.role check (psql).

Fail-closed: any verify or psql failure → 401 (never bypass).
Route prefix: /control/v1/admin — NOT covered by JWT middleware (middleware only guards /api/*),
so this dependency IS the sole guard.

Split layout (``src/control_plane/parts/admin/``), imported in this order:

  gate       the JWT + profiles.role dependency and the router
  demo       read-only analytics demo endpoints (incl. the CSV cell guard)
  overview   tenant/container/usage counters
  tenants    tenant list, filtered CSV export and the detail view
  flags      the per-tenant AI Inbox kill switch

The import order is load-bearing: every part registers its routes on the one
router from ``gate``, so the route table stays exactly as it was.

This module is a monkeypatch seam: tests patch ``_psql`` on this path and
``src.web_admin_auth`` imports ``_query_role`` from it. The parts therefore
resolve ``_psql`` through this module at call time, never at import time, and
every name is re-exported here unchanged.
"""
from __future__ import annotations

# gate
from src.control_plane.parts.admin.gate import (
    _UUID_RE,
    _psql,
    _psql_service,
    _query_role,
    require_admin,
    router,
)

# demo
from src.control_plane.parts.admin.demo import (
    _DEMO_EXPORT_MAX,
    _csv_safe,
    _demo_days,
    admin_ping,
    admin_root,
    demo_export,
    demo_session,
    demo_sessions,
    demo_traffic,
)

# overview
from src.control_plane.parts.admin.overview import admin_overview

# tenants
from src.control_plane.parts.admin.tenants import (
    _TENANT_EXPORT_IDS_MAX,
    _TENANT_EXPORT_MAX,
    _TENANT_SORTS,
    _TENANT_STATUSES,
    _TENANT_VERTICALS,
    _fetch_containers,
    _fetch_tenant,
    _fetch_usage,
    _parse_count,
    _parse_tenant_list_rows,
    _sql_like_esc,
    _tenant_count_sql,
    _tenant_list_clause,
    _tenant_select_sql,
    admin_tenant_detail,
    admin_tenants,
    admin_tenants_export,
)

# flags
from src.control_plane.parts.admin.flags import (
    AiInboxFlag,
    _ai_inbox_flag,
    admin_ai_inbox_get,
    admin_ai_inbox_set,
)

__all__ = [
    "AiInboxFlag",
    "_DEMO_EXPORT_MAX",
    "_TENANT_EXPORT_IDS_MAX",
    "_TENANT_EXPORT_MAX",
    "_TENANT_SORTS",
    "_TENANT_STATUSES",
    "_TENANT_VERTICALS",
    "_UUID_RE",
    "_ai_inbox_flag",
    "_csv_safe",
    "_demo_days",
    "_fetch_containers",
    "_fetch_tenant",
    "_fetch_usage",
    "_parse_count",
    "_parse_tenant_list_rows",
    "_psql",
    "_psql_service",
    "_query_role",
    "_sql_like_esc",
    "_tenant_count_sql",
    "_tenant_list_clause",
    "_tenant_select_sql",
    "admin_ai_inbox_get",
    "admin_ai_inbox_set",
    "admin_overview",
    "admin_ping",
    "admin_root",
    "admin_tenant_detail",
    "admin_tenants",
    "admin_tenants_export",
    "demo_export",
    "demo_session",
    "demo_sessions",
    "demo_traffic",
    "require_admin",
    "router",
]

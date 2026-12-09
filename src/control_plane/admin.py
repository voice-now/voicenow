"""Admin gating — require_admin via JWT + profiles.role check (psql).

Fail-closed: any verify or psql failure → 401 (never bypass).
Route prefix: /control/v1/admin — NOT covered by JWT middleware (middleware only guards /api/*),
so this dependency IS the sole guard.

Split layout (``src/control_plane/parts/admin/``), loaded in this order by
``src/_source_parts.py``:

  gate       the JWT + profiles.role dependency and the router
  demo       read-only analytics demo endpoints (incl. the CSV cell guard)
  overview   tenant/container/usage counters
  tenants    tenant list, filtered CSV export and the detail view
  flags      the per-tenant AI Inbox kill switch

This module is a monkeypatch seam: tests patch ``_psql`` on this path and
``src.web_admin_auth`` imports ``_query_role`` from it. The parts are executed
into this module's namespace, not imported as submodules, so every call site
keeps reading the patched name and ``from src.control_plane.admin import ...``
stays unchanged.
"""
from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/admin",
    ("gate", "demo", "overview", "tenants", "flags"),
)

del load_parts

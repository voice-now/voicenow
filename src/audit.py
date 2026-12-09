"""Owner activity log ("Log Aktivitas") and the account-deletion request (LAUNCH-FINAL LF-098).

The middleware records allowlisted, successful (< 400) mutating customer requests
after the response has gone out: a bounded background pool writes through
psql_service, and every failure is logged with the "[audit]" prefix and never
reaches the caller. Logs carry action keys and error types only, never tokens,
bodies or phone numbers. Detail holds whitelisted non-personal fields only
(never message text, phone numbers or guest names). A handler may enrich its
event by setting request.state.audit_detail (scalar values, same rule).

Only the business owner is recorded: every insert is guarded by
tenants.owner_id = actor, so a stale tenant claim cannot file an event under a
business the caller does not own. Wiring (src/unified_server.py, integrator):
``install(app)`` after the JWT middleware, then ``app.include_router(router)``.

Split layout (``src/parts/audit/``), loaded in this order by
``src/_source_parts.py``:

  catalog     categories, the route→event rules and the excluded-route reasons
  writer      the validated insert and the bounded background submit pool
  middleware  the ASGI tee, event derivation and AuditMiddleware/install
  router      GET /api/audit, the client event and account deletion routes

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.audit import ...``, ``dir()`` and every
monkeypatched name on this path keep working unchanged (``tests/conftest.py``
patches ``_submit``).
"""
from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/audit",
    ("catalog", "writer", "middleware", "router"),
)

del load_parts

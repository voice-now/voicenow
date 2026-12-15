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

Split layout (``src/parts/audit/``), imported in this order:

  catalog     categories, the route→event rules and the excluded-route reasons
  writer      the validated insert and the bounded background submit pool
  middleware  the ASGI tee, event derivation and AuditMiddleware/install
  router      GET /api/audit, the client event and account deletion routes

The import order is load-bearing: the middleware and the router register their
routes on the single router defined by ``router`` after the catalog and writer
are in place.

Every name the parts define is re-exported here unchanged, so
``from src.audit import ...`` and ``dir()`` keep working.

``tests/conftest.py`` patches ``_submit`` on this path, so the parts resolve it
through this module at call time instead of binding it at import time.
"""
from __future__ import annotations

# catalog
from src.parts.audit.catalog import CATEGORIES, CLIENT_ACTIONS, DELETION_ACTION, EXCLUDED, ROUTES, Rule

# writer
from src.parts.audit.writer import (
    _ACTION,
    _BACKLOG,
    _CAP,
    _KEY,
    _MODE_ACTIONS,
    _MUTATING,
    _POOL,
    _REF,
    _identity,
    _insert,
    _literal,
    _printable,
    _resolve_identity,
    _scalar,
    _submit,
    _uuid,
    record,
)

# middleware
from src.parts.audit.middleware import (
    AuditMiddleware,
    _detail,
    _event,
    _is_json,
    _json,
    _record_request,
    _target,
    install,
)

# router
from src.parts.audit.router import (
    ClientEvent,
    DeletionRequest,
    _cursor,
    _deletion,
    _deletion_body,
    _not_owner,
    _owned,
    _page,
    _session,
    _unavailable,
    client_event,
    deletion_status,
    list_audit,
    request_deletion,
    router,
)

__all__ = [
    "AuditMiddleware",
    "CATEGORIES",
    "CLIENT_ACTIONS",
    "ClientEvent",
    "DELETION_ACTION",
    "DeletionRequest",
    "EXCLUDED",
    "ROUTES",
    "Rule",
    "_ACTION",
    "_BACKLOG",
    "_CAP",
    "_KEY",
    "_MODE_ACTIONS",
    "_MUTATING",
    "_POOL",
    "_REF",
    "_cursor",
    "_deletion",
    "_deletion_body",
    "_detail",
    "_event",
    "_identity",
    "_insert",
    "_is_json",
    "_json",
    "_literal",
    "_not_owner",
    "_owned",
    "_page",
    "_printable",
    "_resolve_identity",
    "_record_request",
    "_scalar",
    "_session",
    "_submit",
    "_target",
    "_unavailable",
    "_uuid",
    "client_event",
    "deletion_status",
    "install",
    "list_audit",
    "record",
    "request_deletion",
    "router",
]

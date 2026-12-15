"""Audit — validated insert and the bounded background submit pool.

Part of the :mod:`src.audit` split; the facade re-exports every name here.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from src.parts.audit.catalog import CATEGORIES
from src.control_plane import db


_MUTATING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_CAP = 16_384  # JSON bytes read for detail fields; a larger body yields no detail
_KEY = re.compile(r"[a-z][a-z0-9_]{0,31}")
_ACTION = re.compile(r"[a-z]+\.[a-z_]{1,40}")
_REF = re.compile(r"[A-Za-z0-9_-]{1,64}")
_MODE_ACTIONS = {"human": "inbox.takeover", "ai": "inbox.resume"}

# ponytail: one small process-local pool; events past the backlog are dropped and
# logged. A durable outbox is the upgrade if dropped events ever show up in logs.
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="audit")
_BACKLOG = threading.BoundedSemaphore(500)


def _submit(fn, *args) -> None:
    """Run fn off the request path; never raises."""
    backlog = _BACKLOG
    if not backlog.acquire(blocking=False):
        print("[audit] dropped: write backlog full", file=sys.stderr)
        return

    def run() -> None:
        try:
            fn(*args)
        except Exception as e:  # background work must never surface
            print(f"[audit] background task failed: {type(e).__name__}", file=sys.stderr)
        finally:
            backlog.release()

    try:
        _POOL.submit(run)
    except Exception as e:  # interpreter shutdown
        backlog.release()
        print(f"[audit] dropped: {type(e).__name__}", file=sys.stderr)


def _uuid(value) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def _literal(value: str) -> str:
    """SQL string literal, escaped as ai_inbox_consent._literal; NUL cannot travel in a psql argument.

    Kept for callers that still render literals; new SQL binds ``%s`` params.
    """
    return "'" + value.replace("\x00", "").replace("'", "''") + "'"


def _printable(value: str, limit: int) -> str:
    # Control characters out: jsonb rejects \u0000 and logs/UI never need them.
    return "".join(ch for ch in value if ch.isprintable())[:limit].strip()


def _scalar(value):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value if abs(value) <= 10**12 else None
    if isinstance(value, str):
        return _printable(value, 120) or None
    return None  # objects, lists and floats are never recorded


def _identity(claims) -> tuple[str, str, str | None] | None:
    """(tenant, actor, email) from verified JWT claims, or None without a business claim."""
    if not isinstance(claims, dict):
        return None
    meta = claims.get("app_metadata")
    tenant = _uuid(meta.get("tenant_id")) if isinstance(meta, dict) else None
    actor = _uuid(claims.get("sub"))
    if not tenant or not actor:
        return None
    email = claims.get("email")
    email = _printable(email, 320) if isinstance(email, str) else ""
    return tenant, actor, email or None


def _resolve_identity(claims) -> tuple[str, str, str | None] | None:
    """Claim identity, or the actor's owned business resolved from the store.

    Local/self-hosted GoTrue tokens do not always carry ``app_metadata.tenant_id``.
    Falling back to the same ownership lookup the rest of the API uses keeps
    owner audit history and account-deletion self-service working without
    trusting a tenant id from the request body. Non-owners still resolve to
    ``None`` and are refused by the owner-only audit routes/writes.
    """
    who = _identity(claims)
    if who is not None:
        return who
    if not isinstance(claims, dict):
        return None
    actor = _uuid(claims.get("sub"))
    if not actor:
        return None
    try:
        from src.tenant_staff_access import actor_for

        access = actor_for(actor)
    except Exception:
        return None
    if access is None or access.role != "owner":
        return None
    email = claims.get("email")
    email = _printable(email, 320) if isinstance(email, str) else ""
    return str(access.tenant_id), actor, email or None


def _insert(tenant_id: str, actor_id: str, actor_email: str | None, action: str, category: str,
            target: str | None = None, detail: dict | None = None, *, staff: bool = False) -> bool:
    """Insert one event. False = the actor does not own the business; raises on store errors."""
    tenant, actor = _uuid(tenant_id), _uuid(actor_id)
    if not tenant or not actor or category not in CATEGORIES or not _ACTION.fullmatch(action):
        raise ValueError("invalid audit event")
    body = json.dumps(detail or {}, ensure_ascii=True, separators=(",", ":"))
    if staff:
        authority = ("EXISTS(SELECT 1 FROM public.tenant_staff m WHERE m.tenant_id=t.id "
                     "AND m.user_id=%s::uuid AND m.state='active')")
    else:
        authority = "t.owner_id = %s::uuid"
    sql = ("WITH ins AS (INSERT INTO public.audit_events "
           "(tenant_id, actor_id, actor_email, action, category, target, detail) "
           "SELECT t.id, %s::uuid, %s, %s, %s, %s, %s::jsonb "
           f"FROM public.tenants t WHERE t.id = %s::uuid AND {authority} "
           "RETURNING 1) SELECT count(*) FROM ins")
    params = (actor, actor_email, action, category, target, body, tenant, actor)
    row = db.query_service_one(sql, params)
    return bool(row and int(row[0]) == 1)


def record(tenant_id: str, actor_id: str, actor_email: str | None, action: str, category: str,
           target: str | None = None, detail: dict | None = None) -> bool:
    """Best-effort insert for a business the actor owns. Never raises."""
    try:
        if _insert(tenant_id, actor_id, actor_email, action, category, target, detail):
            return True
        print(f"[audit] not recorded {action}: actor does not own the business", file=sys.stderr)
    except Exception as e:
        print(f"[audit] not recorded {action}: {type(e).__name__}", file=sys.stderr)
    return False

"""Tenant work access. Owner administration continues to use the owner-only resolver."""

from __future__ import annotations

import json
import os
import re
from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, Request

from src.control_plane import db

# Only operational endpoints can admit a signed, tenant-confirmed staff identity.
_GET = re.compile(
    r"/api/(?:ops/state|reservations|ticket-promises(?:/(?:thread(?:-sources)?|metrics))?|tickets(?:/[0-9]+(?:/promise|/manual-call-followups|/wa-draft|/wa-intents)?)?|tickets/actions/wa-(?:draft|intents)|inbox/(?:capabilities|channels|conversations|messages|status))"
)
_POST = re.compile(
    r"/api/(?:tickets/[0-9]+/(?:promise/(?:answer|send|manual|receipt)|manual-call-followups|wa-intents)|tickets/actions/wa-intents|ticket-promises/(?:from-chat|chat-source)|inbox/(?:reply|mode|state|assign))"
)
_PATCH = re.compile(r"/api/tickets/(?:[0-9]+|actions/state)")
_PUT = re.compile(r"/api/tickets/[0-9]+/promise")
_OPERATIONS = {"GET": _GET, "POST": _POST, "PATCH": _PATCH, "PUT": _PUT}
# A fresh request gets its own verified lookup; detached jobs never use this context.
runtime_operation = ContextVar("tenant_staff_runtime_operation", default=False)


@dataclass(frozen=True)
class StaffAccess:
    tenant_id: str
    user_id: str
    role: str


def operational_path(method: str, path: str) -> bool:
    rule = _OPERATIONS.get(method)
    return bool(rule and rule.fullmatch(path))


def _uuid(value: str) -> str:
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(422, "invalid identifier") from exc


def actor_for(user_id: str, tenant_id: str | None = None) -> StaffAccess | None:
    user_id = _uuid(user_id)
    tenant_filter = f"AND t.id='{_uuid(tenant_id)}'::uuid" if tenant_id else ""
    # Prefer an owned business when this user administers one. Within that role
    # this uses the same oldest-active-tenant rule as the existing owner resolver.
    sql = f"""SELECT json_build_object('tenant_id', t.id, 'user_id', '{user_id}'::uuid,
        'role', CASE WHEN t.owner_id='{user_id}' THEN 'owner' ELSE 'staff' END)
        FROM public.tenants t WHERE t.status <> 'deleted' {tenant_filter}
        AND (t.owner_id='{user_id}' OR EXISTS (SELECT 1 FROM public.tenant_staff m
          WHERE m.user_id='{user_id}' AND m.tenant_id=t.id AND m.state='active'))
        ORDER BY (t.owner_id='{user_id}') DESC, t.created_at, t.id LIMIT 1"""
    try:
        row = db.psql_service(sql)
        return StaffAccess(**json.loads(row)) if row else None
    except (RuntimeError, ValueError, TypeError) as exc:
        raise HTTPException(503, "team access unavailable") from exc


def _runtime_actor(tenant_id: str, user_id: str) -> StaffAccess | None:
    """D-24: tidak ada lagi runtime container tenant.

    Akses staf dibaca langsung dari Supabase (``require_staff_member``), jadi
    jalur "runtime" selalu kosong dan fail-closed.
    """
    return None


def runtime_staff_allowed(user_id: str, tenant_id: str) -> bool:
    if not runtime_operation.get() or os.environ.get("VN_TENANT_RUNTIME") != "1":
        return False
    actor = _runtime_actor(tenant_id, user_id)
    return actor is not None and actor.role == "staff"


def require_staff_member(tenant_id: str, user_id: str) -> bool:
    if os.environ.get("VN_TENANT_RUNTIME") == "1":
        return (
            tenant_id == os.environ.get("TENANT_ID")
            and _runtime_actor(tenant_id, user_id) is not None
        )
    return actor_for(user_id, tenant_id) is not None


def resolve_staff_access(request: Request) -> StaffAccess:
    from src.tenant_scope import _sub_from_request

    user_id = _sub_from_request(request)
    if not user_id:
        raise HTTPException(401, "sign in required")
    if os.environ.get("VN_TENANT_RUNTIME") == "1":
        actor = _runtime_actor(os.environ.get("TENANT_ID", ""), user_id)
    else:
        actor = actor_for(user_id)
    if actor is None:
        raise HTTPException(403, "team access required")
    request.state.team_actor = actor
    return actor

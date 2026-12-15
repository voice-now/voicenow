"""Audit — GET /api/audit, client event and account-deletion routes.

Part of the :mod:`src.audit` split; the facade re-exports every name here.
"""
from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.concurrency import run_in_threadpool

from src.parts.audit.catalog import CATEGORIES, CLIENT_ACTIONS, DELETION_ACTION
from src.parts.audit.writer import _insert, _resolve_identity, _uuid
from src.control_plane import db


# ---------------------------------------------------------------------------
# Router: GET /api/audit, POST /api/audit/client-event, /api/account/deletion-request
# ---------------------------------------------------------------------------

router = APIRouter(tags=["audit"])


def _session(request: Request):
    """(tenant, actor, email) or the 401/403 response."""
    claims = getattr(request.state, "jwt_claims", None)
    if not isinstance(claims, dict) or not _uuid(claims.get("sub")):
        return JSONResponse({"detail": "authentication required"}, status_code=401)
    who = _resolve_identity(claims)
    if who is None:
        return JSONResponse({"detail": "no business for this account"}, status_code=403)
    return who


def _unavailable(what: str, error: Exception) -> JSONResponse:
    print(f"[audit] {what} failed: {type(error).__name__}", file=sys.stderr)
    return JSONResponse({"detail": "activity store unavailable"}, status_code=503)


def _not_owner() -> JSONResponse:
    return JSONResponse({"detail": "business not owned by this account"}, status_code=403)


def _owned() -> str:
    """SQL selecting the caller's business; binds tenant then actor."""
    return ("SELECT t.id FROM public.tenants t WHERE t.id = %s::uuid "
            "AND t.owner_id = %s::uuid AND t.status <> 'deleted'")


def _cursor(value: str) -> str | None:
    try:
        moment = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.isoformat()


def _page(tenant: str, actor: str, limit: int, before: str | None, category: str | None) -> dict | None:
    where = ""
    params: list = [tenant, actor]
    if category:
        where += " AND e.category = %s"
        params.append(category)
    if before:
        where += " AND e.created_at < %s::timestamptz"
        params.append(before)
    params.append(limit + 1)
    # ponytail: created_at alone is the cursor; now() differs per transaction (µs),
    # so two events of one business sharing a page boundary is not a real case.
    out = db.query_service_json(
        f"WITH owned AS ({_owned()}), "
        "page AS (SELECT e.id, e.created_at, e.actor_email, e.action, e.target, e.detail "
        f"FROM public.audit_events e JOIN owned o ON o.id = e.tenant_id WHERE true{where} "
        "ORDER BY e.created_at DESC, e.id DESC LIMIT %s) "
        "SELECT json_build_object('owned', EXISTS (SELECT 1 FROM owned), 'events', "
        "coalesce((SELECT json_agg(p ORDER BY p.created_at DESC, p.id DESC) FROM page p), '[]'::json))::text",
        params,
    )
    data = json.loads(out) if isinstance(out, str) else out
    if not data or not isinstance(data, dict):
        return None
    if not data.get("owned"):
        return None
    events = data["events"][:limit]
    more = len(data["events"]) > limit
    return {"events": events, "next_before": events[-1]["created_at"] if more else None}


@router.get("/api/audit")
async def list_audit(request: Request, limit: int = Query(50, ge=1, le=100),
                     before: str | None = None, category: str | None = None):
    who = _session(request)
    if isinstance(who, JSONResponse):
        return who
    category = category or None
    if category is not None and category not in CATEGORIES:
        return JSONResponse({"detail": "unknown category"}, status_code=422)
    cursor = _cursor(before) if before else None
    if before and cursor is None:
        return JSONResponse({"detail": "before must be an ISO 8601 timestamp"}, status_code=422)
    tenant, actor, _ = who
    try:
        page = await run_in_threadpool(_page, tenant, actor, limit, cursor, category)
    except Exception as e:
        return _unavailable("list", e)
    return page if page is not None else _not_owner()


class ClientEvent(BaseModel):
    model_config = ConfigDict(strict=True)

    action: Literal["export.calls", "export.tickets", "export.inbox",
                    "account.password_changed", "account.signed_out_all"]
    rows: int | None = Field(None, ge=0, le=10_000_000)


@router.post("/api/audit/client-event")
async def client_event(request: Request, body: ClientEvent):
    who = _session(request)
    if isinstance(who, JSONResponse):
        return who
    # Row counts only mean something for exports; other callers may send rows: 0.
    detail = {"rows": body.rows} if body.rows is not None and body.action.startswith("export.") else {}
    try:
        stored = await run_in_threadpool(_insert, *who, body.action, CLIENT_ACTIONS[body.action], None, detail)
    except Exception as e:
        return _unavailable("client event", e)
    return {"ok": True} if stored else _not_owner()


class DeletionRequest(BaseModel):
    confirm: StrictBool


def _deletion(tenant: str, actor: str, email: str | None, create: bool) -> dict | None:
    """Earliest deletion request of an owned business (inserting one when asked and absent)."""
    prior = ("SELECT min(e.created_at) AS at FROM public.audit_events e "
             "WHERE e.tenant_id = %s::uuid AND e.action = %s")
    result = ("'requested_at', r.at, 'deadline_at', r.at + interval '30 days')::text")
    if create:
        sql = (f"WITH owned AS ({_owned()}), prior AS ({prior}), "
               "ins AS (INSERT INTO public.audit_events (tenant_id, actor_id, actor_email, action, category) "
               "SELECT o.id, %s::uuid, %s, %s, 'account' "
               "FROM owned o, prior p WHERE p.at IS NULL RETURNING created_at) "
               "SELECT json_build_object('owned', EXISTS (SELECT 1 FROM owned), "
               "'created', EXISTS (SELECT 1 FROM ins), " + result + " "
               "FROM (SELECT coalesce((SELECT created_at FROM ins), (SELECT at FROM prior)) AS at) r")
        params = (tenant, actor, tenant, DELETION_ACTION, actor, email, DELETION_ACTION)
        # The advisory lock is its own statement: the CTE then reads a snapshot
        # taken after a concurrent request committed, so a double submit inserts once.
        with db.service_session() as session:
            session.one(
                "SELECT pg_advisory_xact_lock(hashtext('audit.deletion_request'), hashtext(%s))",
                (tenant,),
            )
            out = session.json(sql, params)
    else:
        sql = (f"WITH owned AS ({_owned()}), prior AS ({prior}) "
               "SELECT json_build_object('owned', EXISTS (SELECT 1 FROM owned), 'created', false, "
               + result + " FROM prior r")
        out = db.query_service_json(sql, (tenant, actor, tenant, DELETION_ACTION))
    data = json.loads(out) if isinstance(out, str) else out
    if not data or not isinstance(data, dict):
        return None
    if not data.get("owned"):
        return None
    if create and not data.get("requested_at"):
        raise RuntimeError("deletion request not stored")
    return data


def _deletion_body(state: dict) -> dict:
    return {"requested_at": state.get("requested_at"), "deadline_at": state.get("deadline_at")}


@router.get("/api/account/deletion-request")
async def deletion_status(request: Request):
    who = _session(request)
    if isinstance(who, JSONResponse):
        return who
    tenant, actor, _ = who
    try:
        state = await run_in_threadpool(_deletion, tenant, actor, None, False)
    except Exception as e:
        return _unavailable("deletion status", e)
    return _deletion_body(state) if state is not None else _not_owner()


@router.post("/api/account/deletion-request")
async def request_deletion(request: Request, body: DeletionRequest):
    if body.confirm is not True:
        return JSONResponse({"detail": "confirm must be true"}, status_code=422)
    who = _session(request)
    if isinstance(who, JSONResponse):
        return who
    tenant, actor, email = who
    try:
        state = await run_in_threadpool(_deletion, tenant, actor, email, True)
    except Exception as e:
        return _unavailable("deletion request", e)
    if state is None:
        return _not_owner()
    if state.get("created"):
        from src.control_plane import notify

        from src.audit import _submit  # late-bound: ``tests/conftest.py`` patches it on the facade

        _submit(notify.account_deletion_requested, tenant, email, state["requested_at"], state["deadline_at"])
    return _deletion_body(state)

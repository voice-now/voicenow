"""Admin — the per-tenant AI Inbox kill switch.

Part of the :mod:`src.control_plane.admin` split; the facade re-exports every name here.
"""

from __future__ import annotations

import json

from fastapi import HTTPException
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from src.control_plane.parts.admin.gate import _UUID_RE, router

class AiInboxFlag(BaseModel):
    disabled: bool
    reason: str | None = Field(default=None, max_length=300)


def _ai_inbox_flag(tenant_id: str) -> dict:
    """Operator kill switch (tenant_admin_flags); absent table/row = not disabled."""
    from src.control_plane.admin import _psql  # late-bound: tests patch it on the facade

    if _psql("SELECT (to_regclass('public.tenant_admin_flags') IS NOT NULL)::text", tuples_only=True).strip() != "true":
        return {"disabled": False, "reason": None}
    out = _psql("SELECT json_build_object('disabled', COALESCE(ai_inbox_disabled, false), 'reason', reason)::text "
                f"FROM public.tenant_admin_flags WHERE tenant_id='{tenant_id}'::uuid", tuples_only=True).strip()
    return json.loads(out) if out else {"disabled": False, "reason": None}


@router.get("/tenants/{tenant_id}/ai-inbox")
async def admin_ai_inbox_get(tenant_id: str):
    if not _UUID_RE.match(tenant_id):
        raise HTTPException(status_code=400, detail="invalid tenant_id")
    try:
        return await run_in_threadpool(_ai_inbox_flag, tenant_id)
    except Exception:
        raise HTTPException(status_code=503, detail="db unavailable") from None


@router.post("/tenants/{tenant_id}/ai-inbox")
async def admin_ai_inbox_set(tenant_id: str, body: AiInboxFlag):
    """Stop (or allow again) AI Inbox for one tenant; takes effect at the container's
    next activation refresh (<=45 s). Owners cannot see or clear this switch."""
    from src.control_plane.admin import _psql  # late-bound: tests patch it on the facade

    if not _UUID_RE.match(tenant_id):
        raise HTTPException(status_code=400, detail="invalid tenant_id")
    reason = "NULL" if not body.reason else "'" + body.reason.replace("'", "''") + "'"
    sql = ("INSERT INTO public.tenant_admin_flags(tenant_id, ai_inbox_disabled, reason, updated_at) "
           f"VALUES ('{tenant_id}'::uuid, {'true' if body.disabled else 'false'}, {reason}, now()) "
           "ON CONFLICT (tenant_id) DO UPDATE SET ai_inbox_disabled=excluded.ai_inbox_disabled, "
           "reason=excluded.reason, updated_at=now()")
    try:
        await run_in_threadpool(_psql, sql)
        return await run_in_threadpool(_ai_inbox_flag, tenant_id)
    except Exception:
        raise HTTPException(status_code=503, detail="db unavailable") from None

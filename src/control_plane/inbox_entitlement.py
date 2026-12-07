"""Read AI Inbox entitlement for the self-hosted core.

There is no commercial snapshot in the open-source core: any existing, non
deleted tenant owns its Human Inbox. The credit gate independently checks usage,
so this module only answers "does this tenant exist and is it live?".
"""
from __future__ import annotations

import json
import uuid

from src.control_plane import db


class EntitlementUnavailable(Exception):
    """The tenant or the store state cannot be verified."""


def _uuid(value: str) -> str:
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise EntitlementUnavailable('invalid tenant') from None


def entitlement(*, tenant_id: str) -> dict:
    """Read the tenant state in one query; unknown/deleted tenants are refused."""
    tenant = _uuid(tenant_id)
    sql = ('SELECT json_build_object('
           "'entitled', (t.status <> 'deleted'), "
           "'plan_code', NULL)::text "
           f"FROM public.tenants t WHERE t.id = '{tenant}'::uuid")
    try:
        result = json.loads(db.psql_service(sql).strip())
    except EntitlementUnavailable:
        raise
    except Exception as exc:
        raise EntitlementUnavailable('entitlement unavailable') from exc
    if (not isinstance(result, dict) or not isinstance(result.get('entitled'), bool)
            or not isinstance(result.get('plan_code'), (str, type(None)))):
        raise EntitlementUnavailable('unexpected entitlement response')
    return result


def inbox_entitled(*, tenant_id: str) -> bool:
    """Fail closed on unknown/deleted tenants or store errors."""
    try:
        return entitlement(tenant_id=tenant_id)['entitled'] is True
    except EntitlementUnavailable:
        return False

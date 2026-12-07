"""Read Booking access from the tenant and service-managed add-on grants.

The open-source core has no billing tables. Access is a deployment decision
recorded in ``tenant_addons`` (``addon_code = 'booking_engine'``): an ``active``
or ``pilot_override`` row that has not expired grants the plugin, and a deleted
tenant never does.
"""

from __future__ import annotations

import json
import uuid

from src.control_plane import db


class BookingEntitlementUnavailable(Exception):
    """The entitlement could not be verified."""


class BookingPilotConflict(Exception):
    """An existing grant is managed separately from the pilot switch."""


def _uuid(value: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise BookingEntitlementUnavailable("invalid tenant") from None


def entitlement(*, tenant_id: str) -> dict:
    tenant = _uuid(tenant_id)
    sql = f"""SELECT json_build_object(
        'entitled', t.status <> 'deleted' AND (
          a.status IN ('active', 'pilot_override')
          AND (a.period_end IS NULL OR a.period_end > now())
        ) IS TRUE,
        'addon_status', a.status
      )::text
      FROM public.tenants t
      LEFT JOIN public.tenant_addons a ON a.tenant_id = t.id AND a.addon_code = 'booking_engine'
      WHERE t.id = '{tenant}'::uuid"""
    try:
        raw = db.psql_service(sql).strip()
        result = json.loads(raw) if raw else {"entitled": False, "addon_status": None}
    except (ValueError, RuntimeError) as exc:
        raise BookingEntitlementUnavailable("entitlement unavailable") from exc
    if not isinstance(result, dict) or not isinstance(result.get("entitled"), bool):
        raise BookingEntitlementUnavailable("unexpected entitlement response")
    return result


def booking_entitled(*, tenant_id: str) -> bool:
    """An unavailable entitlement store cannot grant Booking access."""
    try:
        return entitlement(tenant_id=tenant_id)["entitled"] is True
    except BookingEntitlementUnavailable:
        return False


def set_pilot_override(*, tenant_id: str, enabled: bool, note: str | None = None) -> dict | None:
    """Manage the admin pilot row without altering billing-issued or other grants."""
    tenant = _uuid(tenant_id)
    status = "pilot_override" if enabled else "revoked"
    note_hex = (note or "pilot override")[:200].encode().hex()
    sql = f"""WITH changed AS (
      INSERT INTO public.tenant_addons AS a (tenant_id, addon_code, status, granted_by, note)
      SELECT t.id, 'booking_engine', '{status}', 'admin_pilot', convert_from(decode('{note_hex}', 'hex'), 'UTF8')
      FROM public.tenants t WHERE t.id = '{tenant}'::uuid AND t.status <> 'deleted'
      ON CONFLICT (tenant_id, addon_code) DO UPDATE SET
        status = excluded.status, granted_by = excluded.granted_by, note = excluded.note,
        period_end = NULL, updated_at = CASE
          WHEN (a.status, a.granted_by, a.note, a.period_end) IS DISTINCT FROM
               (excluded.status, excluded.granted_by, excluded.note, excluded.period_end) THEN now()
          ELSE a.updated_at END
      WHERE (a.granted_by = 'admin_pilot' AND a.status <> 'active')
         OR (a.granted_by IS NULL AND a.status = 'pilot_override')
      RETURNING tenant_id, status
      ) SELECT json_build_object('tenant_id', tenant_id::text, 'status', status)::text FROM changed"""
    row = db.psql_service(sql).strip()
    if row:
        return json.loads(row)
    if db.psql_service(
        f"SELECT 1 FROM public.tenants WHERE id = '{tenant}'::uuid AND status <> 'deleted'"
    ).strip():
        raise BookingPilotConflict
    return None


def agent_features(plan_code: str | None, booking_access: bool | None = None) -> dict:
    """Neutral feature preview: every managed tool, with Booking gated by access."""
    from src.contracts.d24 import MANAGED_TOOL_KINDS

    enabled = booking_access
    if enabled is None:
        try:
            from src.plugins.registry import is_enabled

            enabled = bool(is_enabled("booking"))
        except Exception:  # noqa: BLE001 - plugin registry is optional
            enabled = False
    tools = tuple(
        kind for kind in MANAGED_TOOL_KINDS
        if kind != "booking" or enabled
    )
    return {
        "plan_code": (plan_code or "").strip().lower() or None,
        "tools": tools,
        "booking": bool(enabled),
    }

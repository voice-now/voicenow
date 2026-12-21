"""Booking-only delivery attempts correlated with signed Meta status events."""

import hashlib
import json
import os
import re

from src.control_plane import db
from src.inbox_wa import tenant_uuid


def configured(tenant: str) -> bool:
    """True when the optional Booking integration is active for this install/tenant.

    Standard OSS installs have no booking tables and leave booking settings
    empty, so status webhooks must not attempt (and warn on) receipt updates.
    An enabled Booking plugin, a published booking agent tool, or configured
    booking credentials/tables all mean the integration is active and real
    failures should still be surfaced.
    """
    try:
        from src.plugins.registry import get_plugin_registry

        if get_plugin_registry().is_enabled("booking"):
            return True
    except Exception:  # noqa: BLE001 - registry unavailable means not configured
        pass
    try:
        from src import booking_conversation

        if booking_conversation.agent_enabled(tenant):
            return True
    except Exception:  # noqa: BLE001 - unreadable agent store means not configured
        pass
    return bool(
        os.environ.get("BOOKING_INTERNAL_API_KEY", "").strip()
        or os.environ.get("BOOKING_API_URL", "").strip()
        or os.environ.get("BOOKING_TOOL_KEY", "").strip()
        or os.environ.get("PLUGIN_BOOKING_URL", "").strip()
        or os.environ.get("PLUGIN_BOOKING_SECRET", "").strip()
    )


def dispatch_intent(kind: str, reservation: str, variables: dict[str, str], supplied: str | None) -> str:
    # v1 used reminder:<reservation>. v2 also knows the local schedule so that a moved booking
    # can receive a new reminder without resending the previous one during a rolling upgrade.
    date, clock = variables.get("date", ""), variables.get("time", "").replace(".", ":")
    if (
        kind == "reminder"
        and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date)
        and re.fullmatch(r"\d{2}:\d{2}", clock)
    ):
        return f"reminder:{reservation}:{date}T{clock}"
    return supplied or f"booking:{kind}:{reservation}"


def _keys(tenant: str, intent: str) -> tuple[str, str]:
    """Validated tenant UUID + intent key, bound as ``%s`` parameters."""
    return tenant_uuid(tenant), intent


def claim(tenant: str, intent: str) -> bool:
    callback = hashlib.sha256(intent.encode()).hexdigest()
    result = db.psql_service("""WITH claimed AS (
        INSERT INTO public.booking_notification_attempts (tenant_id,intent_key,callback_key,status)
        VALUES (%s::uuid,%s,%s,'processing')
        ON CONFLICT DO NOTHING RETURNING 1 AS acquired
    ) SELECT acquired FROM claimed""", (*_keys(tenant, intent), callback))
    return result.strip() == "1"


def status(tenant: str, intent: str) -> dict:
    raw = db.psql_service("""SELECT json_build_object('status',status,'provider_message_id',provider_id)
        FROM public.booking_notification_attempts WHERE tenant_id=%s::uuid AND intent_key=%s""",
                          _keys(tenant, intent))
    record = json.loads(raw) if raw.strip() else {"status": "unknown", "provider_message_id": None}
    return {**record, "delivered": record["status"] in ("delivered", "read"), "channel": "meta_official"}


def finish(tenant: str, intent: str, state: str, provider_id: str | None) -> dict:
    db.psql_service("""UPDATE public.booking_notification_attempts SET
        status=CASE WHEN status='processing' THEN %s ELSE status END,
        provider_id=coalesce(provider_id,%s),updated_at=now()
        WHERE tenant_id=%s::uuid AND intent_key=%s""",
                    (state, provider_id, *_keys(tenant, intent)))
    return status(tenant, intent)


def receipt(tenant: str, provider_id: str, callback: str, state: str) -> None:
    if not provider_id or state not in ("sent", "delivered", "read", "failed"):
        return
    state = "accepted" if state == "sent" else state
    db.psql_service("""UPDATE public.booking_notification_attempts SET provider_id=coalesce(provider_id,%s),
        status=CASE WHEN status='read' OR (status='delivered' AND %s <> 'read')
                      OR (status='failed' AND %s='accepted') THEN status ELSE %s END,
        updated_at=now() WHERE tenant_id=%s::uuid
        AND (provider_id=%s OR (provider_id IS NULL AND callback_key=%s))""",
                    (provider_id, state, state, state, tenant_uuid(tenant), provider_id, callback))

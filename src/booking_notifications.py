"""Booking-only delivery attempts correlated with signed Meta status events."""

import hashlib
import re

from src.control_plane import db
from src.inbox_wa import literal, tenant_uuid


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


def _where(tenant: str, intent: str) -> str:
    return f"tenant_id='{tenant_uuid(tenant)}' AND intent_key={literal(intent)}"


def claim(tenant: str, intent: str) -> bool:
    callback = hashlib.sha256(intent.encode()).hexdigest()
    result = db.psql_service(f"""WITH claimed AS (
        INSERT INTO public.booking_notification_attempts (tenant_id,intent_key,callback_key,status)
        VALUES ('{tenant_uuid(tenant)}',{literal(intent)},{literal(callback)},'processing')
        ON CONFLICT DO NOTHING RETURNING 1 AS acquired
    ) SELECT acquired FROM claimed""")
    return result.strip() == "1"


def status(tenant: str, intent: str) -> dict:
    import json

    raw = db.psql_service(f"""SELECT json_build_object('status',status,'provider_message_id',provider_id)
        FROM public.booking_notification_attempts WHERE {_where(tenant, intent)}""")
    record = json.loads(raw) if raw.strip() else {"status": "unknown", "provider_message_id": None}
    return {**record, "delivered": record["status"] in ("delivered", "read"), "channel": "meta_official"}


def finish(tenant: str, intent: str, state: str, provider_id: str | None) -> dict:
    db.psql_service(f"""UPDATE public.booking_notification_attempts SET
        status=CASE WHEN status='processing' THEN {literal(state)} ELSE status END,
        provider_id=coalesce(provider_id,{literal(provider_id)}),updated_at=now()
        WHERE {_where(tenant, intent)}""")
    return status(tenant, intent)


def receipt(tenant: str, provider_id: str, callback: str, state: str) -> None:
    if not provider_id or state not in ("sent", "delivered", "read", "failed"):
        return
    state = "accepted" if state == "sent" else state
    db.psql_service(f"""UPDATE public.booking_notification_attempts SET provider_id=coalesce(provider_id,{literal(provider_id)}),
        status=CASE WHEN status='read' OR (status='delivered' AND {literal(state)} <> 'read')
                      OR (status='failed' AND {literal(state)}='accepted') THEN status ELSE {literal(state)} END,
        updated_at=now() WHERE tenant_id='{tenant_uuid(tenant)}'
        AND (provider_id={literal(provider_id)} OR (provider_id IS NULL AND callback_key={literal(callback)}))""")

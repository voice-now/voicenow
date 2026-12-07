"""Host side of durable workflow side effects. The container never receives a service key."""

from __future__ import annotations

import os
import json
from datetime import datetime, timezone

from fastapi import HTTPException

from src.automation import guards
# D-24: container tenant dihapus; efek host memakai HostTransport.
from src.automation.host_transport import HostTransport
from src.automation.delivery import fingerprint
from src.automation.version import fill, live_steps_supported, walk


_PGRST = None


def _request(method, table, **kwargs):
    import httpx

    from src.unified_server_agent_routes import _sb_headers

    # D-24: klien PostgREST dulu tinggal di modul jembatan container (dihapus).
    # Satu klien keep-alive di sini agar DNS/TLS tidak diulang tiap panggilan.
    global _PGRST
    if _PGRST is None:
        _PGRST = httpx.Client(timeout=10.0, limits=httpx.Limits(
            max_connections=20, max_keepalive_connections=5, keepalive_expiry=60.0))

    url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/{table}"
    try:
        response = _PGRST.request(method, url, headers=_sb_headers(), **kwargs)
        response.raise_for_status()
        return response.json() if response.content else None
    except Exception:
        raise HTTPException(503, detail="workflow_store_unavailable") from None


def _row(table, tenant, columns, **filters):
    rows = _request(
        "GET",
        table,
        params={
            "select": columns,
            "tenant_id": f"eq.{tenant}",
            **{k: f"eq.{v}" for k, v in filters.items()},
            "limit": "1",
        },
    )
    return rows[0] if rows else None


def _live(tenant, workflow):
    from src.postgrest import published_config_row as _published_config_row
    from src.postgrest import tenant_timezone_name as _tenant_timezone_name

    state = _published_config_row(tenant)
    if (
        not state
        or state.get("automation_enabled") is not True
        or state.get("agent_paused") is not False
        or state.get("status") in (None, "suspended", "expired", "deleted")
        or not guards.global_enabled()
    ):
        return None
    row = _row(
        "automations", tenant, "id,live,template_id", id=workflow, status="active"
    )
    if row:
        return row, guards.tenant_timezone(_tenant_timezone_name(state))
    return None


def current_request(tenant, template, variables, trigger=""):
    """Resolve host and container ticket IDs by immutable cross-store source identity."""
    from src.storage import ticket_wa

    call, source = variables.get("ticket_call_id"), variables.get("ticket_source")
    if not call or not source:
        return None, "request_identity_unverified"
    ticket = ticket_wa.get_ticket_by_source(tenant, call, source)
    if not ticket:
        return None, "request_identity_unverified"
    expected = {"request_confirmed": "confirmed", "request_done": "completed"}.get(
        trigger
    )
    if (expected and ticket["status"] != expected) or (
        template == "reminder" and ticket["status"] != "confirmed"
    ):
        return ticket, "request_changed"
    if template == "stale":
        from src.ticket_promises import owns_reminder

        if owns_reminder(tenant, call, source):
            return ticket, "promise_owns_reminder"
        if ticket["status"] not in ("open", "pending"):
            return ticket, "request_resolved"
    return ticket, ""


def _recipient_eligible(tenant, number, tz):
    if guards.in_quiet_hours(datetime.now(timezone.utc), tz):
        return False
    return not _row("automation_optouts", tenant, "recipient", recipient=number)


def ticket_variables(ticket):
    from src.ticket_wa import resolve_request_date

    try:
        slots = ticket.get("slots") or json.loads(ticket.get("slots_json") or "{}")
        if not isinstance(slots, dict):
            raise ValueError
    except (TypeError, ValueError):
        raise HTTPException(409, detail="request_data_unreadable") from None
    fields = {
        key: str(slots.get(field) or "")
        for key, field in (
            ("nama", "nama"),
            ("tanggal", "tanggal"),
            ("jam", "jam"),
            ("jumlah", "pax"),
            ("kebutuhan", "kebutuhan"),
        )
    }
    fields["_request_date"] = (
        resolve_request_date(slots.get("tanggal"), ticket.get("created_at")).get("date")
        or ""
    )
    fields["status"] = {
        "open": "Perlu keputusan",
        "pending": "Perlu keputusan",
        "confirmed": "Dikonfirmasi",
        "completed": "Selesai",
        "cancelled": "Dibatalkan",
    }.get(ticket["status"], ticket["status"])
    if ticket.get("id"):
        fields["tautan"] = (
            os.environ.get("PUBLIC_SITE_URL", "https://voicenow.id").rstrip("/")
            + "/reservations?ticket="
            + str(ticket["id"])
        )
    return fields


def check(tenant, key):
    row = _row(
        "automation_effects",
        tenant,
        "automation_id,revision,kind,recipient,status,ticket_call_id,ticket_source",
        key=key,
    )
    if (
        not row
        or row["kind"] != "message"
        or row["status"] not in ("claimed", "queued")
    ):
        return False
    live = _live(tenant, row["automation_id"])
    if not live:
        return False
    revision = fingerprint(live[0]["live"])
    if live[0]["template_id"] == "stale" or row.get("ticket_call_id"):
        ticket, reason = current_request(
            tenant, live[0]["template_id"], row, live[0]["live"]["trigger"]["type"]
        )
        if reason:
            return False
        revision += ":" + fingerprint(ticket_variables(ticket))
    if row["revision"] != revision:
        return False
    return _recipient_eligible(tenant, row["recipient"], live[1])


def finish(tenant, key, status):
    # A delayed enqueue acknowledgement cannot overwrite a later delivery outcome.
    allowed = {
        "queued": "eq.claimed",
        "sent": "in.(claimed,queued,unknown)",
        "skipped": "in.(claimed,queued,unknown)",
    }.get(status, "in.(claimed,queued)")
    _request(
        "PATCH",
        "automation_effects",
        params={
            "tenant_id": f"eq.{tenant}",
            "key": f"eq.{key}",
            "status": allowed,
        },
        json={"status": status},
    )


def execute(tenant, body):
    live = _live(tenant, str(body.automation_id))
    if not live or fingerprint(live[0]["live"]) != body.revision:
        return {"status": "skipped", "reason": "workflow_changed"}
    row, tz = live
    version = row["live"]
    if not live_steps_supported(version):
        return {"status": "skipped", "reason": "unsupported_live_step"}
    matches = [
        s
        for s in walk(version["steps"])
        if s.get("id") == body.step
        and (
            s.get("type") == body.kind
            or (body.kind == "message" and s.get("type") == "ask")
        )
    ]
    if len(matches) != 1 or body.trigger != version["trigger"]["type"]:
        return {"status": "skipped", "reason": "step_not_active"}
    step = matches[0]
    if body.kind == "message" and "{tautan}" in str(step.get("text") or ""):
        return {"status": "skipped", "reason": "staff_link_in_customer_message"}
    if body.kind == "notify" and body.variables.get("_question_timeout") is True:
        from src.ticket_promises import owns_reminder

        call, source = (
            body.variables.get("ticket_call_id"),
            body.variables.get("ticket_source"),
        )
        if not call or not source:
            return {"status": "skipped", "reason": "unlinked_question_timeout"}
        if owns_reminder(tenant, call, source):
            return {"status": "skipped", "reason": "promise_owns_reminder"}
    variables = dict(body.variables)
    effect_revision = body.revision
    if row.get("template_id") == "stale" or body.variables.get("ticket_call_id"):
        ticket, reason = current_request(
            tenant, row.get("template_id"), body.variables, body.trigger
        )
        if reason:
            return {"status": "skipped", "reason": reason}
        refreshed = ticket_variables(ticket)
        if row.get("template_id") == "reminder" and refreshed[
            "_request_date"
        ] != variables.get("_request_date"):
            return {"status": "skipped", "reason": "request_rescheduled"}
        variables.update(refreshed)
        effect_revision += ":" + fingerprint(refreshed)
    number = (
        guards.normalize_recipient(body.recipient) if body.kind == "message" else ""
    )
    if body.kind == "message" and not _recipient_eligible(tenant, number, tz):
        return {"status": "skipped", "reason": "recipient_unavailable"}
    key = fingerprint(
        [tenant, str(body.automation_id), body.trigger, body.reference, body.step]
    )
    day_start, _ = guards.day_bounds(datetime.now(timezone.utc), tz)
    claim = _request(
        "POST",
        "rpc/claim_automation_effect",
        json={
            "p_tenant": tenant,
            "p_key": key,
            "p_automation": str(body.automation_id),
            "p_live": version,
            "p_revision": effect_revision,
            "p_kind": body.kind,
            "p_recipient": number,
            "p_call": str(body.variables.get("ticket_call_id") or ""),
            "p_source": str(body.variables.get("ticket_source") or ""),
            "p_day_start": day_start.isoformat(),
            "p_tenant_cap": guards.daily_per_tenant(),
            "p_customer_cap": guards.daily_per_customer(),
        },
    )
    if body.kind == "message" and claim.get("status") in ("claimed", "queued"):
        return {
            "status": "reserved",
            "key": key,
            "acquired": claim["acquired"],
            "text": fill(step.get("text"), variables),
        }
    if claim.get('reason') == 'qr_not_writer':
        state = _row('meta_channels', tenant, 'writer') or {}
        reason = 'official_customer_workflow_not_enabled' if state.get('writer') == 'official' else 'channel_transition'
        return {'status': 'skipped', 'reason': reason}
    if not claim.get("acquired"):
        return {
            **claim,
            "key": key,
            "status": "unknown"
            if claim.get("status") == "claimed"
            else claim.get("status", "unknown"),
        }
    if body.kind == "notify":
        from src.control_plane import notify

        sent = notify.team_message(tenant, fill(step.get("text"), variables), key)
        status = "sent" if sent else "unknown"
    else:
        creds = _row("automation_webhook_credentials", tenant, "signing_key")
        if not creds:
            finish(tenant, key, "failed")
            return {"status": "failed", "reason": "webhook_not_configured"}
        # The receiver can deduplicate retries using this ID, which is covered by the body signature.
        payload = {k: v for k, v in variables.items() if not k.startswith("_")}
        outcome = HostTransport(tenant, secret=creds["signing_key"]).webhook(
            step["url"], {**payload, "event_id": key}
        )
        status = outcome["status"]
        if status == "failed" and str(outcome.get("reason", "")).startswith(
            ("webhook_error:", "http_5")
        ):
            status = "unknown"
    finish(tenant, key, status)
    return {"status": status}


def schedule_ticket_transition(tenant: str, ticket: dict, status: str | None) -> None:
    """Queue a canonical host transition. A retried PATCH recovers a lost acknowledgement."""
    from src import ticket_wa
    from src.storage import ticket_wa as ticket_store
    from src.postgrest import automation_rows as _automation_rows

    kind = {"confirmed": "request_confirmed", "completed": "request_done"}.get(status)
    call = ticket.get("call_id")
    if (
        not kind
        or not call
        or tenant != ticket.get("tenant_id")
        or not os.getenv("SUPABASE_URL")
        or os.getenv("VN_TENANT_RUNTIME") == "1"
    ):
        return
    rows = _automation_rows(tenant)
    if rows is None:
        raise HTTPException(503, detail="workflow_transition_not_recorded")
    active = [
        r for r in rows if (r.get("live") or {}).get("trigger", {}).get("type") == kind
    ]
    if not active:
        return
    source = ticket_store.ticket_source(tenant, call, int(ticket["id"]))
    slots = ticket.get("slots") or json.loads(ticket.get("slots_json") or "{}")
    recipient = ticket_wa.resolve_recipient(call, tenant) or ""
    when = ticket_wa.resolve_request_date(
        slots.get("tanggal"), ticket.get("created_at")
    )
    variables = {
        "nama": slots.get("nama") or "",
        "tanggal": slots.get("tanggal") or "",
        "jam": slots.get("jam") or "",
        "jumlah": str(slots.get("pax") or ""),
        "kebutuhan": slots.get("kebutuhan") or "",
        "nomor": guards.normalize_recipient(recipient)
        if recipient and not recipient.startswith("name:")
        else "",
        "_request_date": when.get("date") or "",
        "ticket_call_id": call,
        "ticket_source": source,
        "status": "Dikonfirmasi" if status == "confirmed" else "Selesai",
    }
    ref = fingerprint([tenant, call, source, kind])
    for row in active:
        # PostgREST's normal UPSERT cannot address the partial unique index on trigger_ref.
        from src.unified_server_agent_routes import _sb_headers
        from src.postgrest import _PGRST

        url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/automation_runs"
        r = _PGRST.post(
            url,
            headers=_sb_headers(),
            json={
                "tenant_id": tenant,
                "automation_id": row["id"],
                "trigger_type": kind,
                "trigger_ref": ref,
                "variables": variables,
                "status": "waiting",
                "resume_at": datetime.now(timezone.utc).isoformat(),
                "resume": {
                    "kind": "start",
                    "step_id": "start",
                    "revision": fingerprint(row["live"]),
                },
            },
        )
        if r.status_code == 409 and r.json().get("code") == "23505":
            continue
        if r.status_code >= 300:
            raise HTTPException(503, detail="workflow_transition_not_recorded")

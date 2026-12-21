"""Thread and message reads (dulu di :mod:`src.inbox_wa`)."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import src.inbox_wa as _pkg  # late-bound: callers patch these names on the package

from src.inbox_wa_schema import CHANNEL
from src.inbox_wa_store import _parse_ts, literal, tenant_uuid


# ---------------------------------------------------------------------------
# Baca: thread & pesan (semua tenant-scoped)
# ---------------------------------------------------------------------------


def last_inbound_at(tenant_id: str, conversation: str, *, channel: str = CHANNEL) -> datetime | None:
    tid = tenant_uuid(tenant_id)
    raw = _pkg._query(
        f"SELECT coalesce(to_jsonb(last_inbound_at)::text,'null') FROM public.inbox_threads "
        f"WHERE tenant_id='{tid}' AND channel={literal(channel)} "
        f"AND conversation_id={literal(conversation)}"
    ).strip()
    if not raw or raw == "null":
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return _parse_ts(parsed)


def thread(tenant_id: str, conversation: str, *, channel: str = CHANNEL) -> dict[str, Any] | None:
    """Satu thread (mode, state, owner, opt-out, handoff) atau ``None``."""
    tid = tenant_uuid(tenant_id)
    row = _pkg._json(
        f"""SELECT coalesce(to_jsonb(t)::text,'null') FROM (
        SELECT conversation_id,channel,display_name,mode,state,generation,ai_disabled,
               opted_out,handoff_reason,assignee_id,waiting_since,closed_at,
               last_handoff_at,lead_tag,lead_context,last_inbound_at,last_message_at,updated_at
        FROM public.inbox_threads WHERE tenant_id='{tid}' AND channel={literal(channel)}
        AND conversation_id={literal(conversation)}) t""",
        None,
    )
    return row if isinstance(row, dict) else None


def thread_any(tenant_id: str, conversation: str) -> dict[str, Any] | None:
    """Resolve one thread without knowing its channel (channel-agnostic reads)."""
    tid = tenant_uuid(tenant_id)
    row = _pkg._json(
        f"""SELECT coalesce(to_jsonb(t)::text,'null') FROM (
        SELECT conversation_id,channel,display_name,mode,state,generation,ai_disabled,
               opted_out,handoff_reason,assignee_id,waiting_since,closed_at,
               last_handoff_at,lead_tag,lead_context,last_inbound_at,last_message_at,updated_at
        FROM public.inbox_threads WHERE tenant_id='{tid}'
        AND conversation_id={literal(conversation)}
        ORDER BY last_message_at DESC NULLS LAST LIMIT 1) t""",
        None,
    )
    return row if isinstance(row, dict) else None


def staff_directory(tenant_id: str) -> dict[str, dict[str, Any]]:
    """Assignable staff for a tenant: ``user_id`` → ``{id,name,initials,role}``.

    The owner always has a profile row; an active staff member is joined through
    ``tenant_staff``. Email is the fallback display label, never the primary one.
    """
    tid = tenant_uuid(tenant_id)
    rows = _pkg._json(
        f"""SELECT coalesce(jsonb_agg(row_to_json(q)),'[]'::jsonb) FROM (
        SELECT t.owner_id::text AS user_id,
               coalesce(nullif(p.full_name,''), p.email, 'Owner') AS name,
               p.email AS email, 'owner' AS role
          FROM public.tenants t
          LEFT JOIN public.profiles p ON p.id = t.owner_id
         WHERE t.id = '{tid}'
        UNION ALL
        SELECT m.user_id::text,
               coalesce(nullif(p.full_name,''), m.email, 'Staff') AS name,
               m.email, 'staff' AS role
          FROM public.tenant_staff m
          LEFT JOIN public.profiles p ON p.id = m.user_id
         WHERE m.tenant_id = '{tid}' AND m.state = 'active' AND m.user_id IS NOT NULL
        ) q""",
        [],
    )
    directory: dict[str, dict[str, Any]] = {}
    for row in rows if isinstance(rows, list) else []:
        user_id = str(row.get("user_id") or "").strip()
        if not user_id:
            continue
        name = str(row.get("name") or row.get("email") or "Team").strip()
        directory[user_id] = {
            "id": user_id,
            "name": name,
            "initials": _initials(name),
            "role": str(row.get("role") or "staff"),
        }
    return directory


def _initials(name: str) -> str:
    words = [word for word in str(name or "").replace("@", " ").split() if word]
    if not words:
        return "?"
    return "".join(word[0] for word in words[:2]).upper()


def has_ai_reply(tenant_id: str, inbound_event_id: str, *, channel: str = CHANNEL) -> bool:
    """True bila balasan AI untuk pesan masuk ini sudah pernah dikirim.

    Mencegah retry webhook mengirim balasan (dan mencatat usage) dua kali.
    """
    tid = tenant_uuid(tenant_id)
    raw = _pkg._query(
        f"SELECT 1 FROM public.inbox_messages WHERE tenant_id='{tid}' "
        f"AND channel={literal(channel)} AND idempotency_key="
        f"{literal('ai:' + str(inbound_event_id or '').strip())} LIMIT 1"
    )
    return bool((raw or "").strip())


def first_inbound_text(
    tenant_id: str, conversation: str, *, channel: str = CHANNEL
) -> str | None:
    """Earliest customer message in a thread (the pre-filled intro, usually)."""
    tid = tenant_uuid(tenant_id)
    raw = _pkg._query(
        f"""SELECT coalesce(body,'') FROM public.inbox_messages
        WHERE tenant_id='{tid}' AND channel={literal(channel)}
          AND conversation_id={literal(conversation)}
          AND direction='inbound' AND sender='customer'
          AND coalesce(body,'') <> ''
        ORDER BY created_at ASC LIMIT 1"""
    )
    text = (raw or "").strip()
    return text or None


def list_threads(
    tenant_id: str,
    *,
    limit: int = 100,
    channel: str | None = CHANNEL,
    lead_tag: str | None = None,
) -> dict[str, Any]:
    """Newest threads for the Human Inbox, across every channel by default."""
    tid = tenant_uuid(tenant_id)
    size = max(1, min(int(limit), 200))
    channel_filter = f"AND t.channel={literal(channel)}" if channel else ""
    tag_filter = f"AND t.lead_tag={literal(lead_tag)}" if lead_tag else ""
    rows = _pkg._json(
        f"""SELECT coalesce(jsonb_agg(row_to_json(q) ORDER BY q.last_message_at DESC NULLS LAST),'[]'::jsonb)
        FROM (
          SELECT t.conversation_id, t.channel, t.display_name, t.mode, t.state, t.generation,
                 t.ai_disabled, t.opted_out, t.handoff_reason, t.assignee_id,
                 t.waiting_since, t.closed_at, t.last_handoff_at,
                 t.lead_tag, t.lead_context,
                 t.last_message_at, t.last_inbound_at,
                 (SELECT m.body FROM public.inbox_messages m
                   WHERE m.tenant_id=t.tenant_id AND m.channel=t.channel
                     AND m.conversation_id=t.conversation_id
                     AND coalesce(m.body,'') <> ''
                   ORDER BY m.created_at DESC LIMIT 1) AS last_message,
                 (SELECT m.sender FROM public.inbox_messages m
                   WHERE m.tenant_id=t.tenant_id AND m.channel=t.channel
                     AND m.conversation_id=t.conversation_id
                     AND coalesce(m.body,'') <> ''
                   ORDER BY m.created_at DESC LIMIT 1) AS last_sender
          FROM public.inbox_threads t
          WHERE t.tenant_id='{tid}' {channel_filter} {tag_filter}
          ORDER BY t.last_message_at DESC NULLS LAST LIMIT {size}) q""",
        [],
    )
    items = rows if isinstance(rows, list) else []
    return {"items": items, "complete": len(items) < size}


def list_messages(
    tenant_id: str,
    conversation: str,
    *,
    limit: int = 200,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Pesan satu thread (urut lama → baru) untuk panel percakapan."""
    tid = tenant_uuid(tenant_id)
    size = max(1, min(int(limit), 500))
    rows = _pkg._json(
        f"""SELECT coalesce(jsonb_agg(row_to_json(q) ORDER BY q.created_at),'[]'::jsonb) FROM (
          SELECT id,direction,sender,body,media,status,provider_message_id,
                 provider_error,actor_id,created_at
          FROM public.inbox_messages
          WHERE tenant_id='{tid}' AND channel={literal(channel)}
            AND conversation_id={literal(conversation)}
          ORDER BY created_at DESC LIMIT {size}) q""",
        [],
    )
    return {"conversation_id": conversation, "items": rows if isinstance(rows, list) else []}

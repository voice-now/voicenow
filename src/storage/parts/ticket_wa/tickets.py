"""Ticket WhatsApp store — local ticket addressing and source resolution.

Part of ``src/storage/ticket_wa.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

from src.storage.ticket_wa import _conn  # shared namespace, loaded before this part


def resolve_ticket_status(tenant_id: str, ticket_call_id: str, status: str,
                          *, ticket_id: int | None = None) -> int | None:
    """Naikkan status tiket LOKAL (host/container punya salinannya masing-masing).
    Return id tiket, None bila tidak ada."""
    with _conn() as c:
        c.execute("BEGIN IMMEDIATE")
        rows = c.execute(
            "SELECT id FROM tickets WHERE tenant_id = ? AND call_id = ? AND (? IS NULL OR id = ?) LIMIT 2",
            (tenant_id, ticket_call_id, ticket_id, ticket_id),
        ).fetchall()
        if len(rows) != 1:
            return None
        row = rows[0]
        c.execute(
            "UPDATE tickets SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, int(row["id"])),
        )
        c.commit()
        return int(row["id"])


def get_ticket_by_call(tenant_id: str, ticket_call_id: str) -> dict | None:
    """Tiket LOKAL milik (tenant, call_id) — addressing container by call_id
    (id tiket host ≠ id tiket container, kontrak contracts.md §1)."""
    with _conn() as c:
        rows = c.execute(
            "SELECT id, vertical, call_id, created_at, updated_at, slots_json, status, notes, tenant_id FROM tickets WHERE tenant_id = ? AND call_id = ? LIMIT 2",
            (tenant_id, ticket_call_id),
        ).fetchall()
    return dict(rows[0]) if len(rows) == 1 else None


def get_ticket_by_source(tenant_id: str, call_id: str, source: str | None = None) -> dict | None:
    """Resolve the same request on host/container, whose numeric ids differ.

    A legacy call-only request still requires exactly one ticket. A primary
    ticket excludes identified follow-ups; ambiguous legacy rows stay closed.
    """
    if source is None:
        return get_ticket_by_call(tenant_id, call_id)
    with _conn() as c:
        if source == 'primary':
            rows = c.execute('''SELECT t.* FROM tickets t WHERE t.tenant_id=? AND t.call_id=?
                AND NOT EXISTS (SELECT 1 FROM call_followup_events e WHERE e.tenant_id=t.tenant_id
                    AND e.call_id=t.call_id AND e.ticket_id=t.id) LIMIT 2''', (tenant_id, call_id)).fetchall()
        elif source.startswith('event:sha256:'):
            rows = c.execute('''SELECT t.* FROM tickets t JOIN call_followup_events e
                ON e.tenant_id=t.tenant_id AND e.call_id=t.call_id AND e.ticket_id=t.id
                WHERE t.tenant_id=? AND t.call_id=? AND e.event_id=? LIMIT 2''',
                (tenant_id, call_id, source[len('event:'):])).fetchall()
        else:
            return None
    return dict(rows[0]) if len(rows) == 1 else None


def ticket_source(tenant_id: str, call_id: str, ticket_id: int) -> str:
    with _conn() as c:
        rows = c.execute('''SELECT event_id FROM call_followup_events
            WHERE tenant_id=? AND call_id=? AND ticket_id=? LIMIT 2''',
            (tenant_id, call_id, ticket_id)).fetchall()
    source = 'event:' + rows[0]['event_id'] if len(rows) == 1 else 'primary'
    ticket = get_ticket_by_source(tenant_id, call_id, source)
    if len(rows) > 1 or not ticket or ticket['id'] != ticket_id:
        raise ValueError('ticket source missing or ambiguous')
    return source

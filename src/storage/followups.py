"""Manual call-followup ledger: record and list staff follow-ups per ticket.

Formerly part of src/storage.py (ticket_manual_call_followups table).
"""

from __future__ import annotations

import hashlib

from .connections import _conn, _ticket_write_txn


def record_manual_call_followup(tenant_id: str, ticket_id: int, idempotency_key: str,
                                outcome: str, note: str, actor_id: str | None) -> tuple[dict, bool]:
    """Record a staff-reported manual call; never place or imply a call."""
    if (not tenant_id or not isinstance(idempotency_key, str) or not idempotency_key.strip()
            or len(idempotency_key) > 120 or outcome not in ('connected', 'no_answer', 'failed', 'other')
            or not isinstance(note, str) or not note.strip() or len(note) > 2000):
        raise ValueError('invalid manual call followup')
    note = note.strip()
    key = hashlib.sha256(idempotency_key.encode()).hexdigest()
    with _ticket_write_txn() as c:
        if not c.execute('SELECT 1 FROM tickets WHERE id=? AND tenant_id=?', (ticket_id, tenant_id)).fetchone():
            raise LookupError('ticket not found')
        existing = c.execute('SELECT * FROM ticket_manual_call_followups WHERE tenant_id=? AND idempotency_hash=?',
                             (tenant_id, key)).fetchone()
        if existing:
            if existing['ticket_id'] != ticket_id or existing['outcome'] != outcome or existing['note'] != note:
                raise ValueError('idempotency conflict')
            return dict(existing), False
        cur = c.execute('INSERT INTO ticket_manual_call_followups '
                        '(tenant_id, ticket_id, idempotency_hash, outcome, note, actor_id) VALUES (?, ?, ?, ?, ?, ?)',
                        (tenant_id, ticket_id, key, outcome, note, actor_id))
        return dict(c.execute('SELECT * FROM ticket_manual_call_followups WHERE id=?', (cur.lastrowid,)).fetchone()), True


def list_manual_call_followups(tenant_id: str, ticket_id: int) -> list[dict]:
    with _conn() as c:
        if not c.execute('SELECT 1 FROM tickets WHERE id=? AND tenant_id=?', (ticket_id, tenant_id)).fetchone():
            raise LookupError('ticket not found')
        return [dict(row) for row in c.execute('SELECT * FROM ticket_manual_call_followups '
                                               'WHERE tenant_id=? AND ticket_id=? ORDER BY id', (tenant_id, ticket_id))]

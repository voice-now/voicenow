"""Conversation recording, ownership and erasure (dulu di :mod:`src.inbox_state`)."""

from __future__ import annotations

import sqlite3

from src.inbox_state.guards import _required
from src.inbox_state.locks import _conversation_lock, tenant_lock
from src.inbox_state.schema import WITHDRAW_PENDING


def record_incoming(c: sqlite3.Connection, tenant: str, conversation: str, message: str, content: str) -> bool:
    """Record exactly one immutable event per tenant and transport message ID."""
    _required(tenant, conversation, message, content)
    with tenant_lock(c, tenant):
        return _record_incoming_locked(c, tenant, conversation, message, content)


def _record_incoming_locked(c, tenant, conversation, message, content):
    c.execute('BEGIN IMMEDIATE')
    try:
        if c.execute('SELECT 1 FROM inbox_tenant_tombstones WHERE tenant_id=?', (tenant,)).fetchone():
            raise ValueError('tenant inbox deleted')
        row = c.execute('SELECT conversation_id, content FROM inbox_incoming WHERE tenant_id=? AND message_id=?', (tenant, message)).fetchone()
        if row:
            if tuple(row) != (conversation, content):
                raise ValueError('message identity conflict')
            c.commit()
            return False
        c.execute("INSERT OR IGNORE INTO inbox_conversations(tenant_id,conversation_id,mode) VALUES (?,?,'ai')", (tenant, conversation))
        c.execute('''INSERT INTO inbox_incoming
            (tenant_id,message_id,conversation_id,content,received_generation,received_mode)
            SELECT tenant_id,?,conversation_id,?,generation,mode
            FROM inbox_conversations WHERE tenant_id=? AND conversation_id=?''',
                  (message, content, tenant, conversation))
        c.commit()
        return True
    except Exception:
        c.rollback()
        raise


def delete_tenant_inbox(c: sqlite3.Connection, tenant: str) -> None:
    """Atomically retire and erase inbox for a previously authorized deletion.

    Call only under a durable privacy journal and verified deletion authority.
    Admission cannot silently reactivate this tenant after a stale worker wakes.
    """
    _required(tenant)
    with tenant_lock(c, tenant):
        c.execute('PRAGMA secure_delete=ON')
        c.execute('BEGIN IMMEDIATE')
        try:
            # D-24: skema inbox SQLite lama tidak dibuat lagi (inbox stateless di
            # Supabase), jadi hapus hanya tabel yang benar-benar ada. Store lama
            # tetap terhapus penuh; store baru tidak gagal dengan OperationalError.
            existing = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'inbox_tenant_tombstones' in existing:
                c.execute('INSERT OR IGNORE INTO inbox_tenant_tombstones(tenant_id) VALUES (?)', (tenant,))
            for table in ('inbox_identity_evidence', 'inbox_answer_evidence', 'inbox_reconciliations', 'inbox_handoff_events', 'inbox_handoff_issues',
                          'inbox_ticket_links', 'inbox_auto_texts', 'inbox_seen', 'inbox_conversation_meta',
                          'inbox_outbox', 'inbox_incoming', 'inbox_conversations'):
                if table not in existing:
                    continue
                c.execute(f'DELETE FROM {table} WHERE tenant_id=?', (tenant,))
            c.commit()
        except Exception:
            c.rollback()
            raise


def get_conversation(c: sqlite3.Connection, tenant: str, conversation: str) -> dict | None:
    row = c.execute('SELECT tenant_id,conversation_id,mode,generation FROM inbox_conversations WHERE tenant_id=? AND conversation_id=?', (tenant, conversation)).fetchone()
    return dict(row) if row else None


def set_mode(c: sqlite3.Connection, tenant: str, conversation: str, mode: str,
             expected_generation: int | None = None) -> dict:
    """Atomically change ownership and cancel replies queued in older epochs."""
    _required(tenant, conversation)
    if mode not in ('ai', 'human'):
        raise ValueError('invalid mode')
    with _conversation_lock(c, tenant, conversation):
        result = _set_mode_locked(c, tenant, conversation, mode, expected_generation)
    if mode == 'human':
        # A human owns the thread now: the AI conversation is over, so its
        # pending timers must never fire into the takeover. The tenant is part
        # of the timer key, so a same-id conversation in another business is
        # not touched (run 2c4).
        from src.flow.graph.timers import cancel_conversation

        cancel_conversation(conversation, tenant_id=tenant)
    return result


def _set_mode_locked(c: sqlite3.Connection, tenant: str, conversation: str, mode: str,
                     expected_generation: int | None = None) -> dict:
    c.execute('BEGIN IMMEDIATE')
    try:
        row = c.execute('SELECT mode,generation FROM inbox_conversations WHERE tenant_id=? AND conversation_id=?', (tenant, conversation)).fetchone()
        if row is None:
            raise ValueError('conversation not found')
        if expected_generation is not None and row[1] != expected_generation:
            raise ValueError('stale ownership generation')
        if row[0] != mode:
            c.execute("UPDATE inbox_conversations SET mode=?, generation=generation+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE tenant_id=? AND conversation_id=?", (mode, tenant, conversation))
            c.execute(WITHDRAW_PENDING, (tenant, conversation))
        result = get_conversation(c, tenant, conversation)
        c.commit()
        return result
    except Exception:
        c.rollback()
        raise

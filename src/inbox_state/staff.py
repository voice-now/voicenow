"""Staff takeover and the staff reply queue (dulu di :mod:`src.inbox_state`)."""

from __future__ import annotations

import sqlite3

from src.inbox_state.guards import _require_live_inbox, _required
from src.inbox_state.locks import _conversation_lock
from src.inbox_state.schema import WITHDRAW_PENDING


def prior_staff_reply(c, tenant, conversation, content, actor, message_id):
    _require_live_inbox(c, tenant)
    row = c.execute('SELECT conversation_id, content, actor_id, kind, status FROM inbox_outbox '
                    'WHERE tenant_id=? AND message_id=?', (tenant, message_id)).fetchone()
    if row is None:
        return None
    if tuple(row[:4]) != (conversation, content, actor, 'staff'):
        raise ValueError('idempotency_key_conflict')
    return {'message_id': message_id, 'status': row[4]}


def queue_staff(c: sqlite3.Connection, tenant: str, conversation: str, content: str, *,
                actor: str, message_id: str, anchor: str | None = None) -> dict:
    """Queue a staff-written reply; a staff reply takes the conversation over.

    The anchor defaults to the newest WhatsApp id already seen in this
    conversation. Callers that keep anchor evidence pass an explicit inbound id:
    our own outgoing notice must not become the anchor (it has no evidence and
    would make every staff send fail identity verification).
    """
    _required(tenant, conversation, content, actor, message_id)
    if len(content) > 4000:
        raise ValueError('message too long')
    with _conversation_lock(c, tenant, conversation):
        c.execute('BEGIN IMMEDIATE')
        try:
            existing = prior_staff_reply(c, tenant, conversation, content, actor, message_id)
            if existing:
                c.commit()
                return existing
            state = c.execute('SELECT mode FROM inbox_conversations WHERE tenant_id=? AND conversation_id=?',
                              (tenant, conversation)).fetchone()
            anchor = anchor or (c.execute("""SELECT wa_id FROM inbox_seen WHERE tenant_id=? AND conversation_id=?
                ORDER BY rowid DESC LIMIT 1""", (tenant, conversation)).fetchone() or (None,))[0]
            if state is None or not anchor:
                raise ValueError('conversation not verified')
            if state[0] in ('ai', 'needs_human'):
                # A staff reply means the team owns the chat now (also cancels a pending
                # handoff notice from the AI).
                c.execute("""UPDATE inbox_conversations SET mode='human', generation=generation+1,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE tenant_id=? AND conversation_id=?""",
                          (tenant, conversation))
                c.execute(WITHDRAW_PENDING, (tenant, conversation))
            c.execute("""INSERT INTO inbox_outbox(tenant_id,conversation_id,message_id,generation,content,kind,status,anchor,actor_id)
                SELECT tenant_id,conversation_id,?,generation,?,'staff','pending',?,? FROM inbox_conversations
                WHERE tenant_id=? AND conversation_id=?""",
                      (message_id, content, anchor, actor, tenant, conversation))
            c.commit()
        except Exception:
            c.rollback()
            raise
    return {'message_id': message_id, 'status': 'pending'}

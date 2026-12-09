"""Handoff to a staff ticket (dulu di :mod:`src.inbox_state`)."""

from __future__ import annotations

import hashlib
import json
import sqlite3

from src.inbox_state.guards import _required
from src.inbox_state.locks import _conversation_lock
from src.inbox_state.schema import WITHDRAW_PENDING


def handoff(c: sqlite3.Connection, tenant: str, conversation: str, message: str,
            issue: str, vertical: str, reason: str, summary: str,
            *, expected_generation: int | None = None, notice: str | None = None,
            ticket_id: int | None = None, captured_slots: dict | None = None, workflow_event=None) -> int:
    """Attach a proven message to a staff ticket, once, in the same transaction.

    The caller must establish issue identity: this function deliberately does
    not infer whether different messages are the same customer request.
    ticket_id links an existing ticket of this tenant (e.g. the one the chat
    agent's escalate tool just recorded) instead of opening a second one.
    """
    _required(tenant, conversation, message, issue, vertical, reason, summary)
    with _conversation_lock(c, tenant, conversation):
        c.execute('BEGIN IMMEDIATE')
        try:
            incoming = c.execute('SELECT received_mode,received_generation FROM inbox_incoming WHERE tenant_id=? AND conversation_id=? AND message_id=?', (tenant, conversation, message)).fetchone()
            if not incoming:
                raise ValueError('message not found')
            existing = c.execute('''SELECT conversation_id,issue_id FROM inbox_handoff_events
                WHERE tenant_id=? AND message_id=?''', (tenant, message)).fetchone()
            if existing and tuple(existing) != (conversation, issue):
                raise ValueError('message already linked to another issue')
            if not existing and expected_generation is not None:
                state = c.execute('SELECT mode,generation FROM inbox_conversations WHERE tenant_id=? AND conversation_id=?', (tenant, conversation)).fetchone()
                current = state and tuple(state) == ('ai', expected_generation)
                # Another in-flight decision from the same epoch may follow the
                # first handoff, but never staff takeover or return to AI.
                already_handed_off = (state and tuple(state) == ('needs_human', expected_generation + 1)
                    and c.execute('''SELECT 1 FROM inbox_handoff_events h JOIN inbox_incoming i
                        ON i.tenant_id=h.tenant_id AND i.message_id=h.message_id
                        WHERE h.tenant_id=? AND h.conversation_id=? AND i.received_mode='ai'
                        AND i.received_generation=? LIMIT 1''', (tenant, conversation, expected_generation)).fetchone())
                if (tuple(incoming) != ('ai', expected_generation)
                        or not (current or already_handed_off)):
                    raise ValueError('stale ownership generation')
            prior = c.execute('''SELECT t.id,t.status FROM inbox_handoff_issues h JOIN tickets t
                ON t.id=h.ticket_id AND t.tenant_id=h.tenant_id
                WHERE h.tenant_id=? AND h.conversation_id=? AND h.issue_id=?''', (tenant, conversation, issue)).fetchone()
            if prior:
                ticket = prior[0]
                if existing:
                    c.commit()
                    return int(ticket)
                if not existing and prior[1] not in ('open', 'escalated'):
                    raise ValueError('finalized issue requires explicit new issue')
            else:
                if existing:
                    raise ValueError('linked ticket missing')
                if ticket_id is not None:
                    if not c.execute('SELECT 1 FROM tickets WHERE id=? AND tenant_id=?', (ticket_id, tenant)).fetchone():
                        raise ValueError('linked ticket missing')
                    ticket = int(ticket_id)
                else:
                    linked_message = message.startswith(conversation + '_') and len(message) > len(conversation) + 1
                    have_call = any(r[1] == 'call_id' for r in c.execute('PRAGMA table_info(tickets)'))
                    if linked_message and have_call:
                        # Stable relay address for this request, never a
                        # display name or host/container numeric ticket id.
                        source = 'chat-' + hashlib.sha256(json.dumps([tenant, conversation, issue]).encode()).hexdigest()
                        cur = c.execute('''INSERT INTO tickets
                            (tenant_id,vertical,call_id,slots_json,status,escalation_reason,ai_summary)
                            VALUES (?,?,?,?,'open',?,?)''',
                            (tenant, vertical, source, json.dumps({**(captured_slots or {}), 'kebutuhan': summary}, ensure_ascii=False), reason, summary))
                    else:
                        cur = c.execute('''INSERT INTO tickets
                            (tenant_id,vertical,slots_json,status,escalation_reason,ai_summary)
                            VALUES (?,?,?,'open',?,?)''',
                            (tenant, vertical, json.dumps({**(captured_slots or {}), 'request': summary}, ensure_ascii=False), reason, summary))
                    ticket = cur.lastrowid
                    if linked_message and have_call:
                        c.execute('INSERT OR IGNORE INTO inbox_ticket_links(tenant_id,ticket_id,conversation_id,anchor) VALUES (?,?,?,?)',
                                  (tenant, ticket, conversation, message[len(conversation) + 1:]))
                        from src.telemetry import queue_ticket_in_transaction
                        queue_ticket_in_transaction(c, tenant, {'call_id': source, 'vertical': vertical,
                            'status': 'open', 'slots': {'kebutuhan': summary},
                            'escalation_reason': reason, 'ai_summary': summary})
                c.execute('INSERT INTO inbox_handoff_issues(tenant_id,conversation_id,issue_id,ticket_id) VALUES (?,?,?,?)', (tenant, conversation, issue, ticket))
            c.execute('INSERT OR IGNORE INTO inbox_handoff_events(tenant_id,message_id,conversation_id,issue_id) VALUES (?,?,?,?)', (tenant, message, conversation, issue))
            c.execute("""UPDATE inbox_conversations SET mode='needs_human',generation=generation+1,
                updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE tenant_id=? AND conversation_id=? AND mode='ai'""", (tenant, conversation))
            if not (expected_generation is not None and already_handed_off):
                replace_pending_ai = (expected_generation is not None and notice and c.execute('''
                    SELECT 1 FROM inbox_outbox WHERE tenant_id=? AND conversation_id=?
                    AND message_id=? AND kind='ai' AND status='pending' AND generation=?''',
                    (tenant, conversation, message, expected_generation)).fetchone())
                c.execute(WITHDRAW_PENDING, (tenant, conversation))
            if notice and not (expected_generation is not None and already_handed_off):
                if replace_pending_ai:
                    c.execute('''UPDATE inbox_outbox SET kind='handoff',status='pending',content=?,
                        generation=(SELECT generation FROM inbox_conversations
                            WHERE tenant_id=? AND conversation_id=?)
                        WHERE tenant_id=? AND conversation_id=? AND message_id=? AND status='cancelled' ''',
                        (notice, tenant, conversation, tenant, conversation, message))
                else:
                    c.execute('''INSERT OR IGNORE INTO inbox_outbox
                        (tenant_id,conversation_id,message_id,generation,content,kind,status)
                        SELECT tenant_id,conversation_id,?,generation,?,'handoff','pending'
                        FROM inbox_conversations WHERE tenant_id=? AND conversation_id=? AND mode='needs_human' ''',
                        (message, notice, tenant, conversation))
            if workflow_event:
                from src.automation.chat_events import reserve
                reserve(c, tenant, conversation, message, workflow_event)
            c.commit()
            return int(ticket)
        except Exception:
            c.rollback()
            raise

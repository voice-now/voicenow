"""Time-based retention for chat data in a tenant container (owner decision 3 Nov 2026).

Chat/inbox data is kept 90 days. Every row older than the cutoff is deleted in one
transaction per tenant, except what a person still has to act on: replies that may
still be in flight (pending/unknown), and conversations waiting for staff
(needs_human). Tickets are NOT touched here (reservations follow "account active +
30 days"). A conversation whose every row is gone is removed with its meta, so a
later chat from that contact starts fresh — first-open rules apply again.
"""
from __future__ import annotations

import sqlite3
import time

CHAT_DAYS = 90


def _cutoff(days: int, now: float | None = None) -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime((now or time.time()) - days * 86400))


def purge(c: sqlite3.Connection, tenant: str, *, days: int = CHAT_DAYS, now: float | None = None) -> dict:
    """Delete inbox/chat rows older than `days`; returns per-table counts."""
    if not tenant or days < 1:
        raise ValueError('tenant and positive days required')
    cut = _cutoff(days, now)
    keep = '''SELECT conversation_id FROM inbox_conversations WHERE tenant_id=? AND mode='needs_human'
              UNION SELECT conversation_id FROM inbox_outbox WHERE tenant_id=? AND status IN ('pending','unknown')'''
    # STOP opt-outs and "AI tidak membalas" are conversation decisions, not chat content:
    # the switch outlives the purged messages (review B3).
    flagged = '''SELECT conversation_id FROM inbox_conversation_meta WHERE tenant_id=? AND (opt_out=1 OR ai_disabled=1)'''
    counts: dict[str, int] = {}
    c.execute('BEGIN IMMEDIATE')
    try:
        def run(table: str, sql: str, args: tuple) -> None:
            counts[table] = counts.get(table, 0) + c.execute(sql, args).rowcount

        run('inbox_answer_evidence', f'''DELETE FROM inbox_answer_evidence WHERE tenant_id=? AND message_id IN (
              SELECT message_id FROM inbox_outbox WHERE tenant_id=? AND created_at<? AND status IN ('sent','cancelled')
              AND conversation_id NOT IN ({keep}))''', (tenant, tenant, cut, tenant, tenant))
        run('inbox_reconciliations', 'DELETE FROM inbox_reconciliations WHERE tenant_id=? AND created_at<?', (tenant, cut))
        run('inbox_outbox', f'''DELETE FROM inbox_outbox WHERE tenant_id=? AND created_at<? AND status IN ('sent','cancelled')
              AND conversation_id NOT IN ({keep})''', (tenant, cut, tenant, tenant))
        run('inbox_handoff_events', f'''DELETE FROM inbox_handoff_events WHERE tenant_id=? AND created_at<?
              AND conversation_id NOT IN ({keep})''', (tenant, cut, tenant, tenant))
        run('inbox_incoming', f'''DELETE FROM inbox_incoming WHERE tenant_id=? AND created_at<?
              AND conversation_id NOT IN ({keep})''', (tenant, cut, tenant, tenant))
        run('inbox_seen', f'''DELETE FROM inbox_seen WHERE tenant_id=? AND seen_at<?
              AND conversation_id NOT IN ({keep})''', (tenant, cut, tenant, tenant))
        run('inbox_identity_evidence', f'''DELETE FROM inbox_identity_evidence WHERE tenant_id=? AND verified_at<?
              AND conversation_id NOT IN ({keep})''', (tenant, cut, tenant, tenant))
        run('inbox_auto_texts', '''DELETE FROM inbox_auto_texts WHERE tenant_id=? AND NOT EXISTS (
              SELECT 1 FROM inbox_seen s WHERE s.tenant_id=inbox_auto_texts.tenant_id)''', (tenant,))
        empty = f'''tenant_id=? AND conversation_id NOT IN (
              SELECT conversation_id FROM inbox_incoming WHERE tenant_id=?
              UNION SELECT conversation_id FROM inbox_outbox WHERE tenant_id=?
              UNION SELECT conversation_id FROM inbox_seen WHERE tenant_id=?
              UNION {flagged}) AND updated_at<?'''
        args = (tenant, tenant, tenant, tenant, tenant, cut)
        run('inbox_handoff_issues', f'''DELETE FROM inbox_handoff_issues WHERE tenant_id=? AND conversation_id IN (
              SELECT conversation_id FROM inbox_conversations WHERE {empty})''', (tenant,) + args)
        run('inbox_ticket_links', f'''DELETE FROM inbox_ticket_links WHERE tenant_id=? AND conversation_id IN (
              SELECT conversation_id FROM inbox_conversations WHERE {empty})''', (tenant,) + args)
        run('inbox_conversation_meta', f'''DELETE FROM inbox_conversation_meta WHERE tenant_id=? AND conversation_id IN (
              SELECT conversation_id FROM inbox_conversations WHERE {empty})''', (tenant,) + args)
        run('inbox_conversations', f'DELETE FROM inbox_conversations WHERE {empty}', args)
        try:  # legacy chat-list preview log
            run('chat_events', 'DELETE FROM chat_events WHERE ts<?', (cut,))
        except sqlite3.OperationalError:
            pass
        c.commit()
    except Exception:
        c.rollback()
        raise
    return {k: v for k, v in counts.items() if v}

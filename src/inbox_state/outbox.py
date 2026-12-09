"""Queued replies, dispatch fences and reconciliation (dulu di :mod:`src.inbox_state`)."""

from __future__ import annotations

import sqlite3

from src.inbox_state.guards import _required
from src.inbox_state.locks import _conversation_lock, tenant_lock


def dispatch_fixture(c: sqlite3.Connection, tenant: str, conversation: str, message: str, send) -> str:
    """Exercise ownership fence with fixture sender ONLY; no real transport.

    Unknown is recorded before invoking the callback; a crash or uncertain
    result is never retried. Not a WA adapter or proof of recipient identity.
    """
    _required(tenant, conversation, message)
    with _conversation_lock(c, tenant, conversation):
        c.execute('BEGIN IMMEDIATE')
        try:
            cur = c.execute("""UPDATE inbox_outbox SET status='unknown'
                WHERE tenant_id=? AND conversation_id=? AND message_id=? AND status='pending'
                AND EXISTS (SELECT 1 FROM inbox_conversations s
                    WHERE s.tenant_id=inbox_outbox.tenant_id
                    AND s.conversation_id=inbox_outbox.conversation_id
                    AND s.generation=inbox_outbox.generation
                    AND ((inbox_outbox.kind='ai' AND s.mode='ai')
                         OR (inbox_outbox.kind='handoff' AND s.mode='needs_human')))""",
                (tenant, conversation, message))
            if cur.rowcount != 1:
                c.commit()
                return 'not-dispatched'
            c.commit()
        except Exception:
            c.rollback()
            raise
        try:
            result = send()
        except Exception:
            return 'unknown'
        if result is True:
            c.execute("""UPDATE inbox_outbox SET status='sent',
                sent_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE tenant_id=? AND conversation_id=? AND message_id=? AND status='unknown'""", (tenant, conversation, message))
            c.commit()
            return 'sent'
        return 'unknown'


def reconcile_unknown(c: sqlite3.Connection, tenant: str, conversation: str,
                      message: str, outcome: str, *, actor: str) -> bool:
    """Record a staff resolution once; sent means dispatch, not handset receipt.

    This storage primitive does not authenticate the actor or prove that a
    multi-host sender has stopped. Those are prerequisites for a runtime route.
    """
    _required(tenant, conversation, message, actor)
    if outcome not in ('sent', 'cancelled'):
        raise ValueError('invalid reconciliation outcome')
    with _conversation_lock(c, tenant, conversation):
        c.execute('BEGIN IMMEDIATE')
        try:
            cur = c.execute("""UPDATE inbox_outbox SET status=?,
                sent_at=CASE WHEN ?='sent' THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') ELSE sent_at END
                WHERE tenant_id=? AND conversation_id=? AND message_id=? AND status='unknown'""",
                (outcome, outcome, tenant, conversation, message))
            if cur.rowcount:
                c.execute("""INSERT INTO inbox_reconciliations
                    (tenant_id,conversation_id,message_id,actor_id,outcome) VALUES (?,?,?,?,?)""",
                    (tenant, conversation, message, actor, outcome))
            c.commit()
            return cur.rowcount == 1
        except Exception:
            c.rollback()
            raise


def queue_ai(c: sqlite3.Connection, tenant: str, conversation: str, message: str, generation: int, content: str) -> bool:
    """Queue only an answer to a recorded message in the same ownership epoch.

    This is not permission to dispatch. A future dispatcher must synchronize
    with takeover immediately before the irreversible send; checking generation
    alone is not a sufficient dispatch fence.
    """
    _required(tenant, conversation, message, content)
    with tenant_lock(c, tenant):
        return _queue_ai_locked(c, tenant, conversation, message, generation, content)


def _queue_ai_locked(c, tenant, conversation, message, generation, content):
    c.execute('BEGIN IMMEDIATE')
    try:
        cur = c.execute("""INSERT OR IGNORE INTO inbox_outbox
            (tenant_id,conversation_id,message_id,generation,content,status)
            SELECT i.tenant_id,i.conversation_id,i.message_id,?,?,'pending'
            FROM inbox_incoming i JOIN inbox_conversations s
            ON s.tenant_id=i.tenant_id AND s.conversation_id=i.conversation_id
            WHERE i.tenant_id=? AND i.conversation_id=? AND i.message_id=?
            AND s.mode='ai' AND s.generation=?
            AND i.received_mode='ai' AND i.received_generation=s.generation""", (generation, content, tenant, conversation, message, generation))
        c.commit()
        return cur.rowcount == 1
    except Exception:
        c.rollback()
        raise


def queue_evidenced_ai(c: sqlite3.Connection, tenant: str, conversation: str,
                       message: str, generation: int, content: str, evidence: dict, *, workflow_event=None) -> bool:
    """Atomically persist an answer and its published snapshot identity.

    Does not authorize sending or prove that this snapshot is still current.
    A future sender must revalidate it and fence updates at dispatch.
    """
    _required(tenant, conversation, message, content)
    with tenant_lock(c, tenant):
        c.execute('BEGIN IMMEDIATE')
        try:
            cur = c.execute("""INSERT OR IGNORE INTO inbox_outbox
                (tenant_id,conversation_id,message_id,generation,content,status)
                SELECT i.tenant_id,i.conversation_id,i.message_id,?,?,'pending'
                FROM inbox_incoming i JOIN inbox_conversations s
                ON s.tenant_id=i.tenant_id AND s.conversation_id=i.conversation_id
                WHERE i.tenant_id=? AND i.conversation_id=? AND i.message_id=?
                AND s.mode='ai' AND s.generation=?
                AND i.received_mode='ai' AND i.received_generation=s.generation""",
                (generation, content, tenant, conversation, message, generation))
            if cur.rowcount:
                retrieval = evidence.get('retrieval_hash')
                c.execute('''INSERT INTO inbox_answer_evidence
                    (tenant_id,conversation_id,message_id,snapshot_hash,published_at,voice_version,source,retrieval_hash)
                    VALUES (?,?,?,?,?,?,?,?)''', (tenant, conversation, message,
                    evidence['snapshot_hash'], evidence['published_at'], evidence['voice_version'], evidence['source'],
                    retrieval if isinstance(retrieval, str) else None))
                if workflow_event:
                    from src.automation.chat_events import reserve
                    reserve(c, tenant, conversation, message, workflow_event)
            c.commit()
            return cur.rowcount == 1
        except Exception:
            c.rollback()
            raise


def dispatchable(c: sqlite3.Connection, tenant: str, limit: int = 5, *, official: bool = False) -> list:
    """Oldest pending replies that the ownership fence still allows to leave."""
    proof = ("""AND EXISTS (SELECT 1 FROM meta_runtime_inputs m WHERE m.tenant_id=o.tenant_id
                 AND m.conversation_id=o.conversation_id
                 AND m.provider_id=COALESCE(o.anchor,substr(o.message_id,length(o.conversation_id)+2)))""" if official else "")
    return [dict(r) for r in c.execute("""SELECT o.conversation_id,o.message_id,o.content,o.kind,o.anchor,o.attempts,o.generation,
        o.created_at,o.actor_id FROM inbox_outbox o JOIN inbox_conversations s
          ON s.tenant_id=o.tenant_id AND s.conversation_id=o.conversation_id
        WHERE o.tenant_id=? AND o.status='pending' AND (o.kind='staff' OR (o.generation=s.generation AND
              ((o.kind='ai' AND s.mode='ai') OR (o.kind='handoff' AND s.mode='needs_human'))))
        """ + proof + " ORDER BY o.created_at, o.rowid LIMIT ?", (tenant, limit))]


def cancel_outbox(c: sqlite3.Connection, tenant: str, conversation: str, message: str, reason: str) -> bool:
    """Withdraw a pending reply that must never be sent (stale, superseded)."""
    with c:
        cur = c.execute("""UPDATE inbox_outbox SET status='cancelled', last_error=?
            WHERE tenant_id=? AND conversation_id=? AND message_id=? AND status='pending'""",
                        (reason[:80], tenant, conversation, message))
    return cur.rowcount == 1


def dispatch_verified(c: sqlite3.Connection, tenant: str, conversation: str, message: str, send,
                      *, max_attempts: int = 5) -> str:
    """Claim → send → record.

    send() returns True (confirmed outgoing envelope) → 'sent'; False (rejected
    BEFORE typing: nothing left the browser) → back to pending with attempts+1, or
    cancelled with last_error once max_attempts is reached → 'retry'; None or an
    exception (uncertain after typing) → stays 'unknown' for staff reconciliation
    and is never retried.
    """
    _required(tenant, conversation, message)
    with _conversation_lock(c, tenant, conversation):
        c.execute('BEGIN IMMEDIATE')
        try:
            cur = c.execute("""UPDATE inbox_outbox SET status='unknown', attempts=attempts+1
                WHERE tenant_id=? AND conversation_id=? AND message_id=? AND status='pending'
                AND (kind='staff' OR EXISTS (SELECT 1 FROM inbox_conversations s
                    WHERE s.tenant_id=inbox_outbox.tenant_id AND s.conversation_id=inbox_outbox.conversation_id
                    AND s.generation=inbox_outbox.generation
                    AND ((inbox_outbox.kind='ai' AND s.mode='ai')
                         OR (inbox_outbox.kind='handoff' AND s.mode='needs_human'))))""",
                            (tenant, conversation, message))
            c.commit()
        except Exception:
            c.rollback()
            raise
        if cur.rowcount != 1:
            return 'not-dispatched'
        try:
            result = send()
        except Exception:
            return 'unknown'
        if result is True:
            with c:
                c.execute("""UPDATE inbox_outbox SET status='sent', last_error=NULL,
                    sent_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                    WHERE tenant_id=? AND conversation_id=? AND message_id=? AND status='unknown'""",
                          (tenant, conversation, message))
            from src.automation.worker import wake_for_chat
            wake_for_chat(tenant)
            return 'sent'
        if result is False:
            reason = str(getattr(send, 'reason', '') or 'pre_send')[:80]
            with c:
                if reason == 'actor_unavailable':
                    c.execute("UPDATE inbox_outbox SET status='pending',attempts=max(attempts-1,0),last_error=? "
                              "WHERE tenant_id=? AND conversation_id=? AND message_id=? AND status='unknown'",
                              (reason,tenant,conversation,message))
                    return 'held'
                if reason == 'actor_revoked':
                    c.execute("UPDATE inbox_outbox SET status='cancelled',last_error=? WHERE tenant_id=? "
                              "AND conversation_id=? AND message_id=? AND status='unknown'",
                              (reason,tenant,conversation,message))
                    return 'cancelled'
                c.execute("""UPDATE inbox_outbox SET last_error=?,
                    status=CASE WHEN attempts>=? THEN 'cancelled' ELSE 'pending' END
                    WHERE tenant_id=? AND conversation_id=? AND message_id=? AND status='unknown'""",
                          (reason, max_attempts, tenant, conversation, message))
            return 'retry'
        return 'unknown'

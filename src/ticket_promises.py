"""A business's promise to get back to a customer, on the dashboard's ticket.

The tenant container owns WhatsApp delivery. This ledger owns the checked answer,
its assignee, deadline and stable intent key. A booking decision is independent.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from uuid import uuid4


TABLES = (
    """CREATE TABLE IF NOT EXISTS ticket_promises (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    ticket_id INTEGER NOT NULL,
    question TEXT NOT NULL,
    assignee_id TEXT NOT NULL,
    due_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('awaiting','ready','sending','queued','unknown','failed','sent','manual','delivered')),
    revision INTEGER NOT NULL DEFAULT 1,
    checked_source TEXT, checked_at TEXT, answer TEXT,
    send_key TEXT UNIQUE, intent_id INTEGER, delivery_note TEXT,
    UNIQUE(tenant_id,ticket_id)
);""",
    """CREATE INDEX IF NOT EXISTS ticket_promises_due ON ticket_promises(status,due_at);""",
    """CREATE TABLE IF NOT EXISTS ticket_promise_events (
    id INTEGER PRIMARY KEY, promise_id TEXT NOT NULL, kind TEXT NOT NULL,
    at TEXT NOT NULL, actor_id TEXT, note TEXT
);""",
    """CREATE INDEX IF NOT EXISTS ticket_promise_history ON ticket_promise_events(promise_id,id);""",
    """CREATE UNIQUE INDEX IF NOT EXISTS ticket_promise_one_reminder ON ticket_promise_events(promise_id) WHERE kind='overdue';""",
)

# Parent, trigger name and one complete SQLite statement.
ERASURE_TRIGGERS = (
    ("tickets", "ticket_promise_erasure", """CREATE TRIGGER IF NOT EXISTS ticket_promise_erasure BEFORE DELETE ON tickets BEGIN
    DELETE FROM ticket_promise_events WHERE promise_id IN
      (SELECT id FROM ticket_promises WHERE tenant_id=OLD.tenant_id AND ticket_id=OLD.id);
    DELETE FROM ticket_promises WHERE tenant_id=OLD.tenant_id AND ticket_id=OLD.id;
END;"""),
)

# Kept as a complete script for clients that initialize a full schema directly.
SCHEMA = "\n" + "\n".join(TABLES) + "\n" + "\n".join(sql for _, _, sql in ERASURE_TRIGGERS) + "\n"


class PromiseError(ValueError):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status


def _timestamp(value: datetime | None = None) -> str:
    moment = value or datetime.now(timezone.utc)
    if moment.utcoffset() is None:
        raise PromiseError(422, 'timezone_required')
    return moment.astimezone(timezone.utc).isoformat(timespec='milliseconds')


def _text(value: str, limit: int) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > limit:
        raise PromiseError(422, 'missing_or_long_text')
    return cleaned


def _ticket(c, tenant, ticket):
    if not c.execute('SELECT 1 FROM tickets WHERE tenant_id=? AND id=?', (tenant, ticket)).fetchone():
        raise PromiseError(404, 'ticket_not_found')


def _row(c, tenant, ticket):
    row = c.execute('SELECT * FROM ticket_promises WHERE tenant_id=? AND ticket_id=?', (tenant, ticket)).fetchone()
    return dict(row) if row else None


def _event(c, key, kind, actor=None, note=None, now=None):
    c.execute('INSERT INTO ticket_promise_events(promise_id,kind,at,actor_id,note) VALUES(?,?,?,?,?)',
              (key, kind, _timestamp(now), actor, note))


def _history(c, row):
    if row:
        row['history'] = [dict(e) for e in c.execute(
            'SELECT kind,at,actor_id,note FROM ticket_promise_events WHERE promise_id=? ORDER BY id', (row['id'],))]
    return row


def get(tenant: str, ticket: int):
    from src import storage
    with storage._conn() as c:
        c.execute('BEGIN')
        _ticket(c, tenant, ticket)
        return _history(c, _row(c, tenant, ticket))


def _edit(c, tenant, ticket, actor, role):
    row = _row(c, tenant, ticket)
    if not row:
        raise PromiseError(404, 'promise_not_found')
    if row['assignee_id'] != actor and role != 'owner':
        raise PromiseError(403, 'assignee_required')
    return row


def _expect(row, revision, statuses):
    if row['revision'] != revision or row['status'] not in statuses:
        raise PromiseError(409, 'promise_changed')


def save(tenant, ticket, actor, role, *, revision, assignee, due, question, now=None):
    from src import storage
    question = _text(question, 1000)
    deadline = _timestamp(due)
    with storage._ticket_write_txn() as c:
        _ticket(c, tenant, ticket)
        row = _row(c, tenant, ticket)
        if row:
            if (row['question'], row['assignee_id'], row['due_at']) == (question, assignee, deadline):
                return _history(c, row)
            row = _edit(c, tenant, ticket, actor, role)
            _expect(row, revision, ('awaiting', 'ready', 'failed'))
        if deadline <= _timestamp(now):
            raise PromiseError(422, 'future_deadline_required')
        if not row:
            if revision != 0:
                raise PromiseError(409, 'promise_changed')
            key = uuid4().hex
            c.execute("""INSERT INTO ticket_promises(id,tenant_id,ticket_id,question,assignee_id,due_at,status)
                         VALUES(?,?,?,?,?,?,'awaiting')""", (key, tenant, ticket, question, assignee, deadline))
            _event(c, key, 'created', actor, now=now)
        else:
            if question != row['question'] and row['status'] != 'awaiting':
                raise PromiseError(409, 'answer_already_prepared')
            c.execute("""UPDATE ticket_promises SET question=?,assignee_id=?,due_at=?,revision=revision+1
                         WHERE id=?""", (question, assignee, deadline, row['id']))
            _event(c, row['id'], 'updated', actor, now=now)
        return _history(c, _row(c, tenant, ticket))


def answer(tenant, ticket, actor, role, revision, source, message, *, now=None):
    from src import storage
    source, message = _text(source, 300), _text(message, 1000)
    with storage._ticket_write_txn() as c:
        row = _edit(c, tenant, ticket, actor, role)
        if row['status'] == 'ready' and row['checked_source'] == source and row['answer'] == message:
            return _history(c, row)
        _expect(row, revision, ('awaiting', 'ready', 'failed'))
        c.execute("""UPDATE ticket_promises SET status='ready',checked_source=?,checked_at=?,answer=?,
                     send_key=NULL,intent_id=NULL,delivery_note=NULL,revision=revision+1 WHERE id=?""",
                  (source, _timestamp(now), message, row['id']))
        _event(c, row['id'], 'ready', actor, now=now)
        return _history(c, _row(c, tenant, ticket))


def manual(tenant, ticket, actor, role, revision, *, now=None):
    from src import storage
    with storage._ticket_write_txn() as c:
        row = _edit(c, tenant, ticket, actor, role)
        if row['status'] == 'manual':
            return _history(c, row)
        _expect(row, revision, ('ready', 'failed'))
        c.execute("UPDATE ticket_promises SET status='manual',revision=revision+1 WHERE id=?", (row['id'],))
        _event(c, row['id'], 'manual', actor, now=now)
        return _history(c, _row(c, tenant, ticket))


def customer_ack(tenant, ticket, actor, role, revision, note):
    from src import storage
    proof = _text(note, 400)
    with storage._ticket_write_txn() as c:
        row = _edit(c, tenant, ticket, actor, role)
        if row['status'] == 'delivered':
            return _history(c, row)
        _expect(row, revision, ('sent', 'manual'))
        c.execute("UPDATE ticket_promises SET status='delivered',revision=revision+1 WHERE id=?", (row['id'],))
        _event(c, row['id'], 'customer_ack_reported_by_staff', actor, proof)
        return _history(c, _row(c, tenant, ticket))


def begin_send(tenant, ticket, actor, role, revision):
    from src import storage
    with storage._ticket_write_txn() as c:
        row = _edit(c, tenant, ticket, actor, role)
        if row['send_key'] and row['status'] in ('sending', 'queued', 'unknown', 'sent', 'delivered'):
            return _history(c, row)
        _expect(row, revision, ('ready',))
        key = f"promise:{row['id']}:{revision}"
        c.execute("""UPDATE ticket_promises SET send_key=?,status='sending',revision=revision+1 WHERE id=?""",
                  (key, row['id']))
        _event(c, row['id'], 'sending', actor)
        return _history(c, _row(c, tenant, ticket))


def observe_intent(tenant, ticket, intent):
    """Consume evidence returned by the tenant's sender for this immutable send."""
    from src import storage
    states = {'pending': 'queued', 'unknown': 'unknown', 'failed': 'failed', 'sent': 'sent'}
    with storage._ticket_write_txn() as c:
        row = _row(c, tenant, ticket)
        if not row or not row['send_key'] or row['send_key'] != intent.get('idempotency_key'):
            return _history(c, row)
        status = states.get(intent.get('status'))
        expected = hashlib.sha256(row['answer'].encode()).hexdigest()
        matches = (expected == intent['answer_hash'] if 'answer_hash' in intent else row['answer'] == intent.get('message'))
        if not matches:
            status = 'unknown'  # Someone revised this intent via the ordinary ticket surface.
        official_details = {'meta_' + s: s for s in ('accepted','delivered','read','failed')}
        official_state = official_details.get(intent.get('detail'))
        official = intent.get('official') is True or official_state is not None
        provider_receipt = intent.get('provider_receipt') or official_state
        if matches and provider_receipt in ('delivered', 'read'):
            events = {e[0] for e in c.execute("SELECT kind FROM ticket_promise_events WHERE promise_id=? AND kind IN ('provider_delivered','provider_read')", (row['id'],))}
            next_kind = 'provider_' + provider_receipt
            if next_kind in events or 'provider_read' in events:
                return _history(c, row)
            c.execute("""UPDATE ticket_promises SET status='delivered',intent_id=?,delivery_note=?,revision=revision+1
                         WHERE id=?""", (intent.get('id'), next_kind, row['id']))
            if 'provider_delivered' not in events:
                _event(c, row['id'], 'provider_delivered')
            if provider_receipt == 'read':
                _event(c, row['id'], 'provider_read')
            return _history(c, _row(c, tenant, ticket))
        # A slower GET of an older transport state cannot undo a terminal result.
        if row['status'] == 'sent' and official and status == 'sent' and row['delivery_note'] is None:
            c.execute("UPDATE ticket_promises SET delivery_note='official_accepted' WHERE id=?", (row['id'],))
            return _history(c, _row(c, tenant, ticket))
        if (not status or row['status'] in ('manual','delivered','failed') or (
                row['status'] == 'sent' and not (official and status == 'failed'))
                or (row['status'] == 'unknown' and status == 'queued') or row['status'] == status):
            return _history(c, row)
        c.execute("""UPDATE ticket_promises SET status=?,intent_id=?,delivery_note=?,revision=revision+1
                     WHERE id=?""", (status, intent.get('id'), 'official_accepted' if official and status == 'sent' else None, row['id']))
        _event(c, row['id'], status)
        return _history(c, _row(c, tenant, ticket))


def rejected(tenant, ticket, key, reason):
    """Only a definitive rejection before enqueue allows another reviewed answer."""
    from src import storage
    with storage._ticket_write_txn() as c:
        row = _row(c, tenant, ticket)
        if row and row['send_key'] == key and row['status'] == 'sending':
            c.execute("UPDATE ticket_promises SET status='failed',delivery_note=?,revision=revision+1 WHERE id=?",
                      (reason, row['id']))
            _event(c, row['id'], 'failed')


def tick_due(*, now=None):
    """Create the PIC's single internal reminder in the same transaction as the final eligibility check."""
    from src import storage
    at = _timestamp(now)
    with storage._ticket_write_txn() as c:
        return c.execute("""INSERT OR IGNORE INTO ticket_promise_events(promise_id,kind,at,actor_id)
              SELECT p.id,'overdue',?,p.assignee_id FROM ticket_promises p
              JOIN tickets t ON t.id=p.ticket_id AND t.tenant_id=p.tenant_id
              WHERE p.status='awaiting' AND p.due_at<=?
              AND NOT EXISTS (SELECT 1 FROM ticket_promise_events e WHERE e.promise_id=p.id AND e.kind='overdue')""",
                         (at, at)).rowcount


def queue(tenant, actor, *, view='all', offset=0, now=None):
    from src import storage
    at = _timestamp(now)
    with storage._conn() as c:
        if view == 'unassigned':
            rows = c.execute("""SELECT 'ticket-' || t.id AS id,t.id AS ticket_id,
                      coalesce(t.ai_summary,t.escalation_reason,t.vertical) AS question,NULL AS assignee_id,
                      NULL AS due_at,'unassigned' AS status,0 AS overdue,0 AS my_reminder
                      FROM tickets t WHERE t.tenant_id=? AND lower(t.status) IN ('open','escalated','pending','new')
                      AND NOT EXISTS (SELECT 1 FROM ticket_promises p WHERE p.tenant_id=t.tenant_id AND p.ticket_id=t.id)
                      ORDER BY t.created_at,t.id LIMIT 101 OFFSET ?""", (tenant,offset)).fetchall()
        else:
            filters = {'all': ('', ()), 'mine': ('AND p.assignee_id=?', (actor,)),
                       'overdue': ('AND p.due_at<=?', (at,)), 'ready': ("AND p.status='ready'", ())}
            if view not in filters:
                raise PromiseError(422,'invalid_queue')
            clause, args = filters[view]
            rows = c.execute(f"""SELECT p.id,p.ticket_id,p.question,p.assignee_id,p.due_at,p.status,
                        (p.due_at<=?) AS overdue,
                        (p.assignee_id=? AND p.status='awaiting' AND p.due_at<=? AND EXISTS
                          (SELECT 1 FROM ticket_promise_events e WHERE e.promise_id=p.id AND e.kind='overdue')) AS my_reminder
                     FROM ticket_promises p WHERE p.tenant_id=? AND p.status NOT IN ('sent','manual','delivered')
                     {clause} ORDER BY my_reminder DESC,p.due_at,p.ticket_id LIMIT 101 OFFSET ?""",
                     (at, actor, at, tenant, *args, offset)).fetchall()
    return {'items': [dict(r) for r in rows[:100]], 'more': len(rows)>100}


def owns_reminder(tenant_id, call_id, ticket_source):
    from src import storage
    from src.storage import ticket_wa
    if not call_id or not ticket_source:
        return False
    ticket = ticket_wa.get_ticket_by_source(tenant_id, call_id, ticket_source)
    if not ticket:
        return False
    with storage._conn() as c:
        return bool(_row(c, tenant_id, ticket['id']))


def metrics(tenant: str, *, now: datetime | None = None) -> dict:
    """Use matured promises for the denominator. A manual record remains separate from a receipt."""
    from datetime import timedelta
    from src import storage

    end = now or datetime.now(timezone.utc)
    start = _timestamp(end - timedelta(days=30))
    stop = _timestamp(end)
    with storage._conn() as c:
        values = c.execute("""WITH cohort AS (
          SELECT p.id,p.status,p.due_at,
            min(CASE WHEN e.kind IN ('sent','manual','customer_ack_reported_by_staff','provider_delivered')
                THEN e.at END) AS answer_at,
            min(CASE WHEN e.kind='customer_ack_reported_by_staff' THEN e.at END) AS manual_ack,
            min(CASE WHEN e.kind='provider_delivered' THEN e.at END) AS provider_ack
          FROM ticket_promises p LEFT JOIN ticket_promise_events e ON e.promise_id=p.id
          WHERE p.tenant_id=? AND p.due_at BETWEEN ? AND ? GROUP BY p.id)
          SELECT count(*) AS due, count(answer_at) AS final_recorded,
            count(CASE WHEN answer_at <= due_at THEN 1 END) AS final_on_time,
            count(manual_ack) AS customer_ack_reported, count(provider_ack) AS provider_received,
            count(CASE WHEN manual_ack<=due_at OR provider_ack<=due_at THEN 1 END) AS confirmed_received_on_time
          FROM cohort""",(tenant,start,stop)).fetchone()
        open_items = c.execute("""SELECT min(due_at) AS oldest_deadline,
          count(CASE WHEN status='unknown' THEN 1 END) AS uncertain
          FROM ticket_promises WHERE tenant_id=? AND status NOT IN ('sent','manual','delivered')""",
          (tenant,)).fetchone()
        oldest = c.execute("""SELECT strftime('%Y-%m-%dT%H:%M:%fZ', min(created_at)) FROM tickets WHERE tenant_id=?
           AND lower(status) IN ('open','escalated','pending','new')""",(tenant,)).fetchone()[0]
        # Same zero-turn criterion used in calls analytics, excluding ongoing calls.
        calls = c.execute("""SELECT count(*) AS no_turn_calls,
           count(CASE WHEN EXISTS (SELECT 1 FROM tickets t WHERE t.tenant_id=c.tenant_id AND t.call_id=c.call_id AND (
             EXISTS (SELECT 1 FROM ticket_manual_call_followups f WHERE f.tenant_id=t.tenant_id AND f.ticket_id=t.id)
             OR EXISTS (SELECT 1 FROM ticket_promises p WHERE p.tenant_id=t.tenant_id AND p.ticket_id=t.id
                         AND p.status IN ('sent','manual','delivered'))))
           THEN 1 END) AS no_turn_followed_up
           FROM calls c WHERE c.tenant_id=? AND c.ended_at IS NOT NULL AND coalesce(c.turns,0)=0
           AND julianday(c.started_at) BETWEEN julianday(?) AND julianday(?)""",(tenant,start,stop)).fetchone()
    return {**dict(values), **dict(open_items), **dict(calls), 'oldest_open_request':oldest, 'days':30}

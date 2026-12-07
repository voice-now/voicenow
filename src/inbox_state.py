"""Offline inbox state foundation; no WhatsApp adapter or dispatcher.

Identifiers supplied here must be proven by a future transport adapter. The
legacy chat-list observer must not use this module: display names and previews
are not stable identity. The canonical tenant-deletion workflow journals inbox
erasure for restore replay; this fixture foundation is not ready for real ingress.
"""
from __future__ import annotations

import sqlite3
import contextlib
import fcntl
import hashlib
import json
import os
import stat
from pathlib import Path
# D-24: skema identitas WhatsApp Web dihapus seluruhnya (lihat D-24 §1). Skema
# inbox SQLite legacy tetap dapat dimuat tanpa tabel identitas; inbox resmi kini
# stateless di Supabase, jadi tabel di modul ini hanya untuk data automation lama.
IDENTITY_SCHEMA = ""

SCHEMA = IDENTITY_SCHEMA + """
CREATE TABLE IF NOT EXISTS inbox_tenant_tombstones (
    tenant_id TEXT PRIMARY KEY,
    deleted_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS inbox_conversations (
    tenant_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('ai', 'needs_human', 'human')),
    generation INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (tenant_id, conversation_id)
);
CREATE TABLE IF NOT EXISTS inbox_incoming (
    tenant_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    content TEXT NOT NULL,
    received_generation INTEGER NOT NULL,
    received_mode TEXT NOT NULL CHECK(received_mode IN ('ai', 'needs_human', 'human')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (tenant_id, message_id)
);
CREATE TABLE IF NOT EXISTS inbox_outbox (
    tenant_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    generation INTEGER NOT NULL,
    content TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'ai' CHECK(kind IN ('ai', 'handoff', 'staff')),
    status TEXT NOT NULL CHECK(status IN ('pending', 'cancelled', 'unknown', 'sent')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    sent_at TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    anchor TEXT,
    actor_id TEXT,
    last_error TEXT,
    PRIMARY KEY (tenant_id, message_id)
);
CREATE TABLE IF NOT EXISTS inbox_handoff_issues (
    tenant_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    issue_id TEXT NOT NULL,
    ticket_id INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (tenant_id, conversation_id, issue_id)
);
CREATE TABLE IF NOT EXISTS inbox_handoff_events (
    tenant_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    issue_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (tenant_id, message_id)
);
CREATE TABLE IF NOT EXISTS inbox_reconciliations (
    tenant_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('sent', 'cancelled')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (tenant_id, message_id)
);
CREATE TABLE IF NOT EXISTS inbox_conversation_meta (
    tenant_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    title TEXT NOT NULL,
    key_kind TEXT NOT NULL CHECK(key_kind IN ('number', 'name')),
    opt_out INTEGER NOT NULL DEFAULT 0,
    ai_disabled INTEGER NOT NULL DEFAULT 0,
    ambiguous INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (tenant_id, conversation_id)
);
CREATE TABLE IF NOT EXISTS inbox_seen (
    tenant_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    wa_id TEXT NOT NULL,
    direction TEXT,
    seen_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (tenant_id, conversation_id, wa_id)
);
CREATE TABLE IF NOT EXISTS inbox_auto_texts (
    tenant_id TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    conversations TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (tenant_id, text_hash)
);
CREATE TABLE IF NOT EXISTS inbox_ticket_links (
    tenant_id TEXT NOT NULL,
    ticket_id INTEGER NOT NULL,
    conversation_id TEXT NOT NULL,
    anchor TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (tenant_id, ticket_id)
);
CREATE TABLE IF NOT EXISTS inbox_answer_evidence (
    tenant_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    snapshot_hash TEXT NOT NULL,
    published_at TEXT NOT NULL,
    voice_version INTEGER NOT NULL,
    source TEXT NOT NULL,
    retrieval_hash TEXT,
    PRIMARY KEY (tenant_id, message_id)
);
"""



# Review 4 Nov: withdrawing queued AI/handoff text on a mode change or staff reply.
# Staff replies are never withdrawn (the team typed them), and the rows are marked
# 'superseded' so the thread shows them as withdrawn, not "failed — send manually".
WITHDRAW_PENDING = """UPDATE inbox_outbox SET status='cancelled', last_error='superseded'
    WHERE tenant_id=? AND conversation_id=? AND status='pending' AND kind<>'staff'"""

def _required(*values: str) -> None:
    if any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError('nonempty tenant, conversation, message and content required')


def published_faq_evidence(tenant: str, question: str) -> str | None:
    """Retrieve an unambiguous exact FAQ from this tenant's live voice KB.

    This is evidence, not a decision that sending the answer is safe; no
    transport, contextual reasoning, or contradiction check is implied.
    """
    from src.prompts import knowledge

    if not tenant or tenant != os.environ.get('TENANT_ID', '').strip() or not isinstance(question, str) or not question.strip():
        return None
    try:
        data = knowledge.load_yaml(knowledge.default_path())  # bypass request-local draft
        if not isinstance(data['faq'], list) or any(not isinstance(item, dict) for item in data['faq']):
            return None
        items = [item for item in data['faq']
                 if isinstance(item.get('q'), str) and item['q'].strip().casefold() == question.strip().casefold()]
        if any(not isinstance(item.get('a'), str) or not item['a'].strip() for item in items):
            return None
        matches = [item['a'].strip() for item in items]
    except (OSError, ValueError, KeyError, TypeError, knowledge.yaml.YAMLError):
        return None
    return matches[0] if matches and len(set(matches)) == 1 else None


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


@contextlib.contextmanager
def _scope_lock(c: sqlite3.Connection, key: str):
    db_path = c.execute('PRAGMA database_list').fetchone()[2]
    if not db_path:
        raise ValueError('durable database required')
    path = Path(db_path).resolve()
    directory = path.parent / (path.name + '.inbox-locks')
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077:
        raise RuntimeError('unsafe inbox lock directory')
    digest = hashlib.sha256(key.encode()).hexdigest()
    fd = os.open(directory / (digest + '.lock'), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise RuntimeError('unsafe inbox lock')
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


@contextlib.contextmanager
def tenant_lock(c: sqlite3.Connection, tenant: str):
    """Serialize tenant inbox operations with retention on the same host."""
    _required(tenant)
    with _scope_lock(c, 'tenant:' + tenant):
        yield


@contextlib.contextmanager
def _conversation_lock(c: sqlite3.Connection, tenant: str, conversation: str):
    """Acquire tenant before conversation lock consistently, across processes."""
    with tenant_lock(c, tenant):
        with _scope_lock(c, 'conversation:' + str(len(tenant)) + ':' + tenant + conversation):
            yield


def set_mode(c: sqlite3.Connection, tenant: str, conversation: str, mode: str,
             expected_generation: int | None = None) -> dict:
    """Atomically change ownership and cancel replies queued in older epochs."""
    _required(tenant, conversation)
    if mode not in ('ai', 'human'):
        raise ValueError('invalid mode')
    with _conversation_lock(c, tenant, conversation):
        return _set_mode_locked(c, tenant, conversation, mode, expected_generation)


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


# ---------- LAUNCH-FINAL Batch 3: GA transport state ------------------------------
# Identity facts proven by the GA adapter (src/inbox_wa.py): the chat title that
# opened the conversation, which WhatsApp message ids were already seen there,
# and per-conversation switches. Nothing here sends anything.

SEEN_KEEP = 300  # ponytail: per-conversation cap; continuity needs only recent ids


def get_meta(c: sqlite3.Connection, tenant: str, conversation: str) -> dict | None:
    row = c.execute('SELECT * FROM inbox_conversation_meta WHERE tenant_id=? AND conversation_id=?',
                    (tenant, conversation)).fetchone()
    return dict(row) if row else None


def _require_live_inbox(c: sqlite3.Connection, tenant: str) -> None:
    if c.execute('SELECT 1 FROM inbox_tenant_tombstones WHERE tenant_id=?', (tenant,)).fetchone():
        raise ValueError('tenant inbox deleted')


def upsert_meta(c: sqlite3.Connection, tenant: str, conversation: str, title: str, key_kind: str) -> None:
    _required(tenant, conversation, title)
    with tenant_lock(c, tenant), c:
        _require_live_inbox(c, tenant)
        c.execute("""INSERT INTO inbox_conversation_meta(tenant_id,conversation_id,title,key_kind) VALUES (?,?,?,?)
            ON CONFLICT(tenant_id,conversation_id) DO UPDATE SET title=excluded.title,key_kind=excluded.key_kind,
            updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')""", (tenant, conversation, title, key_kind))
        c.execute("INSERT OR IGNORE INTO inbox_conversations(tenant_id,conversation_id,mode) VALUES (?,?,'ai')",
                  (tenant, conversation))


def set_flag(c: sqlite3.Connection, tenant: str, conversation: str, flag: str, value: bool) -> bool:
    if flag not in ('opt_out', 'ai_disabled', 'ambiguous'):
        raise ValueError('invalid flag')
    with _conversation_lock(c, tenant, conversation), c:
        previous = c.execute(f'SELECT {flag} FROM inbox_conversation_meta WHERE tenant_id=? AND conversation_id=?',
                             (tenant, conversation)).fetchone()
        cur = c.execute(f"""UPDATE inbox_conversation_meta SET {flag}=?,
            updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE tenant_id=? AND conversation_id=?""",
                        (1 if value else 0, tenant, conversation))
        if previous and value and not previous[0]:
            # Disabling automatic replies fences an in-flight model turn even
            # if the switch is enabled again before that model returns.
            c.execute('UPDATE inbox_conversations SET generation=generation+1 WHERE tenant_id=? AND conversation_id=?',
                      (tenant, conversation))
            c.execute(WITHDRAW_PENDING, (tenant, conversation))
    return cur.rowcount == 1


def seen_ids(c: sqlite3.Connection, tenant: str, conversation: str) -> set:
    return {r[0] for r in c.execute('SELECT wa_id FROM inbox_seen WHERE tenant_id=? AND conversation_id=?',
                                    (tenant, conversation))}


def mark_seen(c: sqlite3.Connection, tenant: str, conversation: str, msgs: list) -> None:
    """Remember the WhatsApp ids visible in an opened conversation (bounded)."""
    with tenant_lock(c, tenant), c:
        _require_live_inbox(c, tenant)
        c.executemany('INSERT OR IGNORE INTO inbox_seen(tenant_id,conversation_id,wa_id,direction) VALUES (?,?,?,?)',
                      [(tenant, conversation, m['id'], m.get('dir')) for m in msgs if m.get('id')])
        c.execute("""DELETE FROM inbox_seen WHERE tenant_id=? AND conversation_id=? AND rowid NOT IN (
            SELECT rowid FROM inbox_seen WHERE tenant_id=? AND conversation_id=? ORDER BY rowid DESC LIMIT ?)""",
                  (tenant, conversation, tenant, conversation, SEEN_KEEP))


def latest_seen(c: sqlite3.Connection, tenant: str, conversation: str) -> str | None:
    row = c.execute('SELECT wa_id FROM inbox_seen WHERE tenant_id=? AND conversation_id=? ORDER BY rowid DESC LIMIT 1',
                    (tenant, conversation)).fetchone()
    return row[0] if row else None


def note_foreign_text(c: sqlite3.Connection, tenant: str, conversation: str, text_hash: str) -> int:
    """Count distinct conversations that showed this non-Voice-Now outgoing text.

    WhatsApp Business greeting/away messages repeat verbatim across chats; a text
    seen in two or more conversations is an automatic message, not a staff reply.
    """
    with tenant_lock(c, tenant), c:
        _require_live_inbox(c, tenant)
        row = c.execute('SELECT conversations FROM inbox_auto_texts WHERE tenant_id=? AND text_hash=?',
                        (tenant, text_hash)).fetchone()
        convs = set(filter(None, (row[0] if row else '').split('\n')))
        if conversation not in convs and len(convs) < 20:
            convs.add(conversation)
            c.execute("""INSERT INTO inbox_auto_texts(tenant_id,text_hash,conversations) VALUES (?,?,?)
                ON CONFLICT(tenant_id,text_hash) DO UPDATE SET conversations=excluded.conversations""",
                      (tenant, text_hash, '\n'.join(sorted(convs))))
    return len(convs)


def link_ticket(c: sqlite3.Connection, tenant: str, ticket_id: int, conversation: str, anchor: str) -> None:
    _required(tenant, conversation, anchor)
    with tenant_lock(c, tenant), c:
        _require_live_inbox(c, tenant)
        c.execute('INSERT OR IGNORE INTO inbox_ticket_links(tenant_id,ticket_id,conversation_id,anchor) VALUES (?,?,?,?)',
                  (tenant, int(ticket_id), conversation, anchor))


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

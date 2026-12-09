"""Per-conversation switches, seen ids and links (dulu di :mod:`src.inbox_state`)."""

from __future__ import annotations

import sqlite3

from src.inbox_state.guards import _require_live_inbox, _required
from src.inbox_state.locks import _conversation_lock, tenant_lock
from src.inbox_state.schema import WITHDRAW_PENDING


# ---------- LAUNCH-FINAL Batch 3: GA transport state ------------------------------
# Identity facts proven by the GA adapter (src/inbox_wa.py): the chat title that
# opened the conversation, which WhatsApp message ids were already seen there,
# and per-conversation switches. Nothing here sends anything.

SEEN_KEEP = 300  # ponytail: per-conversation cap; continuity needs only recent ids


def get_meta(c: sqlite3.Connection, tenant: str, conversation: str) -> dict | None:
    row = c.execute('SELECT * FROM inbox_conversation_meta WHERE tenant_id=? AND conversation_id=?',
                    (tenant, conversation)).fetchone()
    return dict(row) if row else None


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

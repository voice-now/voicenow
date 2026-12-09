"""SQLite inbox schema constants (dulu di :mod:`src.inbox_state`)."""

from __future__ import annotations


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

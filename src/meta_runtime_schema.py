"""Additive SQLite state for the official tenant transport (v24)."""

TABLES = (
    """CREATE TABLE IF NOT EXISTS meta_runtime_inputs (
  tenant_id TEXT NOT NULL, conversation_id TEXT NOT NULL, peer TEXT NOT NULL,
  provider_id TEXT NOT NULL, message_key TEXT NOT NULL, provider_at INTEGER NOT NULL,
  PRIMARY KEY(tenant_id,provider_id)
);""",
    """CREATE INDEX IF NOT EXISTS meta_runtime_contact ON meta_runtime_inputs(tenant_id,conversation_id,provider_at);""",
    """CREATE TABLE IF NOT EXISTS meta_runtime_dispatches (
  tenant_id TEXT NOT NULL, intent_key TEXT NOT NULL, callback_key TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('inbox','ticket')), local_id TEXT NOT NULL,
  peer TEXT NOT NULL, provider_id TEXT, state TEXT NOT NULL,
  PRIMARY KEY(tenant_id,intent_key), UNIQUE(tenant_id,kind,local_id)
);""",
    """CREATE INDEX IF NOT EXISTS meta_runtime_receipts ON meta_runtime_dispatches(tenant_id,peer,provider_id);""",
    """CREATE TABLE IF NOT EXISTS meta_runtime_calls (
  tenant_id TEXT NOT NULL, provider_id TEXT NOT NULL, call_id TEXT NOT NULL, peer TEXT,
  phase TEXT NOT NULL, created_at INTEGER NOT NULL, media_observed INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(tenant_id,provider_id)
);""",
)

# Parent, trigger name and one complete SQLite statement.
ERASURE_TRIGGERS = (
    ("inbox_incoming", "meta_input_erasure", """CREATE TRIGGER IF NOT EXISTS meta_input_erasure AFTER DELETE ON inbox_incoming BEGIN
  DELETE FROM meta_runtime_inputs WHERE tenant_id=OLD.tenant_id AND message_key=OLD.message_id;
END;"""),
    ("inbox_outbox", "meta_outbox_erasure", """CREATE TRIGGER IF NOT EXISTS meta_outbox_erasure AFTER DELETE ON inbox_outbox BEGIN
  DELETE FROM meta_runtime_dispatches WHERE tenant_id=OLD.tenant_id AND kind='inbox' AND local_id=OLD.message_id;
END;"""),
    ("ticket_wa_intents", "meta_ticket_send_erasure", """CREATE TRIGGER IF NOT EXISTS meta_ticket_send_erasure AFTER DELETE ON ticket_wa_intents BEGIN
  DELETE FROM meta_runtime_dispatches WHERE tenant_id=OLD.tenant_id AND kind='ticket' AND local_id=CAST(OLD.id AS TEXT);
END;"""),
    ("calls", "meta_call_erasure", """CREATE TRIGGER IF NOT EXISTS meta_call_erasure AFTER DELETE ON calls BEGIN
  DELETE FROM meta_runtime_calls WHERE tenant_id=OLD.tenant_id AND call_id=OLD.call_id;
END;"""),
)

# Kept as a complete script for clients that initialize a full schema directly.
SCHEMA = "\n" + "\n".join(TABLES) + "\n" + "\n".join(sql for _, _, sql in ERASURE_TRIGGERS) + "\n"

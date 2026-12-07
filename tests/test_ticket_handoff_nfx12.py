"""NFX-12 — D1 migrasi aditif kolom handoff tiket (G-10a).

SQLite lokal self-migrating (user_version 3); Supabase via file migrasi
(pending push staging lewat workflow Deploy — BUKAN db push manual).
"""
from __future__ import annotations

import sqlite3


def _memdb(version: int = 2) -> sqlite3.Connection:
    import src.storage as st

    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE tickets (id INTEGER PRIMARY KEY, call_id TEXT)")
    c.execute(f"PRAGMA user_version = {version}")
    st._migrate(c)
    return c


def test_migration_adds_nullable_columns():
    c = _memdb()
    cols = {r[1]: r for r in c.execute("PRAGMA table_info(tickets)").fetchall()}
    assert cols["escalation_reason"][2].upper() == "TEXT"
    assert cols["ai_summary"][2].upper() == "TEXT"
    assert cols["escalation_reason"][3] == 0  # nullable (bukan NOT NULL)
    # The complete current migration chain includes the handoff columns.
    from src.storage import MIGRATIONS
    assert c.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    assert len(MIGRATIONS) >= 8
    assert c.execute("SELECT name FROM sqlite_master WHERE name='demo_transcript_consents'").fetchone()
    assert c.execute("SELECT name FROM sqlite_master WHERE name='ticket_wa_intents'").fetchone()


def test_legacy_insert_still_works():
    c = _memdb()
    c.execute("INSERT INTO tickets (call_id) VALUES ('call-1')")
    row = c.execute("SELECT escalation_reason, ai_summary FROM tickets").fetchone()
    assert row == (None, None)


def test_migration_tidak_butuh_file_supabase():
    from pathlib import Path

    assert not Path("supabase/migrations/20261012000000_ticket_handoff.sql").exists()

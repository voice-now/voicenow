"""SQLite schema registry: base DDL, versioned MIGRATIONS, tenant/erasure helpers.

Single source of truth for table shape. MIGRATIONS is append-only and its
length is the expected PRAGMA user_version; never edit an applied entry.
Formerly the first half of src/storage.py (T-11 / PR-1 / MT-19).
"""

from __future__ import annotations

import sqlite3

from . import connections as _c4conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
  call_id         TEXT PRIMARY KEY,
  started_at      TEXT NOT NULL,
  ended_at        TEXT,
  caller          TEXT,
  turns           INTEGER DEFAULT 0,
  e2e_median_ms   INTEGER,
  tenant_id       TEXT NOT NULL DEFAULT 'default',
  entry_context   TEXT  -- FUN-01: titik masuk demo (hero|pricing|language|use-case); NULL utk non-demo
);

CREATE TABLE IF NOT EXISTS reservations (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  call_id         TEXT NOT NULL REFERENCES calls(call_id),
  created_at      TEXT NOT NULL,
  nama            TEXT,
  tanggal         TEXT,
  malam           INTEGER,
  pax             INTEGER,
  catatan         TEXT,
  status          TEXT DEFAULT 'baru',
  tenant_id       TEXT NOT NULL DEFAULT 'default'
);

-- B2B-06: tabel generik untuk engine booking (semua vertikal). Additive —
-- reservations tidak disentuh. Slot dinamis disimpan sebagai JSON.
CREATE TABLE IF NOT EXISTS bookings (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  call_id         TEXT,
  created_at      TEXT NOT NULL,
  resource_type   TEXT,
  slots_json      TEXT,
  status          TEXT DEFAULT 'confirmed'
);

-- B2B-10: jadwal resource (availability adapter). Additive — TANPA RRULE
-- (YAGNI). Recurring = data duplicate, bukan cron. slot_label disimpan
-- sebagai start time "HH:MM" (restaurant) atau NULL (villa).
CREATE TABLE IF NOT EXISTS resource_schedule (
  id              INTEGER PRIMARY KEY,
  resource_type   TEXT NOT NULL,    -- "restaurant" | "villa"
  date            TEXT NOT NULL,    -- ISO YYYY-MM-DD
  slot_label      TEXT,             -- restaurant: "HH:MM" start time; villa: NULL
  capacity        INTEGER,          -- restaurant: pax ceiling per slot
  blackout        INTEGER DEFAULT 0 -- 1 = tutup (holiday/maintenance)
);
"""


# PR-1: tabel generik untuk engine ticket (semua vertikal). Additive —
# bookings/reservations tidak disentuh. Slot dinamis disimpan sebagai JSON.
TICKETS_SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vertical TEXT NOT NULL,
    call_id TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    slots_json TEXT NOT NULL,
    status TEXT DEFAULT 'open',
    notes TEXT,
    tenant_id TEXT NOT NULL DEFAULT 'default'
);
CREATE INDEX IF NOT EXISTS tickets_vertical_idx ON tickets(vertical);
CREATE INDEX IF NOT EXISTS tickets_call_id_idx ON tickets(call_id);
CREATE INDEX IF NOT EXISTS tickets_status_idx ON tickets(status);
"""

# ---------------------------------------------------------------------------
# MT-19 — versioned SQLite migrations (stdlib sqlite3, no new dependency)
# ---------------------------------------------------------------------------
# Aturan per jenis perubahan (jangan edit entri yang sudah terpakai — append-only):
# - ADD COLUMN: NOT NULL wajib DEFAULT       e.g. ALTER TABLE t ADD COLUMN x TEXT DEFAULT ''
# - CREATE INDEX: pakai IF NOT EXISTS
# - DROP COLUMN: SQLite >=3.35, ALTER TABLE t DROP COLUMN x
# - Ubah tipe/struktur: rebuild satu transaksi (CREATE baru → INSERT SELECT → DROP → RENAME)
# - Backfill: UPDATE dalam migration yang sama
# - kb_search FTS5 JANGAN masuk MIGRATIONS — selalu rebuild_kb_index()
#
# Kebijakan rolling restart:
# - Migration di-bake ke image; tiap container self-migrating saat startup via init_db()/_migrate().
# - TANPA orkestrator terpusat; control plane TIDAK menyentuh SQLite tenant.
# - Hapus/ganti nama kolom = rilis dua langkah: v_N kompatibel dua skema, v_N+1 menghapus.
MIGRATIONS: list[str] = []

# DEMO-TRACK-01 (2026-09-29): tabel tracking demo publik (sesi, event, pageview).
# Anonim: IP di-hash salt harian di caller; tanpa audio; tanpa PII terstruktur.
MIGRATIONS.append(
    """
CREATE TABLE IF NOT EXISTS demo_sessions (
    id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    context TEXT,
    locale TEXT,
    device_class TEXT,
    ip_hash TEXT,
    turn_count INTEGER NOT NULL DEFAULT 0,
    duration_sec REAL,
    user_agent_hash TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    session_key TEXT
);
CREATE INDEX IF NOT EXISTS demo_sessions_started_idx ON demo_sessions(started_at);
CREATE TABLE IF NOT EXISTS demo_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    session_key TEXT,
    ts TEXT NOT NULL,
    event_type TEXT NOT NULL,
    detail TEXT,
    turn_index INTEGER
);
CREATE INDEX IF NOT EXISTS demo_events_session_idx ON demo_events(session_id);
CREATE INDEX IF NOT EXISTS demo_events_ts_idx ON demo_events(ts);
CREATE TABLE IF NOT EXISTS demo_page_views (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    path TEXT NOT NULL,
    referrer_host TEXT,
    utm_source TEXT,
    utm_medium TEXT,
    utm_campaign TEXT,
    device_class TEXT,
    session_key TEXT,
    ip_hash TEXT
);
CREATE INDEX IF NOT EXISTS demo_page_views_ts_idx ON demo_page_views(ts);
PRAGMA user_version = 1;
"""
)

# CH-03 (2026-09-30): chat_events — inbox chat WhatsApp (listener pasif).
# Append-only seperti demo_events; kategori diisi classifier (CH-06), status
# berjalan logged → replied/escalated. SSOT funnel = gabungan calls (voice) +
# chat_events (chat) — tabel calls TIDAK disentuh.
MIGRATIONS.append(
    """
CREATE TABLE IF NOT EXISTS chat_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    thread_key TEXT NOT NULL,
    pengirim TEXT,
    preview_text TEXT,
    kategori TEXT,
    status TEXT NOT NULL DEFAULT 'logged',
    outcome TEXT,
    tenant_id TEXT NOT NULL DEFAULT 'default'
);
CREATE INDEX IF NOT EXISTS chat_events_ts_idx ON chat_events(ts);
CREATE INDEX IF NOT EXISTS chat_events_tenant_idx ON chat_events(tenant_id);
PRAGMA user_version = 2;
"""
)

# NFX-12 (G-10a): kolom handoff tiket — paket eskalasi utk staf callback.
# Nullable, tanpa backfill/index (expand-only; SQLite lokal self-migrating,
# Supabase dev via migrasi 20261012000000_ticket_handoff.sql).
MIGRATIONS.append(
    """
ALTER TABLE tickets ADD COLUMN escalation_reason TEXT;
ALTER TABLE tickets ADD COLUMN ai_summary TEXT;
PRAGMA user_version = 3;
"""
)

# DQ-02: additive SQLite-only migration, uses the existing pre-migration backup.
from src.storage.demo_transcripts import SCHEMA as _DEMO_TEXT_SCHEMA
MIGRATIONS.append(_DEMO_TEXT_SCHEMA + "\nPRAGMA user_version = 4;")

MIGRATIONS.append("""
CREATE TABLE IF NOT EXISTS demo_call_metrics (
 session_id TEXT PRIMARY KEY REFERENCES demo_sessions(id), call_id TEXT NOT NULL,
 stages_json TEXT NOT NULL, latency_sample_count INTEGER NOT NULL DEFAULT 0,
 latency_source TEXT NOT NULL DEFAULT 'server_speech_end_to_first_pcm',
 teardown_ms REAL, persistence_flush_ms REAL, updated_at TEXT NOT NULL
);
PRAGMA user_version = 5;
""")

# DTL-03: separate immutable visitor-consent proof and restore-ledger identity.
from src.storage.demo_transcripts import LIFECYCLE_SCHEMA as _DEMO_LIFECYCLE_SCHEMA
MIGRATIONS.append(_DEMO_LIFECYCLE_SCHEMA + "\nPRAGMA user_version = 6;")

# N02 (24 Okt 2026): intent pesan WhatsApp tiket — keputusan staf Confirm/
# Follow-up → antrean pengiriman via sesi WA tenant. Additive, tanpa backfill.
# Kontrak: runs/N02-TICKET-WHATSAPP/contracts.md §4.
from src.storage.ticket_wa import SCHEMA as _TICKET_WA_SCHEMA
MIGRATIONS.append(_TICKET_WA_SCHEMA + "\nPRAGMA user_version = 7;")

# N02/REVIEW-01 (25 Okt 2026): lease attempt pengiriman — membedakan attempt
# aktif vs abandoned-unknown. Rekonsiliasi staf ditolak selama attempt masih
# hidup (grace N02_ATTEMPT_LEASE_S), membuka retry hanya setelahnya.
from src.storage.ticket_wa import REVIEW01_SCHEMA as _TICKET_WA_R1_SCHEMA
MIGRATIONS.append(_TICKET_WA_R1_SCHEMA + "\nPRAGMA user_version = 8;")

# AIH-CALL-02: stable source-event identity, scoped to tenant and call.
MIGRATIONS.append("""
CREATE TABLE IF NOT EXISTS call_followup_events (
    tenant_id TEXT NOT NULL, call_id TEXT NOT NULL, event_id TEXT NOT NULL,
    vertical TEXT NOT NULL, slots_json TEXT NOT NULL, ticket_id INTEGER NOT NULL,
    PRIMARY KEY (tenant_id, call_id, event_id)
);
PRAGMA user_version = 9;
""")

# AIH inbox state: additive; no listener or dispatch enabled by this schema.
from src.inbox_state import SCHEMA as _INBOX_STATE_SCHEMA
MIGRATIONS.append(_INBOX_STATE_SCHEMA + "\nPRAGMA user_version = 10;")

# Staff-owned reusable messages; this does not enable sending.
from src.storage.message_templates import SCHEMA as _MESSAGE_TEMPLATES_SCHEMA
MIGRATIONS.append(_MESSAGE_TEMPLATES_SCHEMA + "\nPRAGMA user_version = 11;")

# Older WIP databases have v9 events without a creation timestamp. Treat the
# migration time as their conservative age, never as an earlier creation date.
MIGRATIONS.append("""
ALTER TABLE call_followup_events ADD COLUMN created_at TEXT;
UPDATE call_followup_events SET created_at=CURRENT_TIMESTAMP WHERE created_at IS NULL;
PRAGMA user_version = 12;
""")

# This upgrade handles both versions of the earlier local inbox schema.
MIGRATIONS.append("-- inbox schema upgrade is performed transactionally by migrate_v13")

MIGRATIONS.append("""
CREATE TABLE IF NOT EXISTS ticket_manual_call_followups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    ticket_id INTEGER NOT NULL,
    idempotency_hash TEXT NOT NULL,
    outcome TEXT NOT NULL,
    note TEXT NOT NULL,
    actor_id TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (tenant_id, idempotency_hash)
);
CREATE INDEX IF NOT EXISTS ticket_manual_call_followups_ticket_idx
    ON ticket_manual_call_followups (tenant_id, ticket_id, id);
PRAGMA user_version = 14;
""")

MIGRATIONS.append("""
CREATE TABLE IF NOT EXISTS inbox_reconciliations (
    tenant_id TEXT NOT NULL, conversation_id TEXT NOT NULL, message_id TEXT NOT NULL,
    actor_id TEXT NOT NULL, outcome TEXT NOT NULL CHECK(outcome IN ('sent', 'cancelled')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (tenant_id, message_id)
);
PRAGMA user_version = 15;
""")

MIGRATIONS.append("""
CREATE TABLE IF NOT EXISTS inbox_answer_evidence (
    tenant_id TEXT NOT NULL, conversation_id TEXT NOT NULL, message_id TEXT NOT NULL,
    snapshot_hash TEXT NOT NULL, published_at TEXT NOT NULL, voice_version INTEGER NOT NULL,
    source TEXT NOT NULL, PRIMARY KEY (tenant_id, message_id)
);
-- Older queued answers did not carry a published snapshot. Unknown or sent
-- attempts are preserved for staff reconciliation, never requeued.
UPDATE inbox_outbox SET status='cancelled'
  WHERE status='pending' AND kind='ai'
    AND NOT EXISTS (
      SELECT 1 FROM inbox_answer_evidence e
      WHERE e.tenant_id=inbox_outbox.tenant_id
        AND e.conversation_id=inbox_outbox.conversation_id
        AND e.message_id=inbox_outbox.message_id
    );
PRAGMA user_version = 16;
""")

# AIH-INBOX-20261103: kb.rag evidence fence + dispatch sent_at are added by a
# guarded Python migration (ALTER TABLE has no IF NOT EXISTS in SQLite).
MIGRATIONS.append("-- inbox evidence/latency columns are added by migrate_v17")

# LAUNCH-FINAL Batch 3: staff replies + GA identity tables (inbox_migration18).
MIGRATIONS.append("-- inbox GA transport state is added by migrate_v18")

# Minimal request tombstones survive relay retries. The external privacy
# journal reinstates these hashes before an older backup may serve traffic.
TICKET_TOMBSTONES_SCHEMA = """CREATE TABLE IF NOT EXISTS ticket_request_tombstones (
    tenant_id TEXT NOT NULL, call_hash TEXT NOT NULL, source_hash TEXT NOT NULL,
    deleted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (tenant_id, source_hash)
);"""
MIGRATIONS.append(TICKET_TOMBSTONES_SCHEMA + '\nPRAGMA user_version = 19;')
# D-24: skema identitas WhatsApp Web dihapus. Nomor user_version tetap dilompati
# agar DB lama tidak "turun versi"; inbox resmi kini stateless di Supabase.
MIGRATIONS.append('-- D-24: WA Web identity schema removed\nPRAGMA user_version = 20;')

# AIH-HARDEN: binding identitas operator (v21) + anchor/receipt (v22).
MIGRATIONS.append('-- operator account binding is added by migrate_v21')
MIGRATIONS.append('-- anchor evidence + provider receipts are added by migrate_v22')
from src import ticket_promises as _promises, meta_runtime_schema as _meta_schema
from src.automation import questions as _questions, chat_events as _chat_events

TICKET_PROMISES_SCHEMA = _promises.SCHEMA
META_RUNTIME_SCHEMA = _meta_schema.SCHEMA
WORKFLOW_QUESTIONS_SCHEMA = _questions.SCHEMA
_ERASURE_DELTAS = {
    23: (_promises, 'PRAGMA user_version = 23;'),
    24: (_meta_schema, 'PRAGMA user_version = 24;'),
    25: (_questions, 'PRAGMA user_version = 25;'),
    26: (_chat_events, 'PRAGMA user_version = 26;'),
}
for _schema, _version_sql in _ERASURE_DELTAS.values():
    MIGRATIONS.append(f'BEGIN IMMEDIATE;\n{_schema.SCHEMA}\n{_version_sql}\nCOMMIT;')

_ERASURE_TRIGGERS = tuple(trigger for module, _ in _ERASURE_DELTAS.values()
                          for trigger in module.ERASURE_TRIGGERS)
_ERASURE_CHILDREN = {'ticket_promises', 'ticket_promise_events', 'meta_runtime_inputs',
                   'meta_runtime_dispatches', 'meta_runtime_calls', 'automation_questions', 'chat_automation_events'}
_ERASURE_NAMES = tuple(_ERASURE_CHILDREN | {name for parent, trigger, _ in _ERASURE_TRIGGERS for name in (parent, trigger)})
_ERASURE_OBJECTS = ('SELECT name,type FROM main.sqlite_master WHERE name IN (' +
                    ','.join('?' for _ in _ERASURE_NAMES) + ')')


def _install_erasure_schema(conn: sqlite3.Connection, version: int | None = None) -> None:
    """Install child storage and only the triggers whose parent table exists, atomically."""
    if conn.in_transaction:
        raise sqlite3.OperationalError('erasure schema installation requires an idle connection')
    selected = (_ERASURE_DELTAS[version],) if version is not None else _ERASURE_DELTAS.values()
    with _c4conn._ticket_write_txn(conn):
        current = conn.execute('PRAGMA user_version').fetchone()[0]
        if version is not None:
            if current >= version:
                return  # A concurrent initialization already completed this delta.
            if current != version - 1:
                raise RuntimeError(f'unexpected SQLite schema version {current} before v{version}')
        elif current != len(MIGRATIONS):
            return
        for module, _ in selected:
            for statement in module.TABLES:
                conn.execute(statement)
        objects = dict(conn.execute(_ERASURE_OBJECTS, _ERASURE_NAMES))
        for module, _ in selected:
            for parent, name, statement in module.ERASURE_TRIGGERS:
                if objects.get(parent) == 'table' and objects.get(name) != 'trigger':
                    conn.execute(statement)
        if version is not None:
            conn.execute(_ERASURE_DELTAS[version][1])


def _repair_erasure_schema(conn: sqlite3.Connection) -> None:
    """A current-version partial restore may have gained parents since migration."""
    objects = dict(conn.execute(_ERASURE_OBJECTS, _ERASURE_NAMES))
    if (any(objects.get(name) != 'table' for name in _ERASURE_CHILDREN) or
            any(objects.get(parent) == 'table' and objects.get(name) != 'trigger'
                for parent, name, _ in _ERASURE_TRIGGERS)):
        _install_erasure_schema(conn)

# SUD-01: idempotent tenant_id migration for unified dev DB.
# Runs on every init_db() via PRAGMA table_info guard — legacy rows keep DEFAULT 'default'.
_TENANT_TABLES = ("tickets", "reservations", "calls")


def _ensure_tenant_id(conn: sqlite3.Connection) -> None:
    # Statement per tabel selalu literal (whitelist) — nama tabel tidak pernah
    # diinterpolasi, jadi tidak ada jalur injection.
    for tbl in _TENANT_TABLES:
        if tbl == "tickets":
            cols = {row[1] for row in conn.execute("PRAGMA table_info(tickets)").fetchall()}
            alter = "ALTER TABLE tickets ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'"
            index = "CREATE INDEX IF NOT EXISTS tickets_tenant_id_idx ON tickets(tenant_id)"
        elif tbl == "reservations":
            cols = {row[1] for row in conn.execute("PRAGMA table_info(reservations)").fetchall()}
            alter = "ALTER TABLE reservations ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'"
            index = "CREATE INDEX IF NOT EXISTS reservations_tenant_id_idx ON reservations(tenant_id)"
        elif tbl == "calls":
            cols = {row[1] for row in conn.execute("PRAGMA table_info(calls)").fetchall()}
            alter = "ALTER TABLE calls ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'"
            index = "CREATE INDEX IF NOT EXISTS calls_tenant_id_idx ON calls(tenant_id)"
        else:
            continue
        if not cols:
            continue  # table not yet created (e.g. in-memory before SCHEMA)
        if "tenant_id" not in cols:
            conn.execute(alter)
        conn.execute(index)

    # FUN-01: kolom entry_context (panggilan demo lama = NULL)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(calls)").fetchall()}
    if cols and "entry_context" not in cols:
        conn.execute("ALTER TABLE calls ADD COLUMN entry_context TEXT")

"""T-11 — Penyimpanan reservasi via SQLite (stdlib, tanpa ORM).

Skema per docs/08 §3:
  calls(call_id PK, started_at, ended_at, caller, turns, e2e_median_ms)
  reservations(id PK auto, call_id FK, created_at, nama, tanggal, malam,
               pax, catatan, status DEFAULT 'baru')

Aturan: `tanggal` disimpan APA ADANYA dari penelepon ("tanggal 15",
"besok", "weekend depan"). Normalisasi ke DATE hanya bila unambiguous,
di lapisan lain (slot-state / availability check) — bukan di sini
(docs/08 §3).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import logging
import re
import sqlite3
import uuid
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

log = logging.getLogger(__name__)

# src/storage/kb re-export — allow `import src.storage.kb` when storage is file+directory
# Python treats a file with __path__ as package for submodule discovery (src/storage/kb.py).
__path__ = [str(Path(__file__).parent / "storage")]  # type: ignore[attr-defined]

# C4 (RUN3): implementasi boundary koneksi/transaksi pemilik tunggal di
# src/storage/connections.py — domain (src.storage.calls) memakai boundary
# itu LANGSUNG. Facade menyediakan nama yang sama sebagai delegator tipis
# yang memanggil `_connect` LEVEL FACADE — semantik patch/intercept lama
# (test barrier `storage._connect`, hook koneksi) tetap utuh. DB_PATH di
# facade = properti forward (swap kelas modul di akhir file) supaya
# pengalihan runtime (`storage.DB_PATH = ...`, 39+ test) mengubah nilai
# yang sama yang dibaca `_connect`.
from src.storage import connections as _c4conn


def _connect() -> sqlite3.Connection:
    return _c4conn._connect()

PROFILES_PATH = Path("data/profiles")

# B2B-12: detect FTS5 at module load. Falls back to LIKE-based search when
# unavailable. Probe via CREATE VIRTUAL TABLE — sqlite3 has no public
# capability query, so a sandbox create-and-drop is the portable check.
def _probe_fts5() -> bool:
    try:
        c = sqlite3.connect(":memory:")
        try:
            c.execute("CREATE VIRTUAL TABLE _fts5_probe USING fts5(x)")
            c.execute("DROP TABLE _fts5_probe")
            return True
        finally:
            c.close()
    except sqlite3.OperationalError:
        return False


_FTS5_AVAILABLE = _probe_fts5()
if not _FTS5_AVAILABLE:
    log.warning("FTS5 not compiled; kb search will use LIKE fallback (slower)")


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


def _migrate(conn: sqlite3.Connection) -> None:
    """Apply pending MIGRATIONS sequentially, bumping user_version per delta.

    - Reads PRAGMA user_version as current index into MIGRATIONS.
    - If pending non-empty, VACUUM INTO backup BEFORE first transaction (N = initial version).
    - Each delta runs in its own transaction; SETIAP delta wajib diakhiri statement
      literal `PRAGMA user_version = N;` (ditulis penulis migration, tidak pernah
      diinterpolasi di sini — PRAGMA tidak mendukung parameter binding).
    - On failure, exception propagates and that delta's transaction rolls back (user_version unchanged).
    """
    cur = conn.execute("PRAGMA user_version")
    row = cur.fetchone()
    ver = int(row[0] if row and row[0] is not None else 0)
    if ver >= len(MIGRATIONS):
        if ver == len(MIGRATIONS) and ver >= max(_ERASURE_DELTAS):
            _repair_erasure_schema(conn)
        return
    pending = MIGRATIONS[ver:]
    if not pending:
        return
    # Backup once-before-migrate, outside any transaction (VACUUM INTO cannot be in tx).
    # Destination = sibling of DB file: <db_parent>/pre_migrate_v{N}.db (N = initial ver).
    # For :memory: or non-file, fallback to data/pre_migrate_v{N}.db relative to cwd.
    try:
        db_file = str(_c4conn.DB_PATH)
        if db_file == ":memory:" or not db_file:
            backup_path = Path(f"data/pre_migrate_v{ver}.db")
        else:
            backup_path = Path(db_file).parent / f"pre_migrate_v{ver}.db"
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        # If backup already exists from prior failed attempt, remove to allow VACUUM INTO.
        if backup_path.exists():
            try:
                backup_path.unlink()
            except Exception:
                pass
        # VACUUM INTO mendukung parameter binding (SQLite >= 3.27) — path tidak
        # pernah digabung ke string SQL.
        conn.execute("VACUUM INTO ?", (str(backup_path),))
    except Exception:
        # Backup failure should not mask migration? But spec says backup before first tx.
        # If VACUUM fails, propagate — fail-loud (container should not start with uncertain backup).
        raise
    # Apply each pending delta in its own transaction. Delta wajib mengakhiri
    # dirinya dengan statement literal `PRAGMA user_version = N;` (ditulis
    # penulis migration — PRAGMA tidak mendukung parameter binding).
    for idx, sql in enumerate(pending, start=ver + 1):
        # D-24: modul migrasi inbox WA-Web (inbox_migration13/17/18/21/22) dihapus.
        # Delta itu hanya menambah tabel inbox SQLite yang sudah tidak dipakai
        # (Human Inbox kini stateless di Supabase), jadi cukup melompati versinya
        # tanpa membuat tabel — user_version tetap naik seperti migrasi normal.
        if idx in (13, 17, 18, 21, 22):
            with conn:
                conn.executescript(
                    f"-- D-24: legacy inbox schema {idx} removed\nPRAGMA user_version = {idx};"
                )
        elif idx in _ERASURE_DELTAS:
            _install_erasure_schema(conn, idx)
        else:
            with conn:
                conn.executescript(sql)
        applied = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if applied != idx and not (idx in _ERASURE_DELTAS and applied > idx):
            raise RuntimeError(
                f"migration delta {idx} wajib diakhiri PRAGMA user_version = {idx} "
                f"(user_version sekarang {applied})"
            )
    if len(MIGRATIONS) >= max(_ERASURE_DELTAS):
        _repair_erasure_schema(conn)


@contextlib.contextmanager
def _conn():
    """Boundary koneksi (C4/R4-05): adapter TIPIS ke implementasi kanonik
    `connections._conn(conn)`. Satu-satunya tugasnya: menyuplai koneksi dari
    `storage._connect` (global facade = titik intercept patch/barrier sejak
    lama) dan menutup koneksi miliknya — lifecycle koneksi hidup di SATU
    tempat (src/storage/connections.py), bukan salinan kedua."""
    c = _connect()
    try:
        with _c4conn._conn(c) as yielded:
            yield yielded
    finally:
        c.close()


@contextlib.contextmanager
def _ticket_write_txn():
    """BEGIN IMMEDIATE (Z01-REVIEW03) — adapter tipis ke implementasi kanonik
    `connections._ticket_write_txn(conn)` (R4-05: dulu body transaksi
    terduplikasi di dua modul; sekarang facade hanya menyuplai koneksi dari
    titik intercept `storage._connect` dan menutupnya — BEGIN IMMEDIATE/
    commit/rollback/close-pemilik milik connections)."""
    c = _connect()
    try:
        with _c4conn._ticket_write_txn(c) as yielded:
            yield yielded
    finally:
        c.close()


def init_db(bootstrap: bool = False) -> None:
    conn = _connect()
    kb_missing = False
    try:
        conn.executescript(SCHEMA)
        conn.executescript(TICKETS_SCHEMA)
        _ensure_tenant_id(conn)
        _migrate(conn)
        cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='kb_search'")
        if cur.fetchone() is None:
            kb_missing = True
            from src.storage.kb import _KB_SCHEMA_FTS, _KB_SCHEMA_LIKE

            if _FTS5_AVAILABLE:
                schema = _KB_SCHEMA_FTS.replace(
                    "CREATE VIRTUAL TABLE kb_search",
                    "CREATE VIRTUAL TABLE IF NOT EXISTS kb_search",
                )
            else:
                schema = _KB_SCHEMA_LIKE
                if "IF NOT EXISTS" not in schema:
                    schema = schema.replace(
                        "CREATE TABLE kb_search", "CREATE TABLE IF NOT EXISTS kb_search"
                    )
            conn.execute(schema)
        conn.commit()
    finally:
        conn.close()
    if bootstrap:
        _seed_resource_schedule_from_profiles()
        try:
            rebuild_kb_index()
        except (yaml.YAMLError, OSError) as e:
            log.warning("rebuild_kb_index skipped: %s", e)
        return
    if kb_missing:
        try:
            rebuild_kb_index()
        except (yaml.YAMLError, OSError) as e:
            log.warning("rebuild_kb_index skipped: %s", e)
    # B2B-P2: seed resource_schedule for fresh DB even without bootstrap
    # so tmp_db / first-run has slots without explicit bootstrap flag.
    try:
        conn2 = _connect()
        try:
            cur2 = conn2.execute("SELECT COUNT(*) FROM resource_schedule")
            if cur2.fetchone()[0] == 0:
                conn2.close()
                _seed_resource_schedule_from_profiles()
            else:
                conn2.close()
        except Exception:
            try:
                conn2.close()
            except Exception:
                pass
    except Exception:
        pass


def bootstrap_db() -> None:
    init_db(bootstrap=True)


# B2B-10 schedule — extracted to src/storage/schedule.py (re-export keeps compat)
# src/storage/schedule path kept for grep verification.
from src.storage.schedule import (  # noqa: F401
    _seed_resource_schedule_from_profiles,
    find_schedule,
    save_schedule,
    set_blackout,
)








def _shadow_tickets_enabled() -> bool:
    # ISSUE-02: shadow reservations/bookings→tickets DIMATIKAN permanen (arah
    # tulis tunggal voice→tickets + proyeksi read-only). Fungsi dipertahankan
    # agar flag env lama tak error bila masih di-set.
    return False


def save_reservation(call_id: str, **fields) -> int:
    """Simpan satu reservasi. Field `tanggal` disimpan APA ADANYA.

    Field yang dikenal: nama, tanggal, malam, pax, catatan.
    Mengembalikan id baris (auto-increment).

    ISSUE-02: save_reservation TAK LAGI menulis shadow ke `tickets` — arah
    tulis tunggal kini voice→tickets (capture_request) dan /api/reservations
    memproyeksikan tiket secara read-only. Shadow lama (reservations→tickets)
    justru menggandakan baris di /reservations (direct + proyeksi).
    """
    init_db()
    tenant_id = fields.pop("tenant_id", "default")
    nama = fields.get("nama")
    tanggal = fields.get("tanggal")  # APA ADANYA — string dari LLM.
    malam = fields.get("malam")
    pax = fields.get("pax")
    catatan = fields.get("catatan")
    conn = _connect()
    try:
        cur = conn.execute(
            """INSERT INTO reservations(call_id, created_at, nama, tanggal, malam, pax, catatan, tenant_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                call_id,
                datetime.now().isoformat(),
                nama,
                tanggal,
                malam,
                pax,
                catatan,
                tenant_id,
            ),
        )
        conn.commit()
        rid = int(cur.lastrowid or 0)
    finally:
        conn.close()
    return rid


def list_reservations(
    limit: int = 20,
    tanggal: str | None = None,
    nama: str | None = None,
    tenant_id: str | None = None,
    ticket_id: int | None = None,
    call_id: str | None = None,
) -> list[dict]:
    """Kembalikan list dict reservasi terbaru, masing-masing punya field
    nama/tanggal/pax terisi (atau None).

    Optional filters:
      tanggal: substring match (LIKE '%...%') pada kolom tanggal
      nama: substring match (LIKE '%...%') pada kolom nama
      tenant_id: when not None, filter by tenant_id

    ISSUE-02 (11 Okt 2026): voice menulis `tickets` via capture_request, bukan
    `reservations` (save_reservation hanya dipakai dashboard manual / legacy).
    Supaya permintaan panggilan tampil di /reservations, fungsi ini memproyeksikan
    tiket booking (kebutuhan/nama/tanggal/jam/pax/catatan di slots_json) sebagai
    baris reservasi — status ticket `open` = "menunggu konfirmasi staff", BUKAN
    booking final. Proyeksi read-only: tanpa insert ke `reservations`, tanpa
    duplikasi saat redelivery (satu tiket per call_id), tenant selalu difilter.
    """
    # LF-081: ticket_id / call_id = one request opened by deep link (Dashboard, Inbox,
    # command palette), also outside the newest-N list.
    single = ticket_id is not None or call_id is not None
    direct = [] if single else list(_list_reservations_direct(
        limit=limit, tanggal=tanggal, nama=nama, tenant_id=tenant_id))
    projected = list(_project_tickets_as_reservations(
        tanggal=tanggal, nama=nama, tenant_id=tenant_id, ticket_id=ticket_id, call_id=call_id))
    if tanggal:
        projected = [r for r in projected if tanggal.lower() in str(r.get("tanggal") or "").lower()]
    if nama:
        projected = [r for r in projected if nama.lower() in str(r.get("nama") or "").lower()]
    # Direct rows keep numeric ids; projected use ticket:<id> — no id collision.
    # Order: newest first by created_at string (ISO in both tables).
    merged = sorted(direct + projected,
                    key=lambda r: str(r.get("created_at") or ""), reverse=True)
    return merged[: max(0, int(limit))]


# ISSUE-02: pemetaan status tiket → status reservasi (satu arah, read-only).
# `open` = permintaan tercatat, menunggu konfirmasi staff — BUKAN booking final.
_TICKET_TO_RESERVATION_STATUS = {
    "open": "baru",
    "escalated": "baru",
    "confirmed": "confirmed",
    "completed": "done",
    "cancelled": "cancelled",
    "failed": "cancelled",
}


def _project_tickets_as_reservations(
    tanggal: str | None = None,
    nama: str | None = None,
    tenant_id: str | None = None,
    ticket_id: int | None = None,
    call_id: str | None = None,
) -> list[dict]:
    """Proyeksi tiket booking → baris reservasi (read-only, tanpa write).

    Idempotency: capture_request merge per call_id (satu tiket per panggilan),
    jadi redelivery/retry tak menambah baris. Isolasi tenant: tiket hanya
    dibaca bila tenant_id sama persis (tenant None = tanpa filter, pola lama).
    Tiket tanpa tanggal/jam/nama tidak diproyeksikan (tetap di /operations).
    Redelivery tak menambah baris karena capture_request merge per call_id.
    """
    where = "WHERE 1=1"
    args: list = []
    if tenant_id is not None:
        where += " AND tenant_id = ?"
        args.append(tenant_id)
    if ticket_id is not None:
        where += " AND id = ?"
        args.append(int(ticket_id))
    if call_id is not None:
        where += " AND call_id = ?"
        args.append(str(call_id))
    # ISSUE-02: the list shows booking tickets only (tanggal/jam/kebutuhan). A ticket
    # opened by id/call (Dashboard queue, Inbox) is shown whatever it holds — the
    # queue counts every open ticket and /reservations is the only console (LF-034).
    if ticket_id is None and call_id is None:
        where += (" AND (json_extract(slots_json, '$.tanggal') IS NOT NULL"
                  " OR json_extract(slots_json, '$.jam') IS NOT NULL"
                  " OR json_extract(slots_json, '$.kebutuhan') IS NOT NULL)")
    init_db()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, call_id, created_at, slots_json, status, tenant_id "
            f"FROM tickets {where} ORDER BY id DESC LIMIT 500",
            args,
        ).fetchall()
        # Asal permintaan dibuktikan baris `calls` tenant yang sama (ditulis
        # pipeline panggilan/relay, tidak bisa dibuat lewat API tiket) — bukan
        # sekadar call_id yang tercatat di tiket.
        call_ids = sorted({r["call_id"] for r in rows if r["call_id"]})
        known_calls: dict = {}
        for i in range(0, len(call_ids), 400):
            chunk = call_ids[i:i + 400]
            q = ("SELECT call_id, started_at, tenant_id FROM calls WHERE call_id IN (%s)"
                 % ",".join("?" * len(chunk)))
            for c in conn.execute(q, chunk).fetchall():
                known_calls[c["call_id"]] = dict(c)
    finally:
        conn.close()
    from src.ticket_wa import agent_tz, customer_name, normalize_time, resolve_request_date

    tz_label = agent_tz()[1]
    out: list[dict] = []
    for r in rows:
        try:
            slots = json.loads(r["slots_json"] or "{}")
        except (json.JSONDecodeError, TypeError):
            slots = {}
        if not isinstance(slots, dict):
            slots = {}
        nama_v = slots.get("nama") or slots.get("penelepon")
        tanggal_v = slots.get("tanggal")
        jam_v = slots.get("jam")
        # Tanggal/jam disimpan APA ADANYA dari ucapan ("Kamis, 15 Oktober 2026",
        # "Kamis depan", "18.00") — bukan DATE; "None" tak pernah dirender.
        if tanggal_v and jam_v:
            waktu = f"{tanggal_v} {jam_v}"
        else:
            waktu = tanggal_v or jam_v
        try:
            pax_v = slots.get("pax")
            pax_v = int(pax_v) if pax_v is not None and str(pax_v).strip() != "" else None
        except (TypeError, ValueError):
            pax_v = None
        when = resolve_request_date(tanggal_v, r["created_at"])
        call = known_calls.get(r["call_id"]) if r["call_id"] else None
        label = str(slots.get("penelepon") or "").strip()
        out.append({
            "id": f"ticket:{r['id']}",
            "ticket_id": int(r["id"]),
            "call_id": r["call_id"],
            "created_at": r["created_at"],
            "nama": nama_v,
            # Nama yang disebut pelanggan vs label layar panggilan WhatsApp
            # (relay NR-17 menyalin label ke `nama` bila kosong; '~' = nama profil).
            "customer_name": customer_name(slots) or None,
            "caller_label": label.lstrip("~").strip() or None,
            "tanggal": waktu,
            "date": when["date"],
            "date_said": when["said"],
            "date_basis": when["basis"],
            "time": normalize_time(jam_v),
            "time_said": str(jam_v).strip() if jam_v else None,
            "tz": tz_label,
            "malam": slots.get("malam"),
            "pax": pax_v,
            "catatan": str(slots["catatan"]).strip() if slots.get("catatan") else None,
            "kebutuhan": str(slots["kebutuhan"]).strip() if slots.get("kebutuhan") else None,
            "status": _TICKET_TO_RESERVATION_STATUS.get(
                str(r["status"] or ""), "baru"),
            "ticket_status": r["status"],
            "tenant_id": r["tenant_id"],
            "source": "ticket",
            # LF-125: chat tickets (call_id chat-…) are not unsynced calls.
            "origin": ("call" if call and call["tenant_id"] == r["tenant_id"]
                       else "chat" if str(r["call_id"] or "").startswith("chat-")
                       else "call_unlinked" if r["call_id"] else "manual"),
            "call_started_at": call["started_at"] if call and call["tenant_id"] == r["tenant_id"] else None,
        })
    return out


def _list_reservations_direct(
    limit: int = 20,
    tanggal: str | None = None,
    nama: str | None = None,
    tenant_id: str | None = None,
) -> list[dict]:
    sql = (
        "SELECT id, call_id, created_at, nama, tanggal, malam, pax, catatan, status, tenant_id "
        "FROM reservations"
    )
    clauses: list[str] = []
    args: list = []
    if tenant_id is not None:
        clauses.append("tenant_id = ?")
        args.append(tenant_id)
    if tanggal:
        clauses.append("tanggal LIKE ?")
        args.append(f"%{tanggal}%")
    if nama:
        clauses.append("nama LIKE ?")
        args.append(f"%{nama}%")
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    init_db()
    conn = _connect()
    try:
        cur = conn.execute(sql, args)
        return [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()


def update_reservation(id: int, **fields) -> dict:
    """Update reservasi by id. Allowed fields: nama, tanggal, malam, pax, catatan.
    Return updated row as dict. Raise ValueError jika id tidak ada atau field invalid.
    """
    allowed = {"nama", "tanggal", "malam", "pax", "catatan"}
    invalid = set(fields.keys()) - allowed
    if invalid:
        raise ValueError(f"invalid fields: {invalid}")
    if not fields:
        raise ValueError("fields kosong")
    set_clause = ", ".join(f"{k} = ?" for k in fields.keys())
    init_db()
    conn = _connect()
    try:
        cur = conn.execute(
            f"UPDATE reservations SET {set_clause} WHERE id = ?",
            (*fields.values(), id),
        )
        if cur.rowcount == 0:
            raise ValueError(f"id {id} tidak ditemukan")
        conn.commit()
        row = conn.execute(
            "SELECT id, call_id, created_at, nama, tanggal, malam, pax, catatan, status "
            "FROM reservations WHERE id = ?",
            (id,),
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


# ---------- B2B-06: bookings (engine generik, semua vertikal) -------------------


def save_booking(call_id: str, resource_type: str, slots: dict) -> int:
    """Simpan satu booking generik. `slots` dinamis per vertikal → slots_json."""
    init_db()
    conn = _connect()
    try:
        cur = conn.execute(
            """INSERT INTO bookings(call_id, created_at, resource_type, slots_json)
               VALUES (?, ?, ?, ?)""",
            (
                call_id,
                datetime.now().isoformat(),
                resource_type,
                json.dumps(slots or {}, ensure_ascii=False),
            ),
        )
        conn.commit()
        bid = int(cur.lastrowid or 0)
    finally:
        conn.close()
    if _shadow_tickets_enabled():
        try:
            insert_ticket(vertical=resource_type, call_id=call_id, slots_json=json.dumps(slots or {}, ensure_ascii=False))
        except Exception as e:
            log.warning("shadow insert_ticket from save_booking failed: %s", e)
    return bid


def find_bookings(
    nama: str | None = None,
    tanggal: str | None = None,
    resource_type: str | None = None,
    limit: int = 5,
) -> list[dict]:
    """Cari booking by nama/tanggal via json_extract pada slots_json + resource_type."""
    sql = "SELECT id, call_id, created_at, resource_type, slots_json, status FROM bookings"
    clauses: list[str] = []
    args: list = []
    if nama:
        clauses.append("json_extract(slots_json, '$.nama') = ?")
        args.append(nama)
    if tanggal:
        clauses.append("json_extract(slots_json, '$.tanggal') = ?")
        args.append(tanggal)
    if resource_type:
        clauses.append("resource_type = ?")
        args.append(resource_type)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    init_db()
    conn = _connect()
    try:
        cur = conn.execute(sql, args)
        rows = []
        for row in cur.fetchall():
            d = dict(row)
            try:
                d["slots"] = json.loads(d.pop("slots_json") or "{}")
            except json.JSONDecodeError:
                d["slots"] = {}
            rows.append(d)
        return rows
    finally:
        conn.close()


def update_booking(id: int, fields: dict) -> dict:
    """Merge `fields` ke slots_json booking by id. Return row terbaru.

    Raise ValueError jika id tidak ada atau fields kosong.
    """
    if not fields:
        raise ValueError("fields kosong")
    init_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT slots_json FROM bookings WHERE id = ?", (id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"id {id} tidak ditemukan")
        try:
            slots = json.loads(row["slots_json"] or "{}")
        except json.JSONDecodeError:
            slots = {}
        slots.update(fields)
        conn.execute(
            "UPDATE bookings SET slots_json = ? WHERE id = ?",
            (json.dumps(slots, ensure_ascii=False), id),
        )
        conn.commit()
        cur = conn.execute(
            "SELECT id, call_id, created_at, resource_type, slots_json, status "
            "FROM bookings WHERE id = ?",
            (id,),
        ).fetchone()
        d = dict(cur)
        d["slots"] = json.loads(d.pop("slots_json") or "{}")
        return d
    finally:
        conn.close()


# ---------- B2B-12: kb_search FTS5 — extracted to src/storage/kb.py -------------
# Re-export for compat: `from src.storage import search_kb` still works.
# src/storage/kb path kept for grep verification.
from src.storage.kb import (  # noqa: F401
    _cap_hits,
    _KB_SCHEMA_FTS,
    _KB_SCHEMA_LIKE,
    _raw_search_kb,
    index_kb_chunk,
    rebuild_kb_index,
    search_kb,
    search_kb_like,
)


# ---------- PR-1: tickets (engine generik, semua vertikal) ----------------------


def insert_ticket(vertical: str, call_id: str | None, slots_json: str,
                  status: str = "open", notes: str | None = None, tenant_id: str = "default",
                  escalation_reason: str | None = None, ai_summary: str | None = None) -> int:
    cols = ["vertical", "call_id", "slots_json", "status", "notes", "tenant_id"]
    vals: list = [vertical, call_id, slots_json, status, notes, tenant_id]
    try:
        with _conn() as c:
            have = {row[1] for row in c.execute("PRAGMA table_info(tickets)").fetchall()}
            if "escalation_reason" in have:
                cols += ["escalation_reason", "ai_summary"]
                vals += [escalation_reason, ai_summary]
            cur = c.execute(
                f"INSERT INTO tickets ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                vals,
            )
            c.commit()
            return cur.lastrowid
    except Exception:
        with _conn() as c:
            cur = c.execute(
                "INSERT INTO tickets (vertical, call_id, slots_json, status, notes, tenant_id) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (vertical, call_id, slots_json, status, notes, tenant_id),
            )
            c.commit()
            return cur.lastrowid


def upsert_call_ticket(tenant_id: str, call_id: str, vertical: str, slots_json: str,
                       status: str, notes: str | None, escalation_reason: str | None = None,
                       ai_summary: str | None = None) -> int:
    """NR-17: satu tiket per (tenant, panggilan) — relay dari container tenant.

    Z01-REVIEW03: satu transaksi tulis (relay pertama bersamaan = satu baris) dan
    baris yang sudah final staf (bukan open/escalated) tidak ditimpa relay
    container yang terlambat — id lama dikembalikan, data staf tetap."""
    ticket_id, _, _ = upsert_call_ticket_with_snapshot(
        tenant_id, call_id, vertical, slots_json, status, notes, escalation_reason, ai_summary)
    return ticket_id


def _same_json(left: str, right: str) -> bool:
    try:
        return (json.dumps(json.loads(left), sort_keys=True, ensure_ascii=False, separators=(',', ':'))
                == json.dumps(json.loads(right), sort_keys=True, ensure_ascii=False, separators=(',', ':')))
    except (ValueError, TypeError):
        return left == right


def upsert_call_ticket_with_snapshot(tenant_id: str, call_id: str, vertical: str, slots_json: str,
                                     status: str, notes: str | None, escalation_reason: str | None = None,
                                     ai_summary: str | None = None) -> tuple[int, bool, dict]:
    """Return (id, semantic change, stored snapshot) from one write transaction.

    Late relay updates cannot overwrite staff-finalized tickets or reverse an
    escalation. Duplicates preserve updated_at and do not emit change events.
    """
    columns = ("id, vertical, call_id, created_at, updated_at, slots_json, status, notes, "
               "tenant_id, escalation_reason, ai_summary")
    with _ticket_write_txn() as c:
        _require_live_ticket_source(c, tenant_id, call_id, 'primary')
        rows = c.execute(
            f"SELECT {columns} FROM tickets WHERE tenant_id=? AND call_id=? ORDER BY id DESC LIMIT 2",
            (tenant_id, call_id),
        ).fetchall()
        if len(rows) > 1:
            raise ValueError("ambiguous call ticket")
        row = rows[0] if rows else None
        if row:
            # A late pre-escalation snapshot must not discard the handoff's
            # detail or reverse its status. No ordering proof exists here.
            if row['status'] == 'escalated' and status == 'open':
                return int(row['id']), False, dict(row)
            if str(row["status"] or "open") in ("open", "escalated"):
                next_status = 'escalated' if row['status'] == 'escalated' else status
                next_reason = row['escalation_reason'] if escalation_reason is None else escalation_reason
                next_summary = row['ai_summary'] if ai_summary is None else ai_summary
                same_slots = _same_json(row['slots_json'], slots_json)
                changed = (row['vertical'] != vertical or not same_slots
                           or (row['status'] or 'open') != next_status or row['notes'] != notes
                           or row['escalation_reason'] != next_reason or row['ai_summary'] != next_summary)
                if changed:
                    c.execute(
                        "UPDATE tickets SET vertical=?, slots_json=?, status=?, notes=?, "
                        "escalation_reason=?, ai_summary=?, updated_at=CURRENT_TIMESTAMP WHERE id=? AND tenant_id=?",
                        (vertical, row['slots_json'] if same_slots else slots_json, next_status, notes,
                         next_reason, next_summary, row['id'], tenant_id),
                    )
                    current = c.execute(f"SELECT {columns} FROM tickets WHERE id=? AND tenant_id=?",
                                        (row['id'], tenant_id)).fetchone()
                    return int(row['id']), True, dict(current)
            return int(row["id"]), False, dict(row)
        cur = c.execute(
            "INSERT INTO tickets (vertical, call_id, slots_json, status, notes, tenant_id, escalation_reason, ai_summary) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (vertical, call_id, slots_json, status, notes, tenant_id, escalation_reason, ai_summary),
        )
        current = c.execute(f"SELECT {columns} FROM tickets WHERE id=? AND tenant_id=?",
                            (cur.lastrowid, tenant_id)).fetchone()
        return int(cur.lastrowid), True, dict(current)


def escalate_call_ticket(ticket_id: int, tenant_id: str, call_id: str, reason: str,
                         summary: str | None) -> bool:
    """Z01-REVIEW03: eskalasi atomik hanya atas tiket (tenant, call) yang belum
    final staf; rowcount 0 (final/terhapus) bukan sukses."""
    with _conn() as c:
        have = {r[1] for r in c.execute("PRAGMA table_info(tickets)").fetchall()}
        sets, params = "status='escalated', updated_at=CURRENT_TIMESTAMP", []
        if "escalation_reason" in have:
            sets += ", escalation_reason=?, ai_summary=COALESCE(?, ai_summary)"
            params += [reason, summary]
        cur = c.execute(
            f"UPDATE tickets SET {sets} WHERE id=? AND tenant_id=? AND call_id=? "
            "AND COALESCE(status, 'open') IN ('open', 'escalated')",
            params + [ticket_id, tenant_id, call_id],
        )
        c.commit()
    return cur.rowcount == 1


def insert_call_ticket_if_absent(tenant_id: str, call_id: str, vertical: str, slots_json: str,
                                 status: str = "open", notes: str | None = None,
                                 escalation_reason: str | None = None,
                                 ai_summary: str | None = None) -> tuple[int, bool]:
    """Z01-REVIEW03: tiket PERTAMA (tenant, call) dibuat atomik — dua capture
    pertama bersamaan tidak menghasilkan dua baris (tanpa unique index/migrasi).
    (id, True) = dibuat; (id baris yang sudah ada, False) = pemanggil merge."""
    with _ticket_write_txn() as c:
        _require_live_ticket_source(c, tenant_id, call_id, 'primary')
        rows = c.execute(
            "SELECT id FROM tickets WHERE tenant_id=? AND call_id=? ORDER BY id DESC LIMIT 2",
            (tenant_id, call_id),
        ).fetchall()
        if len(rows) > 1:
            raise ValueError("ambiguous call ticket")
        row = rows[0] if rows else None
        if row:
            return int(row["id"]), False
        cols = ["vertical", "call_id", "slots_json", "status", "notes", "tenant_id"]
        vals: list = [vertical, call_id, slots_json, status, notes, tenant_id]
        if escalation_reason is not None or ai_summary is not None:
            have = {r[1] for r in c.execute("PRAGMA table_info(tickets)").fetchall()}
            if "escalation_reason" in have:
                cols += ["escalation_reason", "ai_summary"]
                vals += [escalation_reason, ai_summary]
        cur = c.execute(
            f"INSERT INTO tickets ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals,
        )
        from src.telemetry import queue_ticket_in_transaction
        queue_ticket_in_transaction(c, tenant_id, {'call_id': call_id, 'vertical': vertical,
            'slots': json.loads(slots_json), 'status': status, 'notes': notes,
            'escalation_reason': escalation_reason, 'ai_summary': ai_summary})
        return int(cur.lastrowid), True


def create_followup_ticket(tenant_id: str, call_id: str, event_id: str,
                           vertical: str, slots_json: str) -> int:
    """Persist an identified new request after staff finalized the prior ticket.

    The caller must supply a stable event identity and evidence of a new request.
    This primitive does not classify speech or deliver the ticket to a host.
    """
    ticket_id, _, _ = create_followup_ticket_with_snapshot(tenant_id, call_id, event_id, vertical, slots_json)
    return ticket_id


def create_followup_ticket_with_snapshot(tenant_id: str, call_id: str, event_id: str,
                                         vertical: str, slots_json: str) -> tuple[int, bool, dict]:
    """Store an identified follow-up and return its committed snapshot atomically."""
    if not all(isinstance(v, str) and v.strip() for v in
               (tenant_id, call_id, event_id, vertical, slots_json)):
        raise ValueError("missing followup identity or content")
    if len(event_id) > 160:
        raise ValueError("event identity too long")
    def unique_object(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("duplicate followup field")
            obj[key] = value
        return obj

    # Retry encoding (whitespace/key order) is not a new source event. Validate
    # at the storage boundary too: workers need not enter through HTTP.
    if len(slots_json) > 25000:
        raise ValueError("followup payload too long")
    slots = json.loads(slots_json, object_pairs_hook=unique_object)
    if (not isinstance(slots, dict) or len(slots) > 20
            or not isinstance(slots.get('kebutuhan'), str) or not slots['kebutuhan'].strip()
            or any(len(k) > 40 or len(str(v)) > 1000 for k, v in slots.items())):
        raise ValueError("invalid followup content")
    canonical = json.dumps(slots, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    digest = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    legacy_digest = "sha256:" + hashlib.sha256(slots_json.encode("utf-8")).hexdigest()
    event_key = "sha256:" + hashlib.sha256(event_id.encode("utf-8")).hexdigest()
    with _ticket_write_txn() as c:
        _require_live_ticket_source(c, tenant_id, call_id, 'event:' + event_key)
        matches = c.execute(
            "SELECT event_id, ticket_id, vertical, slots_json FROM call_followup_events "
            "WHERE tenant_id=? AND call_id=? AND event_id IN (?, ?)",
            (tenant_id, call_id, event_key, event_id),
        ).fetchall()
        if len(matches) > 1:
            raise ValueError("ambiguous followup event")
        prior = matches[0] if matches else None
        if prior:
            # Older local development databases may still contain the raw
            # payload; accept it once and remove that duplicate copy.
            if prior['vertical'] != vertical or not (
                    prior['slots_json'] in (digest, legacy_digest)
                    or _same_json(prior['slots_json'], canonical)):
                raise ValueError("followup event identity conflict")
            stored = c.execute("SELECT * FROM tickets WHERE id=? AND tenant_id=? AND call_id=?",
                               (prior['ticket_id'], tenant_id, call_id)).fetchone()
            if not stored:
                raise ValueError("followup ticket missing")
            if prior['slots_json'] != digest:
                c.execute("UPDATE call_followup_events SET slots_json=? WHERE tenant_id=? AND call_id=? AND event_id=?",
                          (digest, tenant_id, call_id, prior['event_id']))
            return int(prior['ticket_id']), False, dict(stored)
        finalized = c.execute("SELECT 1 FROM tickets WHERE tenant_id=? AND call_id=? "
                              "AND COALESCE(status, 'open') NOT IN ('open', 'escalated') LIMIT 1",
                              (tenant_id, call_id)).fetchone()
        deleted_prior = c.execute('SELECT 1 FROM ticket_request_tombstones WHERE tenant_id=? AND call_hash=?',
            (tenant_id, ticket_request_hashes(tenant_id, call_id, 'primary')[0])).fetchone()
        if not finalized and not deleted_prior:
            raise ValueError("previous ticket not final")
        cur = c.execute("INSERT INTO tickets (tenant_id, call_id, vertical, slots_json, status) "
                        "VALUES (?, ?, ?, ?, 'open')", (tenant_id, call_id, vertical, slots_json))
        from src.telemetry import queue_ticket_in_transaction
        queue_ticket_in_transaction(c, tenant_id, {'call_id': call_id, 'vertical': vertical,
            'status': 'open', 'slots': slots, 'followup_event_id': event_id})
        ticket_id = int(cur.lastrowid)
        c.execute("INSERT INTO call_followup_events "
                  "(tenant_id, call_id, event_id, vertical, slots_json, ticket_id, created_at) "
                  "VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
                  (tenant_id, call_id, event_key, vertical, digest, ticket_id))
        stored = c.execute("SELECT * FROM tickets WHERE id=? AND tenant_id=?", (ticket_id, tenant_id)).fetchone()
        return ticket_id, True, dict(stored)


def get_ticket_by_id(ticket_id: int) -> dict | None:
    with _conn() as c:
        try:
            row = c.execute(
                "SELECT id, vertical, call_id, created_at, updated_at, "
                "slots_json, status, notes, tenant_id, escalation_reason, ai_summary "
                "FROM tickets WHERE id = ?",
                (ticket_id,),
            ).fetchone()
        except Exception:
            row = c.execute(
                "SELECT id, vertical, call_id, created_at, updated_at, "
                "slots_json, status, notes, tenant_id FROM tickets WHERE id = ?",
                (ticket_id,),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["escalation_reason"] = None
            d["ai_summary"] = None
            return d
    if not row:
        return None
    return dict(row)


def find_tickets(vertical: str | None = None, filters: dict | None = None,
                 limit: int = 5, tenant_id: str | None = None) -> list[dict]:
    try:
        with _conn() as _c:
            _have = {row[1] for row in _c.execute("PRAGMA table_info(tickets)").fetchall()}
    except Exception:
        _have = set()
    _extra = ", escalation_reason, ai_summary" if {"escalation_reason", "ai_summary"} <= _have else ""
    sql = ("SELECT id, vertical, call_id, created_at, updated_at, " +
           f"slots_json, status, notes, tenant_id{_extra} FROM tickets WHERE 1=1")
    params: list = []
    if tenant_id is not None:
        sql += " AND tenant_id = ?"
        params.append(tenant_id)
    if vertical:
        sql += " AND vertical = ?"
        params.append(vertical)
    if filters:
        for key, value in filters.items():
            if value is None or value == "":
                continue
            sql += " AND CAST(json_extract(slots_json, ?) AS TEXT) = CAST(? AS TEXT)"
            params.append(f"$.{key}")
            params.append(str(value))
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    with _conn() as c:
        rows = c.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def update_ticket(ticket_id: int, slots_json: str | None = None,
                  status: str | None = None, notes: str | None = None,
                  escalation_reason: str | None = None, ai_summary: str | None = None,
                  _set_handoff_null: bool = False, tenant_id: str | None = None) -> bool:
    sets: list[str] = []
    params: list = []
    if slots_json is not None:
        sets.append("slots_json = ?")
        params.append(slots_json)
    if status is not None:
        sets.append("status = ?")
        params.append(status)
    if notes is not None:
        sets.append("notes = ?")
        params.append(notes)
    if escalation_reason is not None or _set_handoff_null:
        sets.append("escalation_reason = ?")
        params.append(escalation_reason)
    if ai_summary is not None or _set_handoff_null:
        sets.append("ai_summary = ?")
        params.append(ai_summary)
    if not sets:
        return False
    sets.append("updated_at = CURRENT_TIMESTAMP")
    values = list(params)
    params.append(ticket_id)
    where = "id = ?"
    if tenant_id is not None:
        where += " AND tenant_id = ?"
        params.append(tenant_id)
    sql = f"UPDATE tickets SET {', '.join(sets)} WHERE {where}"
    with _conn() as c:
        try:
            cur = c.execute(sql, params)
        except Exception:
            # DB lama tanpa kolom handoff (kontrak backward-compat NFX-12):
            # ulangi tanpa kolom baru bila pemanggil memintanya.
            if "escalation_reason" not in sql and "ai_summary" not in sql:
                raise
            sets2 = [s for s in sets if not s.startswith(("escalation_reason", "ai_summary"))]
            params2 = [p for s, p in zip(sets, values) if not s.startswith(("escalation_reason", "ai_summary"))]
            if not sets2 or len(sets2) == len(sets):
                raise
            sql2 = f"UPDATE tickets SET {', '.join(sets2)} WHERE {where}"
            cur = c.execute(sql2, params2 + [ticket_id] + ([tenant_id] if tenant_id is not None else []))
        c.commit()
    return cur.rowcount > 0






# D4/C4: domain CALLS pindah ke src/storage/calls.py — re-export compat.
from src.storage.calls import (  # noqa: F401 — pemanggil lama `from src.storage import ...`
    analytics_summary,
    end_call,
    get_call,
    list_calls,
    list_calls_page,
    start_call,
    upsert_call_record,
)

DEMO_WIB = timezone(timedelta(hours=7))  # Asia/Jakarta, tanpa DST

_DEMO_STATUSES = ("active", "ended", "error")
_DEMO_CTX_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,63}$")
_DEMO_DEVICES = ("desktop", "mobile", "tablet", "unknown")


def has_reservation(call_id: str, tenant_id: str | None = None) -> bool:
    """True bila ada reservasi yang berasal dari call ini (INT-06).

    ISSUE-02: voice menulis `tickets`, jadi tiket booking untuk call ini juga
    dihitung — konsisten dengan list_reservations() yang memproyeksikan tiket.
    """
    with _conn() as c:
        if tenant_id is None:
            owner = c.execute('SELECT tenant_id FROM calls WHERE call_id=?', (call_id,)).fetchone()
            if owner is None or not owner['tenant_id']:
                return False
            tenant_id = owner['tenant_id']
        row = c.execute(
            "SELECT 1 FROM reservations WHERE call_id=? AND tenant_id=? LIMIT 1", (call_id, tenant_id)
        ).fetchone()
        if row is not None:
            return True
        row = c.execute(
            "SELECT 1 FROM tickets WHERE call_id=? AND tenant_id=? LIMIT 1", (call_id, tenant_id)
        ).fetchone()
    return row is not None




def _demo_now() -> datetime:
    return datetime.now(DEMO_WIB)


def _now_iso() -> str:
    return datetime.now().isoformat()


def demo_period_days(days: int = 7) -> tuple[str, str, int]:
    """Periode kalender WIB jujur: (start_date, end_date, days).

    start/end = tanggal WIB hari ini dan (days-1) hari sebelumnya, inklusif.
    days dinormalisasi ke 7|30 (kontrak UI-A14); start/end dipakai IDENTIK
    oleh summary/count/chart/table/sessions/CSV.
    """
    d = 30 if int(days) == 30 else 7
    today = _demo_now().date()
    start = today - timedelta(days=d - 1)
    return start.isoformat(), today.isoformat(), d


def _demo_range_where(
    col: str,
    start_date: str,
    end_date: str,
    status: str | None = None,
    ctx: str | None = None,
    device: str | None = None,
) -> tuple[str, list]:
    """SATU predicate periode+filter untuk semua query traffic demo.

    start_date/end_date = WIB YYYY-MM-DD inklusif, dibandingkan sebagai
    prefix ISO `YYYY-MM-DD` pada kolom `started_at`/`ts` (kedua kolom
    ditulis `_now_iso()` lokal; prefix tanggal kalender stabil tanpa
    konversi zona per-baris).
    """
    where = [f"substr({col}, 1, 10) >= ?", f"substr({col}, 1, 10) <= ?"]
    params: list = [start_date, end_date]
    if status:
        where.append("status = ?")
        params.append(status)
    if ctx:
        where.append("context = ?")
        params.append(ctx)
    if device:
        where.append("device_class = ?")
        params.append(device)
    return " AND ".join(where), params


def _demo_day_bounds_wib(day_iso: str) -> tuple[str, str]:
    """Batas [start, end) hari kalender WIB sebagai ISO lokal pembanding string.

    `_now_iso()` menulis `datetime.now()` NAIF lokal (tanpa offset); pada host
    UTC+7 (VPS Jakarta) nilainya == waktu WIB. Batas dibangun naif juga —
    perbandingan string vs nilai tersimpan konsisten pada host WIB, dan test
    membuktikan eksklusivitas tengah-malam (23:59:59.999999 < 00:00 besok).
    """
    y, m, d = (int(p) for p in day_iso.split("-"))
    start = datetime(y, m, d, 0, 0, 0)
    end = start + timedelta(days=1)
    return start.isoformat(), end.isoformat()


def _valid_demo_date(v: str | None) -> str | None:
    v = (v or "").strip()
    if not v:
        return None
    try:
        datetime.strptime(v, "%Y-%m-%d")
    except ValueError:
        return None
    return v


def _valid_demo_status(v: str | None) -> str | None:
    v = (v or "").strip()
    return v if v in _DEMO_STATUSES else None


def _valid_demo_ctx(v: str | None) -> str | None:
    v = (v or "").strip()
    if not v or len(v) > 64:
        return None
    return v if _DEMO_CTX_RE.match(v) else None


def _valid_demo_device(v: str | None) -> str | None:
    v = (v or "").strip().lower()
    return v if v in _DEMO_DEVICES else None


def _sql_like_esc_demo(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _valid_demo_q(v: str | None) -> str | None:
    """Search jujur: LIKE-escape atas teks yang server BENAR simpan.

    Sumber: kolom `demo_events.detail` JSON (cap 2000; turn text cap 500 via
    `demo_tracking._clean` di penulis). BUKAN transkrip utuh/audio (tidak ada
    sumbernya). Tabel `demo_tracking` TIDAK ADA di skema — JANGAN query.
    """
    v = (v or "").strip()
    if not v:
        return None
    return v[:100]


def start_demo_session(
    context: str | None = None,
    locale: str | None = None,
    device_class: str | None = None,
    ip_hash: str | None = None,
    user_agent_hash: str | None = None,
    session_key: str | None = None,
) -> str:
    """Buka sesi demo baru; return id (uuid4 hex)."""
    sid = uuid.uuid4().hex
    with _conn() as c:
        c.execute(
            "INSERT INTO demo_sessions (id, started_at, context, locale, device_class, "
            "ip_hash, user_agent_hash, status, session_key) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)",
            (sid, datetime.now(timezone.utc).isoformat(), context, locale, device_class, ip_hash, user_agent_hash, session_key),
        )
        c.commit()
    return sid


def end_demo_session(
    session_id: str | None,
    duration_sec: float | None = None,
    turns: int | None = None,
    status: str = "ended",
    ended_at: str | None = None,
) -> None:
    """Tutup sesi demo. Defensif: session_id None → no-op."""
    if not session_id:
        return
    with _conn() as c:
        row = c.execute('SELECT ended_at FROM demo_sessions WHERE id=?', (session_id,)).fetchone()
        if row and row[0] is not None:
            return
        ended_at = ended_at or datetime.now(timezone.utc).isoformat()
        c.execute(
            "UPDATE demo_sessions SET ended_at = ?, duration_sec = COALESCE(?, duration_sec), "
            "turn_count = COALESCE(?, turn_count), status = ? WHERE id = ?",
            (ended_at, duration_sec, turns, status, session_id),
        )
        c.execute(
            "INSERT INTO demo_events (session_id, ts, event_type, detail) VALUES (?, ?, ?, ?)",
            (session_id, ended_at, "ended", json.dumps({"duration_sec": duration_sec, "status": status})),
        )
        c.commit()


def add_demo_event(
    session_id: str | None,
    event_type: str,
    detail: dict | None = None,
    turn_index: int | None = None,
    session_key: str | None = None,
) -> None:
    """Catat satu event demo. detail dict → JSON (dipotong >2000 char)."""
    if not event_type:
        return
    payload = None
    if detail is not None:
        try:
            payload = json.dumps(detail, ensure_ascii=False, default=str)
        except Exception:
            payload = json.dumps({"_": str(detail)[:500]}, ensure_ascii=False)
        if len(payload) > 2000:
            payload = payload[:2000]
    with _conn() as c:
        c.execute(
            "INSERT INTO demo_events (session_id, session_key, ts, event_type, detail, turn_index) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, session_key, datetime.now(timezone.utc).isoformat(), event_type, payload, turn_index),
        )
        c.commit()


def bump_demo_turn(session_id: str | None, n: int = 1) -> None:
    if not session_id:
        return
    with _conn() as c:
        c.execute("UPDATE demo_sessions SET turn_count = turn_count + ? WHERE id = ?", (n, session_id))
        c.commit()


def add_demo_page_view(
    path: str,
    referrer_host: str | None = None,
    utm_source: str | None = None,
    utm_medium: str | None = None,
    utm_campaign: str | None = None,
    device_class: str | None = None,
    session_key: str | None = None,
    ip_hash: str | None = None,
) -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO demo_page_views (ts, path, referrer_host, utm_source, utm_medium, "
            "utm_campaign, device_class, session_key, ip_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (_now_iso(), path, referrer_host, utm_source, utm_medium, utm_campaign,
             device_class, session_key, ip_hash),
        )
        c.commit()


def list_demo_sessions(
    limit: int = 50,
    offset: int = 0,
    date_from: str | None = None,
    date_to: str | None = None,
    status: str | None = None,
    days: int | None = None,
    ctx: str | None = None,
    device: str | None = None,
    q: str | None = None,
) -> dict:
    """Daftar sesi demo terbaru + total — SATU predicate dengan summary/count/CSV.

    Tanpa `days/date_from/date_to` eksplisit: default periode kalender WIB
    (demo_period_days(7)) agar list selaras summary. `days` (7|30) diutamakan
    bila `date_from/date_to` kosong. Filter tak-valid → None (diabaikan),
    pola sama seperti UI-A07 `_parse_*` (defensif, bukan 422).
    `q` = LIKE-escape atas event detail JSON (turn text cap 500 di penulis).
    """
    df = _valid_demo_date(date_from)
    dt = _valid_demo_date(date_to)
    if not df and not dt and days is not None:
        df, dt, _ = demo_period_days(days)
    elif not df and not dt:
        df, dt, _ = demo_period_days(7)
    st = _valid_demo_status(status)
    cx = _valid_demo_ctx(ctx)
    dv = _valid_demo_device(device)
    qq = _valid_demo_q(q)
    where, params = [], []
    if df:
        where.append("substr(started_at, 1, 10) >= ?")
        params.append(df)
    if dt:
        where.append("substr(started_at, 1, 10) <= ?")
        params.append(dt)
    if st:
        where.append("status = ?")
        params.append(st)
    if cx:
        where.append("context = ?")
        params.append(cx)
    if dv:
        where.append("device_class = ?")
        params.append(dv)
    if qq:
        like = f"%{_sql_like_esc_demo(qq)}%"
        where.append(
            "(id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\') "
            "OR id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\'))"
        )
        params.extend([like, like])
    wsql = (" WHERE " + " AND ".join(where)) if where else ""
    lim = max(1, min(int(limit), 200))
    off = max(0, int(offset))
    with _conn() as c:
        total = c.execute(f"SELECT COUNT(*) FROM demo_sessions{wsql}", params).fetchone()[0]
        rows = c.execute(
            f"SELECT * FROM demo_sessions{wsql} ORDER BY started_at DESC LIMIT ? OFFSET ?",
            (*params, lim, off),
        ).fetchall()
    return {"rows": [dict(r) for r in rows], "total": int(total)}


def demo_session_detail(session_id: str) -> dict:
    with _conn() as c:
        srow = c.execute("SELECT * FROM demo_sessions WHERE id = ?", (session_id,)).fetchone()
        erows = c.execute(
            "SELECT * FROM demo_events WHERE session_id = ? ORDER BY id ASC", (session_id,)
        ).fetchall()
    return {"session": dict(srow) if srow else None, "events": [dict(r) for r in erows]}


def demo_traffic_summary(
    days: int = 7,
    status: str | None = None,
    ctx: str | None = None,
    device: str | None = None,
    q: str | None = None,
) -> dict:
    """Ringkasan traffic demo untuk admin: sesi, funnel kunjungan→demo, rasio.

    Periode = kalender WIB via demo_period_days (SATU cutoff dengan
    count/chart/table/sessions/CSV). `funnel.pct_demo` = demo_started /
    pv_sessions × 100 — denominator = DISTINCT pageview session_keys,
    BUKAN konversi signup; dapat >100%, label jujur di UI ("rasio percobaan
    demo"). Sesi memakai predicate penuh (status/ctx/device/q); pageview
    memakai periode saja (status tidak berlaku utk kunjungan — dijelaskan).
    """
    start_date, end_date, d = demo_period_days(days)
    st = _valid_demo_status(status)
    cx = _valid_demo_ctx(ctx)
    dv = _valid_demo_device(device)
    qq = _valid_demo_q(q)
    sw, sp = _demo_range_where("started_at", start_date, end_date, st, cx, dv)
    extra, xp = "", []
    if qq:
        like = f"%{_sql_like_esc_demo(qq)}%"
        extra = (
            " AND (id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\') "
            "OR id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\'))"
        )
        xp = [like, like]
    swhere = f" WHERE {sw}{extra}" if sw or extra else ""
    sparams = [*sp, *xp]
    pw, pp = _demo_range_where("ts", start_date, end_date)
    pwhere = f" WHERE {pw}" if pw else ""
    with _conn() as c:
        q1 = lambda sql, *a: c.execute(sql, a).fetchone()[0]  # noqa: E731
        total = q1(f"SELECT COUNT(*) FROM demo_sessions{swhere}", *sparams)
        completed = q1(f"SELECT COUNT(*) FROM demo_sessions{swhere} AND status='ended'"
                       if swhere else "SELECT COUNT(*) FROM demo_sessions WHERE status='ended'", *sparams)
        active = q1(f"SELECT COUNT(*) FROM demo_sessions{swhere} AND status='active'"
                    if swhere else "SELECT COUNT(*) FROM demo_sessions WHERE status='active'", *sparams)
        errors = q1(f"SELECT COUNT(*) FROM demo_sessions{swhere} AND status='error'"
                    if swhere else "SELECT COUNT(*) FROM demo_sessions WHERE status='error'", *sparams)
        avg_turns = q1(f"SELECT COALESCE(AVG(turn_count),0) FROM demo_sessions{swhere}" if swhere
                       else "SELECT COALESCE(AVG(turn_count),0) FROM demo_sessions", *sparams)
        avg_duration = q1(
            f"SELECT COALESCE(AVG(duration_sec),0) FROM demo_sessions{swhere} "
            f"{'AND' if swhere else 'WHERE'} duration_sec IS NOT NULL", *sparams)
        pv_total = q1(f"SELECT COUNT(*) FROM demo_page_views{pwhere}", *pp)
        pv_sess = q1(f"SELECT COUNT(DISTINCT session_key) FROM demo_page_views{pwhere} "
                     f"{'AND' if pwhere else 'WHERE'} session_key IS NOT NULL", *pp)
        demo_30s = q1(
            f"SELECT COUNT(*) FROM demo_sessions{swhere} {'AND' if swhere else 'WHERE'} duration_sec >= 30",
            *sparams)
        by_context = {r[0] or "(tanpa konteks)": r[1] for r in c.execute(
            f"SELECT context, COUNT(*) FROM demo_sessions{swhere} GROUP BY context", sparams)}
        by_device = {r[0] or "unknown": r[1] for r in c.execute(
            f"SELECT device_class, COUNT(*) FROM demo_sessions{swhere} GROUP BY device_class", sparams)}
    pct = round(100.0 * total / pv_sess, 1) if pv_sess else 0.0
    return {
        "days": d,
        "start_date": start_date,
        "end_date": end_date,
        "total_sessions": int(total),
        "completed": int(completed),
        "active": int(active),
        "errors": int(errors),
        "avg_turns": round(float(avg_turns), 1),
        "avg_duration": round(float(avg_duration), 1),
        "by_context": by_context,
        "by_device": by_device,
        "funnel": {
            "pv_total": int(pv_total),
            "pv_sessions": int(pv_sess),
            "demo_started": int(total),
            "demo_30s": int(demo_30s),
            "pct_demo": pct,
        },
    }


def demo_top_pages(days: int = 7, limit: int = 10) -> list[dict]:
    """Halaman teratas periode WIB. NULL referrer/UTM dihitung unik terpisah (NULL AS group)
    — jangan campur dengan string '' agar 'tanpa referrer' tidak jadi satu
    bucket sama dengan referrer kosong dari client lain."""
    start_date, end_date, _ = demo_period_days(days)
    pw, pp = _demo_range_where("ts", start_date, end_date)
    pwhere = f" WHERE {pw}" if pw else ""
    with _conn() as c:
        rows = c.execute(
            f"SELECT path, COUNT(*) AS views, COUNT(DISTINCT COALESCE(session_key, 'anon-' || id)) AS uniques "
            f"FROM demo_page_views{pwhere} "
            f"GROUP BY path ORDER BY views DESC LIMIT ?",
            (*pp, int(limit)),
        ).fetchall()
    return [dict(r) for r in rows]


def demo_funnel_daily(
    days: int = 7,
    status: str | None = None,
    ctx: str | None = None,
    device: str | None = None,
    q: str | None = None,
) -> list[dict]:
    """Deret harian periode WIB — SEMUA hari tercakup (zero-days = 0, bukan hilang).

    Sesi memakai predicate penuh; page_views memakai periode saja (kunjungan
    tak punya status/konteks/perangkat yang sebanding — dijelaskan di UI-A15).
    """
    start_date, end_date, d = demo_period_days(days)
    st = _valid_demo_status(status)
    cx = _valid_demo_ctx(ctx)
    dv = _valid_demo_device(device)
    qq = _valid_demo_q(q)
    sw, sp = _demo_range_where("started_at", start_date, end_date, st, cx, dv)
    extra, xp = "", []
    if qq:
        like = f"%{_sql_like_esc_demo(qq)}%"
        extra = (
            " AND (id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\') "
            "OR id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\'))"
        )
        xp = [like, like]
    swhere = f" WHERE {sw}{extra}" if sw or extra else ""
    sparams = [*sp, *xp]
    pw, pp = _demo_range_where("ts", start_date, end_date)
    pwhere = f" WHERE {pw}" if pw else ""
    with _conn() as c:
        pv = {r[0]: r[1] for r in c.execute(
            f"SELECT substr(ts, 1, 10) AS d, COUNT(*) FROM demo_page_views{pwhere} GROUP BY d", pp)}
        ds = {r[0]: r[1] for r in c.execute(
            f"SELECT substr(started_at, 1, 10) AS d, COUNT(*) FROM demo_sessions{swhere} GROUP BY d", sparams)}
        dn = {r[0]: r[1] for r in c.execute(
            f"SELECT substr(started_at, 1, 10) AS d, COUNT(*) FROM demo_sessions{swhere} "
            f"{'AND' if swhere else 'WHERE'} status='ended' GROUP BY d", sparams)}
    y, m, day = (int(p) for p in start_date.split("-"))
    base = datetime(y, m, day).date()
    out = []
    for i in range(d):
        dt = (base + timedelta(days=i)).isoformat()
        out.append({"date": dt, "page_views": pv.get(dt, 0),
                    "demo_started": ds.get(dt, 0), "completed": dn.get(dt, 0)})
    return out


_DEMO_EXPORT_MAX = 10000


def demo_export_rows(
    days: int = 7,
    date_from: str | None = None,
    date_to: str | None = None,
    status: str | None = None,
    ctx: str | None = None,
    device: str | None = None,
    q: str | None = None,
    limit: int = _DEMO_EXPORT_MAX,
) -> dict:
    """Baris CSV sesi demo — predicate SAMA dengan list/count (jujur, bukan 10k terbaru).

    Cap eksplisit `_DEMO_EXPORT_MAX` (10.000) + notice `truncated` + header
    `X-Export-*`; TIDAK ada silent truncation. Chunked: LIMIT/OFFSET loop di
    handler bila total > cap (UI-A15 streaming bila perlu).
    """
    df = _valid_demo_date(date_from)
    dt = _valid_demo_date(date_to)
    if not df and not dt:
        df, dt, _ = demo_period_days(days)
    st = _valid_demo_status(status)
    cx = _valid_demo_ctx(ctx)
    dv = _valid_demo_device(device)
    qq = _valid_demo_q(q)
    where, params = [], []
    if df:
        where.append("substr(started_at, 1, 10) >= ?")
        params.append(df)
    if dt:
        where.append("substr(started_at, 1, 10) <= ?")
        params.append(dt)
    if st:
        where.append("status = ?")
        params.append(st)
    if cx:
        where.append("context = ?")
        params.append(cx)
    if dv:
        where.append("device_class = ?")
        params.append(dv)
    if qq:
        like = f"%{_sql_like_esc_demo(qq)}%"
        where.append(
            "(id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\') "
            "OR id IN (SELECT session_id FROM demo_events WHERE detail LIKE ? ESCAPE '\\'))"
        )
        params.extend([like, like])
    wsql = (" WHERE " + " AND ".join(where)) if where else ""
    cap = max(1, min(int(limit), _DEMO_EXPORT_MAX))
    with _conn() as c:
        total = c.execute(f"SELECT COUNT(*) FROM demo_sessions{wsql}", params).fetchone()[0]
        rows = c.execute(
            f"SELECT * FROM demo_sessions{wsql} ORDER BY started_at DESC LIMIT ? OFFSET ?",
            (*params, cap + 1, 0),
        ).fetchall()
    rows = [dict(r) for r in rows]
    truncated = len(rows) > cap
    return {"rows": rows[:cap], "total": int(total), "truncated": truncated, "cap": cap}


# ---------- CH-03: chat inbox WhatsApp (listener pasif) ----------------------


CHAT_CATEGORIES = ("faq", "booking-intent", "darurat", "keluhan-emosional", "spam", "non-bisnis")
CHAT_STATUSES = ("logged", "replied", "escalated")


def log_chat_event(
    ts: str,
    thread_key: str,
    pengirim: str | None = None,
    preview_text: str | None = None,
    kategori: str = "non-bisnis",
    status: str = "logged",
    outcome: str | None = None,
    tenant_id: str = "default",
) -> int | None:
    """Catat satu event chat WhatsApp. thread_key kosong → no-op (None)."""
    if not thread_key or not ts:
        return None
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO chat_events (ts, thread_key, pengirim, preview_text, kategori, "
            "status, outcome, tenant_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (ts, thread_key, pengirim, preview_text, kategori, status, outcome, tenant_id),
        )
        c.commit()
        return int(cur.lastrowid)


def mark_chat_event(
    event_id: int,
    status: str,
    outcome: str | None = None,
    kategori: str | None = None,
) -> bool:
    """Update status event (logged → replied/escalated) oleh responder CH-06.
    kategori/outcome None = tidak diubah (COALESCE)."""
    if status not in CHAT_STATUSES:
        return False
    with _conn() as c:
        cur = c.execute(
            "UPDATE chat_events SET status = ?, outcome = COALESCE(?, outcome), "
            "kategori = COALESCE(?, kategori) WHERE id = ?",
            (status, outcome, kategori, event_id),
        )
        c.commit()
        return cur.rowcount > 0


def list_chat_events(
    limit: int = 50,
    tenant_id: str = "default",
    kategori: str | None = None,
    status: str | None = None,
) -> list[dict]:
    """Daftar chat terbaru (inbox read-only CH-07). Baru → lama."""
    q = (
        "SELECT id, ts, thread_key, pengirim, preview_text, kategori, status, outcome, tenant_id "
        "FROM chat_events WHERE tenant_id = ?"
    )
    params: list = [tenant_id]
    if kategori:
        q += " AND kategori = ?"
        params.append(kategori)
    if status:
        q += " AND status = ?"
        params.append(status)
    q += " ORDER BY ts DESC, id DESC LIMIT ?"
    params.append(max(1, int(limit)))
    with _conn() as c:
        return [dict(r) for r in c.execute(q, params).fetchall()]


def chat_events_summary(tenant_id: str = "default", days: int = 7) -> dict:
    """Agregasi funnel kanal chat (gaya analytics_summary) dari chat_events.

    SSOT funnel tetap gabungan: calls (voice) + chat_events (chat) — fungsi ini
    hanya menghasilkan sisi chat.
    """
    cutoff = (
        __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        - __import__("datetime").timedelta(days=days)
    ).isoformat()
    with _conn() as c:
        total = c.execute(
            "SELECT COUNT(*) FROM chat_events WHERE tenant_id = ? AND ts >= ?",
            (tenant_id, cutoff),
        ).fetchone()[0]
        per_kategori = {
            r[0]: int(r[1])
            for r in c.execute(
                "SELECT kategori, COUNT(*) FROM chat_events WHERE tenant_id = ? AND ts >= ? "
                "GROUP BY kategori",
                (tenant_id, cutoff),
            ).fetchall()
        }
        per_status = {
            r[0]: int(r[1])
            for r in c.execute(
                "SELECT status, COUNT(*) FROM chat_events WHERE tenant_id = ? AND ts >= ? "
                "GROUP BY status",
                (tenant_id, cutoff),
            ).fetchall()
        }
        per_hari = [
            {"tanggal": r["tanggal"], "chat": int(r["chat"])}
            for r in c.execute(
                "SELECT substr(ts, 1, 10) AS tanggal, COUNT(*) AS chat FROM chat_events "
                "WHERE tenant_id = ? AND ts >= ? GROUP BY substr(ts, 1, 10) ORDER BY tanggal ASC",
                (tenant_id, cutoff),
            ).fetchall()
        ]
    return {
        "days": days,
        "total_chat": int(total or 0),
        "per_kategori": per_kategori,
        "per_status": per_status,
        "per_hari": per_hari,
    }


def record_manual_call_followup(tenant_id: str, ticket_id: int, idempotency_key: str,
                                outcome: str, note: str, actor_id: str | None) -> tuple[dict, bool]:
    """Record a staff-reported manual call; never place or imply a call."""
    if (not tenant_id or not isinstance(idempotency_key, str) or not idempotency_key.strip()
            or len(idempotency_key) > 120 or outcome not in ('connected', 'no_answer', 'failed', 'other')
            or not isinstance(note, str) or not note.strip() or len(note) > 2000):
        raise ValueError('invalid manual call followup')
    note = note.strip()
    key = hashlib.sha256(idempotency_key.encode()).hexdigest()
    with _ticket_write_txn() as c:
        if not c.execute('SELECT 1 FROM tickets WHERE id=? AND tenant_id=?', (ticket_id, tenant_id)).fetchone():
            raise LookupError('ticket not found')
        existing = c.execute('SELECT * FROM ticket_manual_call_followups WHERE tenant_id=? AND idempotency_hash=?',
                             (tenant_id, key)).fetchone()
        if existing:
            if existing['ticket_id'] != ticket_id or existing['outcome'] != outcome or existing['note'] != note:
                raise ValueError('idempotency conflict')
            return dict(existing), False
        cur = c.execute('INSERT INTO ticket_manual_call_followups '
                        '(tenant_id, ticket_id, idempotency_hash, outcome, note, actor_id) VALUES (?, ?, ?, ?, ?, ?)',
                        (tenant_id, ticket_id, key, outcome, note, actor_id))
        return dict(c.execute('SELECT * FROM ticket_manual_call_followups WHERE id=?', (cur.lastrowid,)).fetchone()), True


def list_manual_call_followups(tenant_id: str, ticket_id: int) -> list[dict]:
    with _conn() as c:
        if not c.execute('SELECT 1 FROM tickets WHERE id=? AND tenant_id=?', (ticket_id, tenant_id)).fetchone():
            raise LookupError('ticket not found')
        return [dict(row) for row in c.execute('SELECT * FROM ticket_manual_call_followups '
                                               'WHERE tenant_id=? AND ticket_id=? ORDER BY id', (tenant_id, ticket_id))]


def ticket_request_hashes(tenant: str, call_id: str, source: str) -> tuple[str, str]:
    call_hash = hashlib.sha256(json.dumps([tenant, call_id], separators=(',', ':')).encode()).hexdigest()
    return call_hash, hashlib.sha256(json.dumps([call_hash, source], separators=(',', ':')).encode()).hexdigest()


def _require_live_ticket_source(c, tenant: str, call_id: str, source: str) -> None:
    source_hash = ticket_request_hashes(tenant, call_id, source)[1]
    if c.execute('SELECT 1 FROM ticket_request_tombstones WHERE tenant_id=? AND source_hash=?',
                 (tenant, source_hash)).fetchone():
        raise ValueError('ticket request deleted')


def _ticket_deletion_hashes(c, row) -> tuple[str, str]:
    events = c.execute('SELECT event_id FROM call_followup_events WHERE tenant_id=? AND ticket_id=?',
                       (row['tenant_id'], row['id'])).fetchall()
    if len(events) > 1:
        raise ValueError('ambiguous ticket source')
    source = 'event:' + events[0]['event_id'] if events else 'primary'
    call = row['call_id'] or f"manual:{row['id']}:{row['created_at']}"
    return ticket_request_hashes(row['tenant_id'], call, source)


def delete_ticket(ticket_id: int) -> bool:
    """Delete a ticket by id. Returns True if deleted, False if not found."""
    with _ticket_write_txn() as c:
        return _delete_ticket_locked(c, ticket_id)


def _delete_ticket_locked(c, ticket_id: int, *, db_path=None) -> bool:
    """Caller owns BEGIN IMMEDIATE. Never delete through a live dispatch lease."""
    from src.storage.ticket_wa import dispatch_ownership
    with contextlib.ExitStack() as locks:
        ticket = c.execute('SELECT * FROM tickets WHERE id=?', (ticket_id,)).fetchone()
        if not ticket:
            return False
        intents = c.execute('SELECT id FROM ticket_wa_intents WHERE tenant_id=? AND ticket_id=? ORDER BY id',
                             (ticket['tenant_id'], ticket_id)).fetchall()
        for intent in intents:
            if not locks.enter_context(dispatch_ownership(intent['id'], db_path=db_path)):
                raise ValueError('ticket dispatch in progress')
        call_hash, source_hash = _ticket_deletion_hashes(c, ticket)
        c.execute('INSERT OR IGNORE INTO ticket_request_tombstones(tenant_id,call_hash,source_hash) VALUES (?,?,?)',
                  (ticket['tenant_id'], call_hash, source_hash))
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='relay_outbox'").fetchone():
            events = c.execute('SELECT event_id FROM call_followup_events WHERE tenant_id=? AND ticket_id=?',
                               (ticket['tenant_id'], ticket_id)).fetchall()
            suffix = ':' + events[0]['event_id'].removeprefix('sha256:') if events else ''
            c.execute('DELETE FROM relay_outbox WHERE key=?', (f"ticket:{ticket['call_id']}{suffix}",))
        c.execute('DELETE FROM ticket_manual_call_followups WHERE ticket_id=?', (ticket_id,))
        c.execute('DELETE FROM ticket_wa_intent_events WHERE intent_id IN '
                  '(SELECT id FROM ticket_wa_intents WHERE tenant_id=? AND ticket_id=?)',
                  (ticket['tenant_id'], ticket_id))
        c.execute('DELETE FROM ticket_wa_intents WHERE tenant_id=? AND ticket_id=?', (ticket['tenant_id'], ticket_id))
        rows = c.execute("SELECT tenant_id, call_id, event_id FROM call_followup_events WHERE ticket_id=?",
                         (ticket_id,)).fetchall()
        for row in rows:
            event_id = row['event_id']
            key = event_id if re.fullmatch(r"sha256:[0-9a-f]{64}", event_id) else (
                "sha256:" + hashlib.sha256(event_id.encode("utf-8")).hexdigest())
            c.execute("UPDATE call_followup_events SET event_id=?, slots_json='deleted' "
                      "WHERE tenant_id=? AND call_id=? AND event_id=?",
                      (key, row['tenant_id'], row['call_id'], event_id))
        cur = c.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
        return cur.rowcount > 0


# ---------- CLI ----------------------------------------------------------------


def _selftest() -> int:
    """Simulasi satu percakapan lengkap sampai booking tersimpan (reservations
    + bookings/B2B-06), lalu verifikasi round-trip baca."""
    call_id = f"selftest-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    print(f"[selftest] call_id={call_id}")

    # 1. start_call
    start_call(call_id, caller="+6281234567890")
    print("[selftest] start_call OK")

    # 2. save_reservation dengan tanggal APA ADANYA (dari kalimat LLM).
    rid = save_reservation(
        call_id,
        nama="Ibu Sari",
        tanggal="tanggal 15 Agustus",
        malam=3,
        pax=2,
        catatan="antar-jemput bandara",
    )
    print(f"[selftest] save_reservation id={rid}")

    # 3. end_call
    end_call(call_id, turns=4, e2e_median_ms=5800)
    print("[selftest] end_call OK")

    # 4. verifikasi list
    rows = list_reservations(limit=5)
    print(f"[selftest] list_reservations -> {len(rows)} baris")
    for r in rows:
        print(f"  - id={r['id']} nama={r['nama']!r} tanggal={r['tanggal']!r} pax={r['pax']}")

    # Assert: minimal 1 baris, field nama/tanggal/pax terisi
    if not rows:
        print("FAIL: tidak ada baris tersimpan")
        return 1
    top = rows[0]
    if not (top["nama"] and top["tanggal"] and top["pax"]):
        print(f"FAIL: field nama/tanggal/pax kosong: {top}")
        return 2

    # Assert: tanggal APA ADANYA (bukan diformat DATE)
    if "tanggal 15 Agustus" not in str(top["tanggal"]):
        print(f"FAIL: tanggal tidak sesuai ucapan: {top['tanggal']!r}")
        return 3

    print("PASS")
    return 0


def _selftest_bookings() -> int:
    """B2B-06 — round-trip tabel bookings generik (2 vertikal)."""
    call_id = f"selftest-bkg-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    vid = save_booking(call_id, "villa", {"nama": "Budi", "tanggal": "20 Agustus", "pax": 2})
    rid = save_booking(call_id, "restaurant", {"nama": "Budi", "tanggal": "Sabtu", "jam": "19.00", "pax": 4})
    print(f"[selftest] save_booking villa id={vid}, restaurant id={rid}")

    found = find_bookings(nama="Budi", resource_type="villa")
    assert any(r["id"] == vid and r["slots"]["pax"] == 2 for r in found), found

    row = update_booking(vid, {"pax": 4})
    assert row["slots"]["pax"] == 4 and row["slots"]["tanggal"] == "20 Agustus", row

    try:
        update_booking(999999, {"pax": 1})
        print("FAIL: update_booking id salah harus raise")
        return 1
    except ValueError:
        pass

    assert find_bookings(nama="Budi", resource_type="restaurant")[0]["slots"]["jam"] == "19.00"
    print("PASS")
    return 0


def _list() -> int:
    rows = list_reservations(limit=20)
    if not rows:
        print("(kosong)")
        return 0
    print(f"{'id':>4} {'call_id':<24} {'nama':<20} {'tanggal':<30} {'pax':>3} {'status':<10}")
    for r in rows:
        print(
            f"{r['id']:>4} {r['call_id']:<24} "
            f"{(r['nama'] or '?'):<20} "
            f"{(r['tanggal'] or '?'):<30} "
            f"{r['pax'] if r['pax'] is not None else '-':>3} "
            f"{r['status'] or '-':<10}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="T-11 storage (selftest/list/dump-calls).")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--selftest", action="store_true", help="jalankan simulasi + assert")
    g.add_argument("--selftest-bookings", action="store_true", help="B2B-06 round-trip tabel bookings")
    g.add_argument("--list", action="store_true", help="tampilkan reservasi tersimpan")
    g.add_argument("--dump-calls", metavar="TENANT_UUID",
                   help="WA-TIME: cetak JSON baris calls milik satu tenant (read-only; "
                        "dipanggil host_ops.read_calls di dalam container)")
    args = p.parse_args(argv)
    if args.selftest:
        return _selftest()
    if args.selftest_bookings:
        return _selftest_bookings()
    if args.list:
        return _list()
    if args.dump_calls:
        return _dump_calls_cli(args.dump_calls)
    p.print_help()
    return 1


_DUMP_CALLS_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _dump_calls_cli(tenant_id: str) -> int:
    """WA-TIME (3 Nov): cetak SATU baris JSON berisi baris `calls` milik
    tenant (read-only via query_only). Pemanggil = host_ops.read_calls dari
    host lewat docker exec allowlist; UUID tenant dijaga di sini DAN di host.
    Tanpa isi percakapan — baris calls memang hanya metrik."""
    if not _DUMP_CALLS_UUID_RE.match(tenant_id or ""):
        print("[storage] dump-calls: tenant bukan UUID", file=sys.stderr)
        return 2
    conn = _connect()
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = 1")
    try:
        rows = conn.execute(
            # LF-077: newest 800 rows only — one exec output is capped at 256 KB on the
            # host side; an unbounded dump made /api/calls/sync fail permanently past
            # ~1000 calls. Older rows already reached the host through the relay outbox.
            # Caller capped at 64 chars: worst-case 800 rows stay well under the 256 KB cap.
            "SELECT call_id, started_at, ended_at, substr(caller, 1, 64) AS caller, turns, e2e_median_ms, tenant_id "
            "FROM calls WHERE tenant_id = ? ORDER BY started_at DESC LIMIT 800",
            (tenant_id,),
        ).fetchall()
    finally:
        conn.close()
    print(json.dumps([dict(r) for r in rows], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())


def entry_context_summary(tenant_id: str = "default") -> list[dict]:
    """FUN-02: hitungan panggilan per titik masuk demo (dashboard chips).

    NULL entry_context (jalur non-demo / demo tanpa konteks) = 'lainnya'."""
    init_db()
    conn = _connect()
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT COALESCE(entry_context, 'lainnya') AS entry, COUNT(*) AS n "
            "FROM calls WHERE tenant_id = ? GROUP BY entry ORDER BY n DESC",
            (tenant_id,),
        ).fetchall()
        return [{"entry": r["entry"], "count": int(r["n"])} for r in rows]
    finally:
        conn.close()

# ---- C4: DB_PATH facade = properti forward ke pemilik tunggal --------------
# Pembacaan & PENULISAN `src.storage.DB_PATH` (monkeypatch test, pengalihan
# runtime booking.py) diteruskan ke src.storage.connections.DB_PATH — satu
# penyimpanan; `_connect` membaca nilai yang sama saat itu juga.
import sys as _sys
import types as _types


class _StorageFacadeModule(_types.ModuleType):
    @property
    def DB_PATH(self) -> Path:  # type: ignore[override]
        from src.storage import connections as _c4conn

        return _c4conn.DB_PATH

    @DB_PATH.setter
    def DB_PATH(self, v) -> None:  # type: ignore[override]
        from src.storage import connections as _c4conn

        _c4conn.DB_PATH = Path(v)


_sys.modules[__name__].__class__ = _StorageFacadeModule

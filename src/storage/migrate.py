"""Database initialisation and migration application (init_db/bootstrap_db).

Applies SCHEMA/TICKETS_SCHEMA, then the append-only MIGRATIONS deltas, then
seeds resource_schedule and the KB index. FTS5 capability is probed at import.
Formerly part of src/storage.py (MT-19).
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

import yaml

from . import connections as _c4conn
from .connections import _connect
from .kb import _FTS5_AVAILABLE, rebuild_kb_index
from .schedule import _seed_resource_schedule_from_profiles
from .schema import (
    MIGRATIONS,
    SCHEMA,
    TICKETS_SCHEMA,
    _ERASURE_DELTAS,
    _ensure_tenant_id,
    _install_erasure_schema,
    _repair_erasure_schema,
)

log = logging.getLogger(__name__)


PROFILES_PATH = Path("data/profiles")


if not _FTS5_AVAILABLE:
    log.warning("FTS5 not compiled; kb search will use LIKE fallback (slower)")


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

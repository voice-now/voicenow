"""Boundary koneksi & transaksi SQLite (C4 — VOICE-REFACTOR-RUN3-20261108).

Pemilik TUNGGAL path database dan boundary koneksi/transaksi:

  - ``DB_PATH``       — path DB aktif (env ``VOICE_AGENT_DB`` saat import;
                        boleh dialihkan runtime via ``storage.DB_PATH = ...``
                        — facade meneruskan ke sini, satu penyimpanan).
  - ``_connect()``    — koneksi sqlite (row_factory Row, busy timeout 10 s).
  - ``_conn()``       — context manager koneksi; caller commit eksplisit.
  - ``_ticket_write_txn()`` — BEGIN IMMEDIATE: cek-lalu-tulis tiket per
                        (tenant, call) diserialkan antar koneksi/proses.

Modul domain (mis. ``src/storage/calls.py``) memakai boundary ini LANGSUNG —
tidak lagi memanggil helper privat facade lewat import lazy (arah dependency
bersih: domain → connections; facade re-export untuk compat). Kepemilikan
schema/migration tetap di facade (``init_db`` + MIGRATIONS).
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.environ.get("VOICE_AGENT_DB", "data/voice_agent.db"))


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    # LF-014: WA loop, API, relay outbox and inbox dispatch write concurrently —
    # wait up to 10 s for a lock instead of the 5 s default.
    # ponytail: WAL deliberately OFF — restore/clone tooling and tests copy the
    # single .db file; under WAL recent writes live in -wal and those copies would
    # silently drop them. Enable WAL only once every copy uses the backup API.
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


@contextlib.contextmanager
def _conn(conn: sqlite3.Connection | None = None):
    """Context-manager koneksi — IMPLEMENTASI KANONIK (R4-05).

    `conn` opsional: bila diberikan, lifecycle (yield + close) dijalankan atas
    koneksi milik pemanggil (seam facade: `storage._conn` meneruskan koneksi
    dari `storage._connect` — titik intercept patch/barrier test lama — ke
    implementasi yang sama ini). Tanpa conn = koneksi baru dari `_connect()`.
    Caller commit eksplisit (pola insert_ticket/get_ticket_by_id/dst.)."""
    owned = conn is None
    c = conn if conn is not None else _connect()
    try:
        yield c
    finally:
        if owned:
            c.close()


@contextlib.contextmanager
def _ticket_write_txn(conn: sqlite3.Connection | None = None):
    """Z01-REVIEW03: BEGIN IMMEDIATE — cek-lalu-tulis tiket per (tenant, call)
    diserialkan antar koneksi/proses (penulis lain menunggu busy-timeout).

    IMPLEMENTASI KANONIK tunggal (R4-05): facade (`storage._ticket_write_txn`)
    meneruskan koneksi dari `storage._connect`; tanpa conn = koneksi baru.
    Rollback + close pada exception apa pun (termasuk GeneratorExit)."""
    owned = conn is None
    c = conn if conn is not None else _connect()
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        if owned:
            c.close()


__all__ = ["DB_PATH", "_connect", "_conn", "_ticket_write_txn"]

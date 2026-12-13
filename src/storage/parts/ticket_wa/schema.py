"""Ticket WhatsApp store — schema, lazy connection and dispatch lock.

Part of the :mod:`src.storage.ticket_wa` split; the facade re-exports every name here.
"""
from __future__ import annotations

from contextlib import contextmanager


SCHEMA = """
CREATE TABLE IF NOT EXISTS ticket_wa_intents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    ticket_id INTEGER,
    ticket_call_id TEXT NOT NULL,
    action TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    message TEXT NOT NULL,
    recipient TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    detail TEXT,
    created_by TEXT,
    idempotency_key TEXT NOT NULL,
    clarification INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS twi_idem_idx ON ticket_wa_intents(idempotency_key);
CREATE INDEX IF NOT EXISTS twi_scope_idx ON ticket_wa_intents(tenant_id, ticket_call_id, status);
CREATE TABLE IF NOT EXISTS ticket_wa_intent_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    intent_id INTEGER NOT NULL,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT
);
CREATE INDEX IF NOT EXISTS twie_intent_idx ON ticket_wa_intent_events(intent_id);
"""

# N02/REVIEW-01 (25 Okt 2026) — lease attempt pengiriman (R2): membedakan
# attempt AKTIF (worker memegang kirim) vs abandoned-unknown (worker mati).
# Rekonsiliasi staf ditolak selama lease segar; setelah grace, unknown
# dianggap abandoned dan boleh direkonsiliasi. Tanpa auto-resend.
REVIEW01_SCHEMA = """
ALTER TABLE ticket_wa_intents ADD COLUMN attempt_token TEXT;
ALTER TABLE ticket_wa_intents ADD COLUMN attempt_at TEXT;
PRAGMA user_version = 8;
"""

INTENT_STATUSES = ("pending", "sent", "failed", "unknown")


def attempt_lease_seconds() -> int:
    import os

    try:
        return max(1, int(os.environ.get("N02_ATTEMPT_LEASE_S", "120")))
    except Exception:
        return 120


@contextmanager
def _conn():
    """Lazy connection (pola demo_transcripts) — menghindari circular import
    dengan src.storage yang memuat SCHEMA modul ini lewat MIGRATIONS."""
    from src import storage

    with storage._conn() as c:
        yield c


@contextmanager
def dispatch_ownership(intent_id: int, *, db_path=None):
    """Process-wide exclusion of dispatch and resolve, released on death.

    A live DOM operation cannot be revoked based on heartbeat age. Resolve
    returns conflict while this OS lock is held; abandoned attempts remain
    recoverable after process death and the existing lease expiry.
    The lock identity includes the actual SQLite store, never unlinked.
    """
    import fcntl
    import os
    import stat
    from pathlib import Path
    from src import storage

    store = Path(db_path if db_path is not None else storage.DB_PATH).resolve()
    root = store.parent / (store.name + '.wa-locks')
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid():
        raise RuntimeError('unsafe ticket dispatch lock directory')
    fd = os.open(root / f'{int(intent_id)}.lock',
                 os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    acquired = False
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise RuntimeError('unsafe ticket dispatch lock')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except BlockingIOError:
            pass
        yield acquired
    finally:
        os.close(fd)

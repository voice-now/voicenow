"""Cross-process tenant and conversation locks (dulu di :mod:`src.inbox_state`)."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import os
import sqlite3
import stat
from pathlib import Path

from src.inbox_state.guards import _required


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

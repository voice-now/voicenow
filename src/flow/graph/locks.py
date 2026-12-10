"""Cross-process turn guard for one conversation thread (run 2c6).

Two turns for the same ``(tenant_id, conversation_id)`` must not run at the same
time: both read the thread's checkpoint, both append messages, and a second
writer can overwrite the step the first one just committed. An in-process lock
would only fix one worker; a horizontally scaled deployment runs several
processes against the same SQLite store, so the claim has to live in the store.

The guard is one row per thread in ``flow_turn_locks``:

    thread_id    the checkpoint thread id (see :func:`identity.thread_id`)
    owner_id     a random token, unique to one acquisition
    acquired_at  when this owner took the row
    expires_at   when a crashed owner stops owning it

:func:`acquire` runs ``BEGIN IMMEDIATE``, so exactly one connection can read
and write the row at a time - the same primitive the timer claim uses, and the
reason the guard works across processes and not only across threads. A busy
thread is retried until a bounded deadline (ten seconds by default) and then
:class:`TurnBusy` is raised with a short, non-technical message the entry point
can send to the customer; the caller logs the warning and the checkpoint is
left untouched.

A lease has a timeout (five minutes by default). A process that crashes between
acquire and release does not leave the thread locked forever: once
``expires_at`` has passed, the next acquirer takes the row over. The old owner's
:func:`release` cannot free the new owner's lease, because the delete is scoped
to ``owner_id`` as well as ``thread_id``.

The store is the timer/checkpoint SQLite file: ``FLOW_TURN_LOCK_PATH`` when set,
otherwise :func:`timers.store_path` (itself ``FLOW_TIMERS_PATH`` or
``data/flow_timers.sqlite``). One file keeps the guard next to the durable state
it protects and needs no extra service.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

#: Environment variable that points the guard at its own SQLite file.
STORE_ENV_VAR = "FLOW_TURN_LOCK_PATH"

#: The one table the guard uses.
TABLE = "flow_turn_locks"

#: How long a turn waits for a busy thread before it gives up (seconds).
DEFAULT_WAIT_SECONDS = 10.0

#: How long an owner may hold a thread without refreshing (seconds). A crash
#: leaves the row behind, and this is when the next turn may take it over.
DEFAULT_TTL_SECONDS = 300.0

#: Delay between two attempts while another turn holds the thread (seconds).
POLL_SECONDS = 0.05

#: What the customer is told when the thread did not free up in time. Short,
#: non-technical and free of internal identifiers; the entry point sends it as
#: the reply so the message is not lost and the checkpoint is not written.
BUSY_MESSAGE = (
    "One moment - I'm still finishing the previous reply in this conversation. "
    "Please send your message again in a few seconds."
)

DDL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    thread_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS {TABLE}_expiry ON {TABLE} (expires_at);
"""


class TurnBusy(RuntimeError):
    """Another turn owns this thread and did not finish within the bound.

    The message is what a customer sees, so it names no thread, tenant or
    conversation. ``waited`` is the number of seconds the caller waited, for
    the operator's log line only.
    """

    def __init__(self, waited: float = 0.0) -> None:
        self.waited = max(0.0, float(waited))
        super().__init__(BUSY_MESSAGE)


@dataclass(frozen=True)
class Lease:
    """One acquired turn lock; ``owner_id`` is the right to release it."""

    thread_id: str
    owner_id: str
    acquired_at: datetime
    expires_at: datetime


def utcnow() -> datetime:
    """The guard's clock; tests replace this module attribute with a fake."""
    return datetime.now(timezone.utc)


def new_owner() -> str:
    """A token unique to one acquisition, even inside one process."""
    return f"{os.getpid()}-{uuid.uuid4().hex}"


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return _as_utc(value).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _parse(text: Any) -> datetime | None:
    if not text:
        return None
    return datetime.fromisoformat(str(text).replace("Z", "+00:00"))


def _thread(thread_id: Any) -> str:
    if not isinstance(thread_id, str) or not thread_id.strip():
        raise ValueError("turn lock: thread_id must be a non-empty string")
    return thread_id


def store_path(path: str | Path | None = None) -> Path:
    """The lock store a process should use: explicit, configured, or the timers'."""
    raw = str(path if path is not None else os.environ.get(STORE_ENV_VAR, "")).strip()
    if raw:
        return Path(raw)
    from .timers import store_path as timer_store_path

    return timer_store_path()


def setup(conn: sqlite3.Connection) -> None:
    """Create the lock table (idempotent)."""
    conn.executescript(DDL)
    conn.commit()


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    """Open (and create) a lock database; the caller owns the connection."""
    target = store_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=30.0, check_same_thread=False)
    setup(conn)
    return conn


@dataclass
class _Store:
    path: Path
    conn: sqlite3.Connection
    #: Serializes statement pairs on the one cached connection across threads.
    lock: threading.Lock


_STORES: dict[str, _Store] = {}
_STORES_LOCK = threading.Lock()


def _store(path: str | Path | None = None) -> _Store:
    target = store_path(path)
    key = str(target)
    with _STORES_LOCK:
        store = _STORES.get(key)
        if store is None:
            store = _Store(target, connect(target), threading.Lock())
            _STORES[key] = store
        return store


def reset(path: str | Path | None = None) -> None:
    """Close and forget the cached store(s); tests and shutdown only."""
    with _STORES_LOCK:
        keys = [str(store_path(path))] if path is not None else list(_STORES)
        for key in keys:
            store = _STORES.pop(key, None)
            if store is not None:
                try:
                    store.conn.close()
                except sqlite3.Error:  # pragma: no cover - close on a dead handle
                    pass


def _try(
    conn: sqlite3.Connection,
    thread_id: str,
    owner: str,
    clock: Callable[[], datetime],
    ttl: float,
) -> Lease | None:
    """One atomic attempt: insert, take over an expired row, or report busy."""
    setup(conn)
    now = _as_utc(clock())
    expires = now + timedelta(seconds=max(0.0, float(ttl)))
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError:
        # Another writer holds the file; the caller retries until its deadline.
        return None
    try:
        row = conn.execute(
            f"SELECT owner_id, expires_at FROM {TABLE} WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()
        if row is None:
            conn.execute(
                f"INSERT INTO {TABLE} (thread_id, owner_id, acquired_at, expires_at)"
                " VALUES (?, ?, ?, ?)",
                (thread_id, owner, _iso(now), _iso(expires)),
            )
        else:
            current = _parse(row[1])
            if current is not None and current > now:
                conn.commit()
                return None
            # The owner before this one crashed or overran its lease: the row
            # is taken over, with the old owner losing its release right.
            updated = conn.execute(
                f"UPDATE {TABLE} SET owner_id = ?, acquired_at = ?, expires_at = ?"
                " WHERE thread_id = ? AND expires_at = ?",
                (owner, _iso(now), _iso(expires), thread_id, str(row[1])),
            )
            if updated.rowcount != 1:
                conn.commit()
                return None
        conn.commit()
    except sqlite3.OperationalError:
        conn.rollback()
        return None
    except Exception:
        conn.rollback()
        raise
    return Lease(thread_id, owner, now, expires)


def acquire(
    conn: sqlite3.Connection,
    thread_id: str,
    *,
    owner: str | None = None,
    now: Callable[[], datetime] | None = None,
    wait: float = DEFAULT_WAIT_SECONDS,
    ttl: float = DEFAULT_TTL_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    lock: threading.Lock | None = None,
) -> Lease:
    """Win this thread for one turn, waiting at most ``wait`` seconds.

    ``conn`` must be used by one turn at a time (pass ``lock`` when it is a
    shared in-process connection). Raises :class:`TurnBusy` with the
    customer-facing message when the deadline passes while another owner still
    holds the thread.
    """
    thread = _thread(thread_id)
    owner = owner or new_owner()
    clock = now or utcnow
    deadline = monotonic() + max(0.0, float(wait))
    started = monotonic()
    while True:
        attempt_lock = lock if lock is not None else nullcontext()
        with attempt_lock:
            lease = _try(conn, thread, owner, clock, ttl)
        if lease is not None:
            return lease
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TurnBusy(monotonic() - started)
        sleep(min(POLL_SECONDS, remaining))


def release(conn: sqlite3.Connection, lease: Lease) -> bool:
    """Drop the lease only if this owner still holds it."""
    cursor = conn.execute(
        f"DELETE FROM {TABLE} WHERE thread_id = ? AND owner_id = ?",
        (lease.thread_id, lease.owner_id),
    )
    conn.commit()
    return cursor.rowcount == 1


@contextmanager
def turn_lock(
    thread_id: str,
    *,
    path: str | Path | None = None,
    wait: float = DEFAULT_WAIT_SECONDS,
    ttl: float = DEFAULT_TTL_SECONDS,
    now: Callable[[], datetime] | None = None,
) -> Iterator[Lease]:
    """Hold one thread for a turn, then release it - also when the turn raises."""
    store = _store(path)
    lease = acquire(
        store.conn,
        thread_id,
        now=now,
        wait=wait,
        ttl=ttl,
        lock=store.lock,
    )
    try:
        yield lease
    finally:
        with store.lock:
            release(store.conn, lease)


__all__ = [
    "BUSY_MESSAGE",
    "DDL",
    "DEFAULT_TTL_SECONDS",
    "DEFAULT_WAIT_SECONDS",
    "POLL_SECONDS",
    "STORE_ENV_VAR",
    "TABLE",
    "Lease",
    "TurnBusy",
    "acquire",
    "connect",
    "new_owner",
    "release",
    "reset",
    "setup",
    "store_path",
    "turn_lock",
    "utcnow",
]

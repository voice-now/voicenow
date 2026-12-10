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

Run 2d adds a heartbeat: while a turn holds the lease, a small background thread
(:class:`Heartbeat`) renews it every ``ttl / 3`` seconds. The renewal is one
``UPDATE ... SET expires_at = ? WHERE thread_id = ? AND owner_id = ?``, so a
lease that was already taken over cannot be extended back. When the row no
longer belongs to this owner, or two renewals in a row fail (a deadlock or a
closed connection), the heartbeat marks the lease ``lost``; the owner then stops
the turn with the same customer-facing busy message instead of writing over the
new owner's checkpoint. A live heartbeat makes takeover impossible. Release
stops the heartbeat and is idempotent: dropping a lease this owner no longer
holds is a no-op, not an error.

The store is the timer/checkpoint SQLite file: ``FLOW_TURN_LOCK_PATH`` when set,
otherwise :func:`timers.store_path` (itself ``FLOW_TIMERS_PATH`` or
``data/flow_timers.sqlite``). One file keeps the guard next to the durable state
it protects and needs no extra service.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

log = logging.getLogger(__name__)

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

#: The heartbeat renews at ``ttl / HEARTBEAT_DIVISOR`` (run 2d: every 100 s for
#: the 300 s default lease), so a live turn is never silent for a full lease.
HEARTBEAT_DIVISOR = 3

#: Consecutive renewal failures (deadlock, closed connection) that mean the
#: owner has lost the store and must stop the turn.
HEARTBEAT_MAX_FAILURES = 2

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
    #: The renewal thread started by :func:`acquire` (``None`` when disabled).
    heartbeat: "Heartbeat | None" = field(default=None, compare=False, repr=False)

    @property
    def lost(self) -> bool:
        """True once the heartbeat saw that another owner has the lease."""
        return bool(self.heartbeat is not None and self.heartbeat.lost)

    def stop_heartbeat(self) -> None:
        """Stop renewing; safe to call before/after :func:`release`."""
        if self.heartbeat is not None:
            self.heartbeat.stop()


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


def _database_path(conn: sqlite3.Connection) -> Path | None:
    """The file behind ``conn``, so the heartbeat can open its own connection."""
    try:
        rows = conn.execute("PRAGMA database_list").fetchall()
    except sqlite3.Error:
        return None
    for row in rows:
        if len(row) >= 3 and row[1] == "main" and row[2]:
            return Path(str(row[2]))
    return None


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
    heartbeat: bool = True,
    renew_interval: float | None = None,
) -> Lease:
    """Win this thread for one turn, waiting at most ``wait`` seconds.

    ``conn`` must be used by one turn at a time (pass ``lock`` when it is a
    shared in-process connection). Raises :class:`TurnBusy` with the
    customer-facing message when the deadline passes while another owner still
    holds the thread.

    On success the lease's heartbeat starts immediately and renews the row every
    ``ttl / HEARTBEAT_DIVISOR`` seconds (override with ``renew_interval``; tests
    use that, or a short ``ttl``). Pass ``heartbeat=False`` only for a caller
    that releases the row before any renewal could be needed.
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
            return _with_heartbeat(
                conn,
                lease,
                ttl=ttl,
                clock=clock,
                lock=lock,
                enabled=heartbeat,
                interval=renew_interval,
            )
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TurnBusy(monotonic() - started)
        sleep(min(POLL_SECONDS, remaining))


def renew(
    conn: sqlite3.Connection,
    lease: Lease,
    *,
    ttl: float = DEFAULT_TTL_SECONDS,
    now: Callable[[], datetime] | None = None,
    lock: threading.Lock | None = None,
) -> bool:
    """Extend one lease, but only while this owner still holds the row.

    The ``WHERE thread_id = ? AND owner_id = ?`` clause is the whole right to
    renew: a process whose lease was taken over cannot extend it back, because
    its ``owner_id`` no longer matches. Returns ``True`` when the row was
    renewed and ``False`` when another owner has it.
    """
    clock = now or utcnow
    expires = _as_utc(clock()) + timedelta(seconds=max(0.0, float(ttl)))
    scope = lock if lock is not None else nullcontext()
    with scope:
        cursor = conn.execute(
            f"UPDATE {TABLE} SET expires_at = ?"
            " WHERE thread_id = ? AND owner_id = ?",
            (_iso(expires), lease.thread_id, lease.owner_id),
        )
        conn.commit()
    return cursor.rowcount == 1


class Heartbeat:
    """Renews one lease from a small background thread while it is held.

    ``renew`` is one attempt: ``True`` means the row is still ours, ``False``
    means another owner has it (taken over), and an exception means the store
    could not be reached (a deadlock or a closed connection). A single ``False``
    loses the lease immediately, because ownership cannot be recovered; two
    consecutive exceptions lose it too, so a transient busy store is retried
    once. A lost heartbeat logs the thread id - never message content - and
    stops itself.
    """

    def __init__(
        self,
        renew: Callable[[], bool],
        *,
        thread_id: str,
        interval: float,
        close: Callable[[], None] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.thread_id = thread_id
        self.interval = max(0.01, float(interval))
        self._renew = renew
        self._close = close
        self._log = logger or log
        self._stop = threading.Event()
        self._lost = False
        self._reason = ""
        self._failures = 0
        self._thread: threading.Thread | None = None

    @property
    def lost(self) -> bool:
        return self._lost

    @property
    def reason(self) -> str:
        return self._reason

    def start(self) -> "Heartbeat":
        thread = threading.Thread(
            target=self._run,
            name=f"flow-turn-heartbeat:{self.thread_id[:40]}",
            daemon=True,
        )
        self._thread = thread
        thread.start()
        return self

    def stop(self) -> None:
        """Stop renewing and release the heartbeat's own connection."""
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            # A normal stop is immediate (the event wakes the wait). A renewal
            # already in flight finishes first; if it is slower than this bound
            # the thread is left to close its own connection when it exits, so
            # a handle is never closed while another thread uses it.
            thread.join(timeout=min(max(0.1, self.interval), 2.0))
            if thread.is_alive():
                return
        self._shutdown()

    def beat(self) -> bool:
        """One renewal attempt; ``False`` once the lease is no longer ours."""
        if self._lost:
            return False
        try:
            renewed = bool(self._renew())
        except Exception:  # noqa: BLE001 - a dead store must not kill the thread
            self._failures += 1
            if self._failures >= HEARTBEAT_MAX_FAILURES:
                self._mark_lost("renewal failed twice")
            return False
        self._failures = 0
        if not renewed:
            self._mark_lost("lease taken over")
            return False
        return True

    def _run(self) -> None:
        try:
            while not self._stop.wait(self.interval):
                self.beat()
                if self._lost:
                    return
        finally:
            self._shutdown()

    def _shutdown(self) -> None:
        close, self._close = self._close, None
        if close is not None:
            close()

    def _mark_lost(self, reason: str) -> None:
        if self._lost:
            return
        self._lost = True
        self._reason = reason
        self._log.warning(
            "flow turn lease lost for thread %s (%s); stopping the turn",
            self.thread_id,
            reason,
        )


class _Renewer:
    """One lease's renewal callable, on its own connection when possible."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        lease: Lease,
        ttl: float,
        clock: Callable[[], datetime],
        lock: threading.Lock | None,
    ) -> None:
        self._lease = lease
        self._ttl = ttl
        self._clock = clock
        self._lock = lock
        self._own: sqlite3.Connection | None = None
        target = _database_path(conn)
        if target is not None:
            try:
                # A separate handle keeps the heartbeat's UPDATE out of any
                # transaction the turn itself is running on ``conn``.
                self._own = sqlite3.connect(
                    str(target), timeout=30.0, check_same_thread=False
                )
            except sqlite3.Error:  # pragma: no cover - fall back to the shared one
                self._own = None
        self._conn = self._own or conn

    def __call__(self) -> bool:
        return renew(
            self._conn, self._lease, ttl=self._ttl, now=self._clock, lock=self._lock
        )

    def close(self) -> None:
        own, self._own = self._own, None
        if own is not None:
            try:
                own.close()
            except sqlite3.Error:  # pragma: no cover - close on a dead handle
                pass


def _with_heartbeat(
    conn: sqlite3.Connection,
    lease: Lease,
    *,
    ttl: float,
    clock: Callable[[], datetime],
    lock: threading.Lock | None,
    enabled: bool,
    interval: float | None,
) -> Lease:
    if not enabled:
        return lease
    renewer = _Renewer(conn, lease, ttl, clock, lock)
    beat = Heartbeat(
        renewer,
        thread_id=lease.thread_id,
        interval=(float(ttl) / HEARTBEAT_DIVISOR) if interval is None else interval,
        close=renewer.close,
    ).start()
    object.__setattr__(lease, "heartbeat", beat)
    return lease


def release(conn: sqlite3.Connection, lease: Lease) -> bool:
    """Drop the lease only if this owner still holds it.

    Stops the heartbeat first, so no renewal can race the delete. Idempotent: a
    lease this owner already released or lost is a no-op that returns ``False``,
    and a store that cannot be reached is treated the same way - a turn that is
    unwinding must not be broken by its cleanup.
    """
    lease.stop_heartbeat()
    try:
        cursor = conn.execute(
            f"DELETE FROM {TABLE} WHERE thread_id = ? AND owner_id = ?",
            (lease.thread_id, lease.owner_id),
        )
        conn.commit()
    except sqlite3.Error:
        return False
    return cursor.rowcount == 1


@contextmanager
def turn_lock(
    thread_id: str,
    *,
    path: str | Path | None = None,
    wait: float = DEFAULT_WAIT_SECONDS,
    ttl: float = DEFAULT_TTL_SECONDS,
    now: Callable[[], datetime] | None = None,
    heartbeat: bool = True,
    renew_interval: float | None = None,
) -> Iterator[Lease]:
    """Hold one thread for a turn, then release it - also when the turn raises.

    When the heartbeat lost the lease while the body ran, the context manager
    raises :class:`TurnBusy` on the normal path: the turn already stopped
    writing (the guarded saver in
    :mod:`src.flow.graph.session` refuses the checkpoint), and its reply is
    replaced by the same customer-facing message a busy thread gets.
    """
    store = _store(path)
    lease = acquire(
        store.conn,
        thread_id,
        now=now,
        wait=wait,
        ttl=ttl,
        lock=store.lock,
        heartbeat=heartbeat,
        renew_interval=renew_interval,
    )
    try:
        yield lease
    except BaseException:
        # Stop outside the store lock: the heartbeat may want that lock itself.
        lease.stop_heartbeat()
        with store.lock:
            release(store.conn, lease)
        raise
    else:
        lost = lease.lost
        lease.stop_heartbeat()
        with store.lock:
            release(store.conn, lease)
        if lost:
            raise TurnBusy(0.0)


__all__ = [
    "BUSY_MESSAGE",
    "DDL",
    "DEFAULT_TTL_SECONDS",
    "DEFAULT_WAIT_SECONDS",
    "HEARTBEAT_DIVISOR",
    "HEARTBEAT_MAX_FAILURES",
    "POLL_SECONDS",
    "STORE_ENV_VAR",
    "TABLE",
    "Heartbeat",
    "Lease",
    "TurnBusy",
    "acquire",
    "connect",
    "new_owner",
    "renew",
    "release",
    "reset",
    "setup",
    "store_path",
    "turn_lock",
    "utcnow",
]

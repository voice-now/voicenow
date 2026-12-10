"""Durable timers for the version-2 graph engine (run 2c2).

A timer is one row in ``flow_timers``: a conversation, the node that wants to
be resumed, when, and a small JSON payload saying *how* to resume it. Two kinds
exist:

``wait``
    The node paused with :func:`langgraph.types.interrupt`. Firing resumes that
    interrupt with ``{"timed_out": true}`` and the node's conditional edge
    jumps to ``on_timeout.target``.

``timeout``
    A ``say``/``prompt_agent`` node asked a question but did not pause. Firing
    resumes the thread with ``Command(goto=entry)``, a marker node that sets
    ``__timed_out__`` and routes to the target, so the timeout lane runs even
    though the turn that asked has already finished.

Only the storage contract lives here, plus the small pieces every caller needs
to use it: :func:`scheduler` (the callable ``compile_graph`` injects),
:func:`fire` (the resume), :func:`run_tick` (one pass over due timers) and
:func:`cancel_conversation` (the one end-of-conversation seam, run 2c3).

Scheduling is idempotent per ``(tenant_id, conversation_id, node_id, reason)``:
asking again for the same key moves the due time and resets the attempt budget
instead of adding a second row. The tenant is part of the key (run 2c4): two
businesses may legitimately use the same customer-facing conversation id, so a
timer scheduled for one of them must never move, fire or cancel the other's.
An empty ``tenant_id`` is the legacy, unscoped scope written before the column
existed; :func:`migrate_tenant_scope` backfills it from the conversation
record. ``claim`` is a single ``UPDATE ... WHERE fired_at IS NULL`` so two
ticks cannot fire the same timer twice; a resume that raises clears the claim
again, which makes the row due with *the same* due time until ``attempts``
reaches :data:`MAX_ATTEMPTS`. An exhausted row keeps ``fired_at IS NULL`` and
is reported by :func:`stuck` instead of disappearing.

Run 2c6 binds the same scheduler to the inbound turn
(:func:`process_scheduler`, one process connection) and gives the tick the
conversation's turn lock (:mod:`src.flow.graph.locks`) before it resumes
anything, so a timer and a live customer message never write one checkpoint
under each other. A normal user turn also answers the thread's existing timers:
:func:`answered_timer_ids` captures them before the run and
:func:`cancel_ids` drops the still-pending rows afterwards, which is how a
``prompt_agent`` timeout is cancelled when the customer replies first and why a
timeout that already fired is not re-armed by that answer.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from langgraph.types import Command

from .identity import thread_config, thread_id
from .validate import TIMEOUT_UNITS

#: How many failed resumes a timer survives before ``stuck()`` reports it.
MAX_ATTEMPTS = 5

#: Payload ``kind`` for a paused ``wait`` node.
WAIT_KIND = "wait"

#: Payload ``kind`` for a ``say``/``prompt_agent`` timeout lane.
TIMEOUT_KIND = "timeout"

#: State variable a fired timer sets; cleared by the next normal user turn.
TIMED_OUT_VARIABLE = "__timed_out__"

#: Seconds per accepted ``on_timeout.after.unit``.
_UNIT_SECONDS: dict[str, int] = {
    "second": 1,
    "minute": 60,
    "hour": 3600,
    "day": 86400,
}

assert set(_UNIT_SECONDS) == set(TIMEOUT_UNITS)

_TABLE = "flow_timers"

#: Environment variable that points every process at the timer store.
STORE_ENV_VAR = "FLOW_TIMERS_PATH"

#: Store used when nothing is configured (the tick defaults to its checkpoints).
DEFAULT_STORE_PATH = "data/flow_timers.sqlite"

#: The tenant column added by the run-2c4 migration.
TENANT_COLUMN = "tenant_id"

#: The key every schedule, fire and cancel is scoped to.
UNIQUE_KEY = "(tenant_id, conversation_id, node_id, reason)"

#: The pre-2c4 key, kept so the migration can recognise a legacy table.
LEGACY_UNIQUE_KEY = "(conversation_id, node_id, reason)"

#: How long one tick waits for a busy conversation thread before leaving the
#: timer pending (seconds). The tick runs again; a turn must not be starved.
DEFAULT_LOCK_WAIT = 1.0

_COLUMNS = (
    "id, tenant_id, conversation_id, node_id, due_at, reason, payload, fired_at, attempts"
)

#: Column list used when the legacy table is rebuilt for the tenant-scoped key.
_ROW_COLUMNS = (
    "id, tenant_id, conversation_id, node_id, due_at, reason, payload, fired_at, attempts"
)


def _create_table_sql(table: str = _TABLE) -> str:
    return f"""
CREATE TABLE IF NOT EXISTS {table} (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL DEFAULT '',
    conversation_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    due_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{{}}',
    fired_at TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    UNIQUE (tenant_id, conversation_id, node_id, reason)
);"""


def _index_statements(table: str = _TABLE) -> tuple[str, ...]:
    return (
        f"CREATE INDEX IF NOT EXISTS {table}_due"
        f" ON {table} (fired_at, attempts, due_at)",
        f"CREATE INDEX IF NOT EXISTS {table}_conversation"
        f" ON {table} (tenant_id, conversation_id)",
    )


def _create_index_sql(table: str = _TABLE) -> str:
    return ";".join(_index_statements(table)) + ";"


#: The whole schema for the timer table.
DDL = _create_table_sql() + "\n" + _create_index_sql()


class TimerError(RuntimeError):
    """A timer row cannot be fired."""


class TimerStale(TimerError):
    """The conversation moved on; the timer is cancelled instead of fired."""


def utcnow() -> datetime:
    """The wall clock the inbound scheduler reads; tests replace it with a fake."""
    return datetime.now(timezone.utc)


def connect(path: str | Path) -> sqlite3.Connection:
    """Open (and create) a timer database; the caller owns the connection."""
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    setup(conn)
    return conn


_CONNECTIONS: dict[str, sqlite3.Connection] = {}
_CONNECTIONS_LOCK = threading.Lock()


def connection(path: str | Path | None = None) -> sqlite3.Connection:
    """The process-wide timer connection for ``path`` (created on first use).

    An inbound turn schedules a timer on every graph turn that needs one, so
    opening a connection per node would be wasteful; the scheduler and the
    turn's answered-timer bookkeeping share this handle. SQLite serializes the
    tiny writes itself, and the turn guard is what keeps two turns of one
    conversation apart. Call :func:`reset` in tests and on shutdown.
    """
    target = store_path(path)
    key = str(target)
    with _CONNECTIONS_LOCK:
        conn = _CONNECTIONS.get(key)
        if conn is None:
            target.parent.mkdir(parents=True, exist_ok=True)
            conn = connect(target)
            _CONNECTIONS[key] = conn
        return conn


def reset(path: str | Path | None = None) -> None:
    """Close and forget the cached timer connection(s); tests and shutdown only."""
    with _CONNECTIONS_LOCK:
        keys = [str(store_path(path))] if path is not None else list(_CONNECTIONS)
        for key in keys:
            conn = _CONNECTIONS.pop(key, None)
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:  # pragma: no cover - close on a dead handle
                    pass


def setup(conn: sqlite3.Connection) -> None:
    """Create the table when it is missing and bring a legacy one up to date.

    A store written before run 2c4 has no ``tenant_id`` column and its unique
    key is the conversation-only one. The column is added with a single
    ``ALTER TABLE``; the unique key cannot be altered in SQLite, so a legacy
    table is rebuilt and every row is copied across unchanged. Backfilling the
    tenant values needs the conversation record, so that is a separate,
    reported step (:func:`migrate_tenant_scope`); here the column stays at its
    empty legacy default.
    """
    # Create the table before its indexes: a legacy table has no tenant column
    # yet, and the tenant-scoped index cannot be created without it.
    conn.executescript(_create_table_sql())
    conn.commit()
    _ensure_tenant_column(conn)
    _ensure_tenant_key(conn)
    for statement in _index_statements():
        conn.execute(statement)
    conn.commit()


def _table_sql(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (_TABLE,)
    ).fetchone()
    return " ".join(str(row[0] or "").split()) if row else ""


def _ensure_tenant_column(conn: sqlite3.Connection) -> None:
    """Add the tenant column to a pre-2c4 store with exactly one ALTER."""
    columns = {str(row[1]) for row in conn.execute(f"PRAGMA table_info({_TABLE})")}
    if TENANT_COLUMN in columns:
        return
    conn.execute(
        f"ALTER TABLE {_TABLE} ADD COLUMN {TENANT_COLUMN} TEXT NOT NULL DEFAULT ''"
    )
    conn.commit()


def _ensure_tenant_key(conn: sqlite3.Connection) -> None:
    """Rebuild a legacy table whose unique key is conversation-only.

    SQLite has no ``ALTER ... DROP CONSTRAINT``: keeping the old unique key
    would make two tenants with the same conversation id collide, so the rows
    are copied into a table with the tenant-scoped key and the old table is
    replaced. Ids, payloads, due times and fired/attempt state are preserved.
    """
    sql = _table_sql(conn)
    if not sql or f"UNIQUE {UNIQUE_KEY}" in sql:
        return
    if f"UNIQUE {LEGACY_UNIQUE_KEY}" not in sql:
        # An unknown layout: leave it alone rather than guessing at its columns.
        return
    replacement = f"{_TABLE}_tenant_key"
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(f"DROP TABLE IF EXISTS {replacement}")
        conn.execute(_create_table_sql(replacement))
        conn.execute(
            f"INSERT INTO {replacement} ({_ROW_COLUMNS})"
            f" SELECT {_ROW_COLUMNS} FROM {_TABLE}"
        )
        conn.execute(f"DROP TABLE {_TABLE}")
        conn.execute(f"ALTER TABLE {replacement} RENAME TO {_TABLE}")
        for statement in _index_statements():
            conn.execute(statement)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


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


def _row(row: Any) -> dict[str, Any]:
    return {
        "id": int(row[0]),
        "tenant_id": str(row[1]),
        "conversation_id": str(row[2]),
        "node_id": str(row[3]),
        "due_at": _parse(row[4]),
        "reason": str(row[5]),
        "payload": json.loads(row[6] or "{}"),
        "fired_at": _parse(row[7]),
        "attempts": int(row[8]),
    }


def delta(after: Mapping[str, Any]) -> timedelta:
    """The positive duration declared by ``{"amount", "unit"}``."""
    amount = after.get("amount") if isinstance(after, Mapping) else None
    unit = after.get("unit") if isinstance(after, Mapping) else None
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise ValueError(f"on_timeout.after.amount must be a positive integer, got {amount!r}")
    if unit not in _UNIT_SECONDS:
        raise ValueError(
            f"on_timeout.after.unit must be one of {', '.join(TIMEOUT_UNITS)}, got {unit!r}"
        )
    return timedelta(seconds=amount * _UNIT_SECONDS[str(unit)])


def due_at_for(after: Mapping[str, Any], now: datetime) -> datetime:
    """``now`` plus the declared duration, in UTC."""
    return _as_utc(now) + delta(after)


def schedule(
    conn: sqlite3.Connection,
    *,
    conversation_id: str,
    node_id: str,
    reason: str,
    due_at: datetime,
    payload: Mapping[str, Any] | None = None,
    tenant_id: str = "",
) -> dict[str, Any]:
    """Create the timer for a key, or move it if the key already has one.

    The key is ``(tenant_id, conversation_id, node_id, reason)``. A second
    schedule for the same key is an update: new due time and payload, a cleared
    claim and a fresh attempt budget, so a node that asks the same question on
    a later turn gets a live timer again without a duplicate row. Another
    tenant with the same ``conversation_id`` is a different key, so its timer
    is untouched. ``tenant_id`` defaults to the empty legacy scope for callers
    that predate run 2c4.
    """
    for name, value in (
        ("conversation_id", conversation_id),
        ("node_id", node_id),
        ("reason", reason),
    ):
        if not isinstance(value, str) or not value:
            raise ValueError(f"schedule: {name} must be a non-empty string")
    if not isinstance(tenant_id, str):
        raise ValueError("schedule: tenant_id must be a string")
    conn.execute(
        f"INSERT INTO {_TABLE}"
        " (tenant_id, conversation_id, node_id, reason, due_at, payload)"
        " VALUES (?, ?, ?, ?, ?, ?)"
        f" ON CONFLICT {UNIQUE_KEY} DO UPDATE SET"
        " due_at = excluded.due_at,"
        " payload = excluded.payload,"
        " fired_at = NULL,"
        " attempts = 0",
        (
            tenant_id,
            conversation_id,
            node_id,
            reason,
            _iso(due_at),
            json.dumps(dict(payload or {}), sort_keys=True),
        ),
    )
    conn.commit()
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM {_TABLE}"
        " WHERE tenant_id = ? AND conversation_id = ? AND node_id = ? AND reason = ?",
        (tenant_id, conversation_id, node_id, reason),
    ).fetchone()
    return _row(row)


def due(conn: sqlite3.Connection, now: datetime) -> list[dict[str, Any]]:
    """Unfired, non-exhausted timers whose due time has passed, oldest first."""
    rows = conn.execute(
        f"SELECT {_COLUMNS} FROM {_TABLE}"
        " WHERE fired_at IS NULL AND attempts < ? AND due_at <= ?"
        " ORDER BY due_at, id",
        (MAX_ATTEMPTS, _iso(now)),
    ).fetchall()
    return [_row(row) for row in rows]


def claim(conn: sqlite3.Connection, timer_id: int, now: datetime) -> dict[str, Any] | None:
    """Win the right to fire one timer, or return ``None`` if someone has it.

    The whole guard is the single ``UPDATE`` below, so two ticks (or two
    processes) cannot both claim the same row: only one statement can see
    ``fired_at IS NULL``.
    """
    cursor = conn.execute(
        f"UPDATE {_TABLE} SET fired_at = ?, attempts = attempts + 1"
        " WHERE id = ? AND fired_at IS NULL AND attempts < ?",
        (_iso(now), int(timer_id), MAX_ATTEMPTS),
    )
    conn.commit()
    if cursor.rowcount != 1:
        return None
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM {_TABLE} WHERE id = ?", (int(timer_id),)
    ).fetchone()
    return _row(row) if row is not None else None


def mark_fired(conn: sqlite3.Connection, timer_id: int, now: datetime) -> bool:
    """Record that the resume for this timer ran to completion."""
    cursor = conn.execute(
        f"UPDATE {_TABLE} SET fired_at = ? WHERE id = ?", (_iso(now), int(timer_id))
    )
    conn.commit()
    return cursor.rowcount == 1


def fail(conn: sqlite3.Connection, timer_id: int) -> bool:
    """Release a claim after a resume raised.

    ``attempts`` was already incremented by :func:`claim`, so the row becomes
    due again at the same ``due_at`` until the budget is spent.
    """
    cursor = conn.execute(
        f"UPDATE {_TABLE} SET fired_at = NULL WHERE id = ?", (int(timer_id),)
    )
    conn.commit()
    return cursor.rowcount == 1


def cancel(
    conn: sqlite3.Connection,
    conversation_id: str,
    *,
    tenant_id: str | None = None,
) -> int:
    """Drop the unfired timers of a conversation.

    With a ``tenant_id`` only that tenant's timers go, so a closed conversation
    in one business never cancels another business's timer that happens to use
    the same conversation id. ``None`` keeps the legacy behaviour of every
    tenant (the loose seam used by graph callers that have no tenant in state),
    and ``""`` is the legacy unscoped scope.
    """
    if tenant_id is None:
        cursor = conn.execute(
            f"DELETE FROM {_TABLE} WHERE conversation_id = ? AND fired_at IS NULL",
            (conversation_id,),
        )
    else:
        cursor = conn.execute(
            f"DELETE FROM {_TABLE}"
            " WHERE tenant_id = ? AND conversation_id = ? AND fired_at IS NULL",
            (str(tenant_id), conversation_id),
        )
    conn.commit()
    return int(cursor.rowcount)


def store_path(path: str | Path | None = None) -> Path:
    """The timer store a process should use: explicit, configured, or default."""
    raw = str(path if path is not None else os.environ.get(STORE_ENV_VAR, "")).strip()
    return Path(raw) if raw else Path(DEFAULT_STORE_PATH)


def cancel_conversation(
    conversation_id: str,
    path: str | Path | None = None,
    *,
    tenant_id: str | None = None,
) -> int:
    """Drop the pending timers of a conversation that just ended.

    This is the one helper every end-of-conversation seam calls: a human taking
    the thread over, the handoff ``close`` decision and the graph's ``end``
    node. It is a no-op - not an error - when the conversation is unknown, when
    it has no pending timer, or when the process has no timer store yet; and a
    store that cannot be read must never break the turn that closed the
    conversation.

    ``tenant_id`` scopes a real production close (run 2c4): the official
    ``set_state`` seam passes the tenant the row belongs to, so a same-id
    conversation in another business keeps its timers. Callers that only know
    the conversation id keep the legacy all-tenant cancel.
    """
    if not isinstance(conversation_id, str) or not conversation_id:
        return 0
    if tenant_id is not None and not isinstance(tenant_id, str):
        return 0
    target = store_path(path)
    if not target.is_file():
        return 0
    try:
        conn = connect(target)
    except (sqlite3.Error, OSError):
        return 0
    try:
        return cancel(conn, conversation_id, tenant_id=tenant_id)
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def remove(conn: sqlite3.Connection, timer_id: int) -> bool:
    """Drop exactly one row (used when a claimed timer turned out stale)."""
    cursor = conn.execute(f"DELETE FROM {_TABLE} WHERE id = ?", (int(timer_id),))
    conn.commit()
    return cursor.rowcount == 1


def stuck(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Timers that used every attempt without a successful resume."""
    rows = conn.execute(
        f"SELECT {_COLUMNS} FROM {_TABLE}"
        " WHERE fired_at IS NULL AND attempts >= ?"
        " ORDER BY due_at, id",
        (MAX_ATTEMPTS,),
    ).fetchall()
    return [_row(row) for row in rows]


def scheduler(
    conn: sqlite3.Connection, now: Callable[[], datetime]
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """The callable ``compile_graph(timer=...)`` expects.

    It receives
    ``{"tenant_id", "conversation_id", "node_id", "reason", "after", "payload"}``
    from a node and stores the row with a due time derived from the injected
    clock, so tests never touch the wall clock. A node compiled before run 2c4
    sends no tenant, which keeps the row in the empty legacy scope.
    """

    def schedule_from_node(request: Mapping[str, Any]) -> dict[str, Any]:
        return schedule(
            conn,
            tenant_id=str(request.get("tenant_id") or ""),
            conversation_id=str(request.get("conversation_id") or ""),
            node_id=str(request.get("node_id") or ""),
            reason=str(request.get("reason") or ""),
            due_at=due_at_for(request.get("after") or {}, now()),
            payload=request.get("payload") or {},
        )

    return schedule_from_node


def process_scheduler(
    path: str | Path | None = None,
    now: Callable[[], datetime] | None = None,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """The scheduler an inbound turn injects: the process timer store + clock.

    This is the same callable the timer tick binds
    (``scheduler(timer_conn, ...)``); the turn only differs in that it keeps one
    connection for the process and reads :func:`utcnow` unless a clock is
    passed, so a test can move time without touching the wall clock.
    """
    return scheduler(connection(path), now or utcnow)


def _payload_kind(payload: Any) -> str:
    try:
        value = json.loads(payload or "{}")
    except (TypeError, ValueError):
        return ""
    return str(value.get("kind") or "") if isinstance(value, Mapping) else ""


def answered_timer_ids(
    conversation_id: str,
    *,
    tenant_id: str,
    path: str | Path | None = None,
) -> set[int]:
    """Timers a normal user turn supersedes, captured *before* the turn runs.

    A customer message answers the question or the pause a timer was armed for,
    so every pending row of the thread is stale, and a timeout row that already
    fired must not be re-armed by the same answer. The order is deliberate: the
    ids are read before the graph runs because re-entering the prompt node
    re-schedules its own key (an ``ON CONFLICT`` update keeps the row id), and
    :func:`cancel_ids` afterwards must still see that row as superseded.

    A row that is still pending is included whatever its ``kind`` (a user
    message ends a ``wait`` too); a row that already fired is included only for
    a ``timeout`` lane (a re-entered ``wait`` is a fresh pause, not an old
    timer). A missing store, an unreadable one or a bad argument is an empty
    set: end-of-conversation bookkeeping must never break a turn.
    """
    if not isinstance(conversation_id, str) or not conversation_id:
        return set()
    if not isinstance(tenant_id, str):
        return set()
    target = store_path(path)
    if not target.is_file():
        return set()
    try:
        conn = connection(path)
        rows = conn.execute(
            f"SELECT id, fired_at, payload FROM {_TABLE}"
            " WHERE tenant_id = ? AND conversation_id = ?",
            (tenant_id, conversation_id),
        ).fetchall()
    except (sqlite3.Error, OSError):
        return set()
    superseded: set[int] = set()
    for timer_id, fired_at, payload in rows:
        if fired_at is None or _payload_kind(payload) == TIMEOUT_KIND:
            superseded.add(int(timer_id))
    return superseded


def cancel_ids(
    timer_ids: Any,
    path: str | Path | None = None,
) -> int:
    """Delete the still-pending rows of a captured :func:`answered_timer_ids`."""
    ids = sorted({int(value) for value in timer_ids or () if isinstance(value, int)})
    if not ids:
        return 0
    target = store_path(path)
    if not target.is_file():
        return 0
    placeholders = ",".join("?" for _ in ids)
    try:
        conn = connection(path)
        cursor = conn.execute(
            f"DELETE FROM {_TABLE} WHERE fired_at IS NULL AND id IN ({placeholders})",
            tuple(ids),
        )
        conn.commit()
    except (sqlite3.Error, OSError):
        return 0
    return int(cursor.rowcount)


def _pending_wait_node(snapshot: Any) -> str:
    """The document node id of a pending ``wait`` interrupt, or ``""``."""
    for task in getattr(snapshot, "tasks", ()) or ():
        for item in getattr(task, "interrupts", ()) or ():
            value = getattr(item, "value", None)
            if isinstance(value, Mapping) and value.get("kind") == WAIT_KIND:
                return str(value.get("node_id") or "")
    return ""


def fire(graph: Any, config: dict[str, Any], timer: Mapping[str, Any]) -> dict[str, Any]:
    """Resume a checkpointed conversation for one claimed timer.

    ``wait`` timers resume the paused interrupt; ``timeout`` timers jump to
    ``payload["entry"]``, the marker node that sets ``variables["__timed_out__"]``
    and routes to ``payload["target"]``. The only input update is the timer
    row's identity; neither path passes customer input, so a failing target node
    leaves a checkpoint that can be resumed again. When a wait's timeout lane
    raised on an earlier attempt the interrupt is already consumed, so the retry
    continues the run with ``invoke(None)`` instead of dropping the timer.
    The timer row is the resume's identity source (run 2c5): its
    ``(tenant_id, conversation_id)`` is written into the resumed state when the
    checkpoint does not already carry it, so a timer that fires into a
    checkpoint written before run 2c5 still gives the next scheduling node a
    scoped tenant instead of the empty legacy value. The update is skipped when
    the state is already scoped: a retry after a failed lane resumes a thread
    with pending writes, and re-sending a channel already written in that step
    would fail the retry instead of re-running it.
    Raises :class:`TimerStale` when the conversation is no longer where the
    timer expects it (the caller cancels instead of retrying), and any other
    exception from the graph means the resume failed and has to be retried.
    """
    payload = timer.get("payload") or {}
    kind = payload.get("kind")
    conversation_id = str(timer.get("conversation_id") or "")
    node_id = str(timer.get("node_id") or "")
    identity = {
        "tenant_id": str(timer.get("tenant_id") or ""),
        "conversation_id": conversation_id,
    }
    snapshot = graph.get_state(config)
    values = dict(snapshot.values or {})
    identity_update = (
        {}
        if str(values.get("tenant_id") or "") == identity["tenant_id"]
        and str(values.get("conversation_id") or "") == identity["conversation_id"]
        else identity
    )

    if kind == WAIT_KIND:
        if _pending_wait_node(snapshot) == node_id:
            result = graph.invoke(
                Command(resume={"timed_out": True}, update=identity_update or None),
                config,
                durability="sync",
            )
            return dict(result or {})
        variables = dict(values.get("variables") or {})
        if getattr(snapshot, "next", ()) and variables.get(TIMED_OUT_VARIABLE) is True:
            # A previous attempt already resumed the interrupt and the timeout
            # lane raised; continue that run rather than losing the timer.
            result = graph.invoke(None, config, durability="sync")
            return dict(result or {})
        raise TimerStale(
            f"conversation {conversation_id!r} is not waiting at node {node_id!r}"
        )

    entry = payload.get("entry")
    if not isinstance(entry, str) or not entry:
        raise TimerError(f"timer {timer.get('id')!r} has no entry node")
    if not values:
        raise TimerStale(f"conversation {conversation_id!r} has no checkpoint")
    result = graph.invoke(
        Command(goto=entry, update=identity_update or None), config, durability="sync"
    )
    return dict(result or {})


def run_tick(
    conn: sqlite3.Connection,
    graph: Any | None,
    now: datetime,
    log: Callable[[str], None] | None = None,
    graph_for: Callable[[str], Any | None] | None = None,
    lock_wait: float = DEFAULT_LOCK_WAIT,
) -> dict[str, int]:
    """Fire every due timer once; safe to run from two processes at once.

    Each timer is claimed first, so a timer another tick already took is
    skipped. A resume that raises releases the claim and is retried on a later
    tick; a stale one is dropped. Log lines carry ids only - never message
    content.

    ``graph`` is one graph for every conversation (the ``--flow`` debug
    override). When ``graph_for`` is given instead, the tick asks it for the
    graph of each timer's ``(tenant_id, conversation_id)`` and leaves the timer
    unclaimed when no flow can be resolved, so a store hiccup retries instead
    of dropping work.

    A resume writes the same checkpoint an inbound turn writes, so the tick
    takes the conversation's turn lock (:mod:`src.flow.graph.locks`) before it
    claims anything. A thread a live turn still owns is left pending - counted
    under ``locked`` - and the next tick fires it; the timer is not consumed by
    a turn that is about to change the very state the timer would resume.
    The same holds when the tick's own lease was lost to a takeover (run 2d):
    the resume does not start, so it cannot write over the new owner.
    """
    from . import locks

    if graph is None and graph_for is None:
        raise ValueError("run_tick: pass a graph or a graph_for resolver")
    setup(conn)
    fired = failed = skipped = cancelled = no_flow = locked = 0
    for row in due(conn, now):
        active = graph
        if graph_for is not None:
            try:
                active = graph_for(
                    str(row["tenant_id"]), str(row["conversation_id"])
                )
            except Exception as exc:  # noqa: BLE001 - one bad flow must not stop the tick
                active = None
                if log is not None:
                    log(
                        "flow_timers_tick: flow lookup failed "
                        f"conversation={row['conversation_id']} "
                        f"error={type(exc).__name__}"
                    )
            if active is None:
                no_flow += 1
                if log is not None:
                    log(
                        "flow_timers_tick: no flow for conversation "
                        f"{row['conversation_id']}; timer left pending"
                    )
                continue
        try:
            lease = locks.acquire(
                conn,
                thread_id(row["tenant_id"], row["conversation_id"]),
                now=lambda: now,
                wait=lock_wait,
            )
        except locks.TurnBusy:
            locked += 1
            if log is not None:
                log(
                    "flow_timers_tick: conversation busy with a live turn "
                    f"conversation={row['conversation_id']}; timer left pending"
                )
            continue
        try:
            if lease.lost:
                # The heartbeat saw a takeover (or lost the store) between the
                # acquire and this pass. Do not begin a resume that would write
                # over the new owner's checkpoint; the next tick retries it.
                locked += 1
                if log is not None:
                    log(
                        "flow_timers_tick: conversation lost its turn lease "
                        f"conversation={row['conversation_id']}; timer left pending"
                    )
                continue
            claimed = claim(conn, row["id"], now)
            if claimed is None:
                skipped += 1
                continue
            config = thread_config(claimed["tenant_id"], claimed["conversation_id"])
            try:
                fire(active, config, claimed)
            except TimerStale:
                remove(conn, claimed["id"])
                cancelled += 1
                continue
            except Exception as exc:  # noqa: BLE001 - one bad timer must not stop the tick
                fail(conn, claimed["id"])
                failed += 1
                if log is not None:
                    log(
                        "flow_timers_tick: resume failed "
                        f"conversation={claimed['conversation_id']} "
                        f"node={claimed['node_id']} attempts={claimed['attempts']} "
                        f"error={type(exc).__name__}"
                    )
                continue
            mark_fired(conn, claimed["id"], now)
            fired += 1
            if log is not None:
                log(
                    "flow_timers_tick: fired "
                    f"conversation={claimed['conversation_id']} "
                    f"node={claimed['node_id']} timer={claimed['id']}"
                )
        finally:
            locks.release(conn, lease)
    return {
        "fired": fired,
        "failed": failed,
        "skipped": skipped,
        "cancelled": cancelled,
        "no_flow": no_flow,
        "locked": locked,
        "stuck": len(stuck(conn)),
    }


def migrate_tenant_scope(
    conn: sqlite3.Connection,
    resolve_tenant: Callable[[str], str | None],
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Backfill ``tenant_id`` on a store written before run 2c4.

    :func:`setup` has already added the column with a single ``ALTER TABLE``
    (and rebuilt the legacy unique key). This function finishes the migration
    by asking ``resolve_tenant(conversation_id)`` for the owning tenant and
    writing it onto every still-unscoped row of that conversation.

    A conversation whose tenant cannot be resolved is **reported, never
    guessed**: the row keeps its empty legacy scope and appears under
    ``unresolved`` with the number of timers affected and the reason (the
    resolver returned ``None`` or raised). Re-running the migration is safe:
    rows that are already scoped are not touched, so a second run reports
    ``migrated: 0``.

    Returns a JSON-shaped report; nothing here is logged, so the caller decides
    where identifiers are allowed to appear.
    """
    if not callable(resolve_tenant):
        raise TypeError("migrate_tenant_scope: resolve_tenant must be callable")
    setup(conn)
    already_scoped = int(
        conn.execute(
            f"SELECT count(*) FROM {_TABLE} WHERE {TENANT_COLUMN} <> ''"
        ).fetchone()[0]
    )
    pending = conn.execute(
        f"SELECT conversation_id, count(*) FROM {_TABLE}"
        f" WHERE {TENANT_COLUMN} = ''"
        " GROUP BY conversation_id ORDER BY conversation_id"
    ).fetchall()
    migrated = 0
    unresolved: list[dict[str, Any]] = []
    for conversation_id, count in pending:
        conversation = str(conversation_id)
        try:
            tenant = resolve_tenant(conversation)
        except Exception as exc:  # noqa: BLE001 - one bad row must not stop the backfill
            unresolved.append(
                {
                    "conversation_id": conversation,
                    "timers": int(count),
                    "reason": f"{type(exc).__name__}: {exc}"[:300],
                }
            )
            continue
        if not isinstance(tenant, str) or not tenant:
            unresolved.append(
                {
                    "conversation_id": conversation,
                    "timers": int(count),
                    "reason": "no tenant in the conversation record",
                }
            )
            continue
        if not dry_run:
            conn.execute(
                f"UPDATE {_TABLE} SET {TENANT_COLUMN} = ?"
                f" WHERE conversation_id = ? AND {TENANT_COLUMN} = ''",
                (tenant, conversation),
            )
        migrated += int(count)
    if not dry_run:
        conn.commit()
    remaining = int(
        conn.execute(
            f"SELECT count(*) FROM {_TABLE} WHERE {TENANT_COLUMN} = ''"
        ).fetchone()[0]
    )
    return {
        "table": _TABLE,
        "dry_run": bool(dry_run),
        "already_scoped": already_scoped,
        "migrated": migrated,
        "unresolved": unresolved,
        "remaining_unscoped": remaining,
    }


__all__ = [
    "DEFAULT_LOCK_WAIT",
    "DEFAULT_STORE_PATH",
    "DDL",
    "LEGACY_UNIQUE_KEY",
    "MAX_ATTEMPTS",
    "STORE_ENV_VAR",
    "TENANT_COLUMN",
    "TIMEOUT_KIND",
    "TIMED_OUT_VARIABLE",
    "TimerError",
    "TimerStale",
    "UNIQUE_KEY",
    "WAIT_KIND",
    "answered_timer_ids",
    "cancel",
    "cancel_ids",
    "cancel_conversation",
    "claim",
    "connect",
    "connection",
    "delta",
    "due",
    "due_at_for",
    "fail",
    "fire",
    "mark_fired",
    "migrate_tenant_scope",
    "process_scheduler",
    "remove",
    "reset",
    "run_tick",
    "schedule",
    "scheduler",
    "setup",
    "store_path",
    "stuck",
    "thread_id",
    "utcnow",
]

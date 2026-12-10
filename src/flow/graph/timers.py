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

Scheduling is idempotent per ``(conversation_id, node_id, reason)``: asking
again for the same key moves the due time and resets the attempt budget instead
of adding a second row. ``claim`` is a single ``UPDATE ... WHERE fired_at IS
NULL`` so two ticks cannot fire the same timer twice; a resume that raises
clears the claim again, which makes the row due with *the same* due time until
``attempts`` reaches :data:`MAX_ATTEMPTS`. An exhausted row keeps
``fired_at IS NULL`` and is reported by :func:`stuck` instead of disappearing.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from langgraph.types import Command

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

#: The whole schema for the timer table.
DDL = f"""
CREATE TABLE IF NOT EXISTS {_TABLE} (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    due_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{{}}',
    fired_at TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    UNIQUE (conversation_id, node_id, reason)
);
CREATE INDEX IF NOT EXISTS {_TABLE}_due
    ON {_TABLE} (fired_at, attempts, due_at);
"""

_COLUMNS = "id, conversation_id, node_id, due_at, reason, payload, fired_at, attempts"


class TimerError(RuntimeError):
    """A timer row cannot be fired."""


class TimerStale(TimerError):
    """The conversation moved on; the timer is cancelled instead of fired."""


def connect(path: str | Path) -> sqlite3.Connection:
    """Open (and create) a timer database; the caller owns the connection."""
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    setup(conn)
    return conn


def setup(conn: sqlite3.Connection) -> None:
    """Create the table and its index when they are missing."""
    conn.executescript(DDL)
    conn.commit()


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
        "conversation_id": str(row[1]),
        "node_id": str(row[2]),
        "due_at": _parse(row[3]),
        "reason": str(row[4]),
        "payload": json.loads(row[5] or "{}"),
        "fired_at": _parse(row[6]),
        "attempts": int(row[7]),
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
) -> dict[str, Any]:
    """Create the timer for a key, or move it if the key already has one.

    The key is ``(conversation_id, node_id, reason)``. A second schedule is an
    update: new due time and payload, a cleared claim and a fresh attempt
    budget, so a node that asks the same question on a later turn gets a live
    timer again without a duplicate row.
    """
    for name, value in (
        ("conversation_id", conversation_id),
        ("node_id", node_id),
        ("reason", reason),
    ):
        if not isinstance(value, str) or not value:
            raise ValueError(f"schedule: {name} must be a non-empty string")
    conn.execute(
        f"INSERT INTO {_TABLE} (conversation_id, node_id, reason, due_at, payload)"
        " VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT (conversation_id, node_id, reason) DO UPDATE SET"
        " due_at = excluded.due_at,"
        " payload = excluded.payload,"
        " fired_at = NULL,"
        " attempts = 0",
        (conversation_id, node_id, reason, _iso(due_at), json.dumps(dict(payload or {}), sort_keys=True)),
    )
    conn.commit()
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM {_TABLE}"
        " WHERE conversation_id = ? AND node_id = ? AND reason = ?",
        (conversation_id, node_id, reason),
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


def cancel(conn: sqlite3.Connection, conversation_id: str) -> int:
    """Drop every timer of a conversation that has not fired yet."""
    cursor = conn.execute(
        f"DELETE FROM {_TABLE} WHERE conversation_id = ? AND fired_at IS NULL",
        (conversation_id,),
    )
    conn.commit()
    return int(cursor.rowcount)


def store_path(path: str | Path | None = None) -> Path:
    """The timer store a process should use: explicit, configured, or default."""
    raw = str(path if path is not None else os.environ.get(STORE_ENV_VAR, "")).strip()
    return Path(raw) if raw else Path(DEFAULT_STORE_PATH)


def cancel_conversation(
    conversation_id: str, path: str | Path | None = None
) -> int:
    """Drop the pending timers of a conversation that just ended.

    This is the one helper every end-of-conversation seam calls: a human taking
    the thread over, the handoff ``close`` decision and the graph's ``end``
    node. It is a no-op - not an error - when the conversation is unknown, when
    it has no pending timer, or when the process has no timer store yet; and a
    store that cannot be read must never break the turn that closed the
    conversation.
    """
    if not isinstance(conversation_id, str) or not conversation_id:
        return 0
    target = store_path(path)
    if not target.is_file():
        return 0
    try:
        conn = connect(target)
    except (sqlite3.Error, OSError):
        return 0
    try:
        return cancel(conn, conversation_id)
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

    It receives ``{"conversation_id", "node_id", "reason", "after", "payload"}``
    from a node and stores the row with a due time derived from the injected
    clock, so tests never touch the wall clock.
    """

    def schedule_from_node(request: Mapping[str, Any]) -> dict[str, Any]:
        return schedule(
            conn,
            conversation_id=str(request.get("conversation_id") or ""),
            node_id=str(request.get("node_id") or ""),
            reason=str(request.get("reason") or ""),
            due_at=due_at_for(request.get("after") or {}, now()),
            payload=request.get("payload") or {},
        )

    return schedule_from_node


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
    and routes to ``payload["target"]``. Neither path passes an input update, so
    a failing target node leaves a checkpoint that can be resumed again. When a
    wait's timeout lane raised on an earlier attempt the interrupt is already
    consumed, so the retry continues the run with ``invoke(None)`` instead of
    dropping the timer.
    Raises :class:`TimerStale` when the conversation is no longer where the
    timer expects it (the caller cancels instead of retrying), and any other
    exception from the graph means the resume failed and has to be retried.
    """
    payload = timer.get("payload") or {}
    kind = payload.get("kind")
    conversation_id = str(timer.get("conversation_id") or "")
    node_id = str(timer.get("node_id") or "")
    snapshot = graph.get_state(config)

    if kind == WAIT_KIND:
        if _pending_wait_node(snapshot) == node_id:
            result = graph.invoke(
                Command(resume={"timed_out": True}), config, durability="sync"
            )
            return dict(result or {})
        values = dict(snapshot.values or {})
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
    values = dict(snapshot.values or {})
    if not values:
        raise TimerStale(f"conversation {conversation_id!r} has no checkpoint")
    result = graph.invoke(Command(goto=entry), config, durability="sync")
    return dict(result or {})


def run_tick(
    conn: sqlite3.Connection,
    graph: Any | None,
    now: datetime,
    log: Callable[[str], None] | None = None,
    graph_for: Callable[[str], Any | None] | None = None,
) -> dict[str, int]:
    """Fire every due timer once; safe to run from two processes at once.

    Each timer is claimed first, so a timer another tick already took is
    skipped. A resume that raises releases the claim and is retried on a later
    tick; a stale one is dropped. Log lines carry ids only - never message
    content.

    ``graph`` is one graph for every conversation (the ``--flow`` debug
    override). When ``graph_for`` is given instead, the tick asks it for the
    graph of each timer's conversation and leaves the timer unclaimed when no
    flow can be resolved, so a store hiccup retries instead of dropping work.
    """
    if graph is None and graph_for is None:
        raise ValueError("run_tick: pass a graph or a graph_for resolver")
    setup(conn)
    fired = failed = skipped = cancelled = no_flow = 0
    for row in due(conn, now):
        active = graph
        if graph_for is not None:
            try:
                active = graph_for(str(row["conversation_id"]))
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
        claimed = claim(conn, row["id"], now)
        if claimed is None:
            skipped += 1
            continue
        config = {"configurable": {"thread_id": claimed["conversation_id"]}}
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
    return {
        "fired": fired,
        "failed": failed,
        "skipped": skipped,
        "cancelled": cancelled,
        "no_flow": no_flow,
        "stuck": len(stuck(conn)),
    }


__all__ = [
    "DEFAULT_STORE_PATH",
    "DDL",
    "MAX_ATTEMPTS",
    "STORE_ENV_VAR",
    "TIMEOUT_KIND",
    "TIMED_OUT_VARIABLE",
    "TimerError",
    "TimerStale",
    "WAIT_KIND",
    "cancel",
    "cancel_conversation",
    "claim",
    "connect",
    "delta",
    "due",
    "due_at_for",
    "fail",
    "fire",
    "mark_fired",
    "remove",
    "run_tick",
    "schedule",
    "scheduler",
    "setup",
    "store_path",
    "stuck",
]

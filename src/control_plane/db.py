"""Control-plane database transport (psycopg 3) with bounded statements.

This module is the single SQL transport for the control plane. It speaks the
same contract that callers relied on before the transport change:

* ``psql(sql, tuples_only=...)`` returns the rows as text (``|`` separated,
  newline terminated) and raises :class:`DatabaseError` on failure.
* ``psql_service(sql)`` runs the statement under ``SET LOCAL ROLE
  service_role`` (matching the Supabase service context) and returns only the
  row payload — never command tags such as ``INSERT 0 1`` or ``UPDATE 1``.
* ``sql_literal(value)`` renders a single-quoted SQL literal.

Connections are reused through a bounded, thread-safe pool
(:class:`ConnectionPool`, configured with ``DB_POOL_MIN`` / ``DB_POOL_MAX``).
The pool is keyed on the resolved connection parameters *and* the statement
budget, so a test or CLI that changes the environment never borrows a stale
connection from a previous configuration. Setting a small ``timeout_s`` also
waits no longer than that budget for a free connection. ``close_pool()``
closes every pooled connection and ``pool_stats()`` reports usage without
exposing credentials.

New callers should use the native parameterized APIs (``%s`` placeholders,
never string interpolation):

* ``execute`` / ``query_rows`` / ``query_one`` / ``query_json``
* ``execute_service`` / ``query_service_rows`` / ``query_service_one`` /
  ``query_service_json`` (transaction with ``SET LOCAL ROLE service_role``)

``psql`` / ``psql_service`` accept an optional ``params`` argument too, so the
legacy SQL-text contract and the parameterized contract share one pool,
timeout policy and sanitized error hierarchy. ``service_session()`` exposes the
same transaction for the rare caller that needs more than one statement
against one snapshot (for example an advisory lock followed by a read).

Tests may patch ``_connect`` to inject a fake driver: ``_borrow_conn()``
detects that override and bypasses the pool (opening and closing a dedicated
connection), so a fake connection is never cached. Pooled connections are
opened with ``autocommit=False`` and every public call commits or rolls back
before the connection returns to the pool; returning a connection always
rolls back any leftover transaction and broken connections are discarded.
Errors never include SQL text, credentials or server stderr: callers may
propagate them into HTTP responses and logs.

Connection settings resolve, in order, from ``DATABASE_URL`` and then the
individual ``SUPABASE_DB_*`` / ``POSTGRES_*`` environment variables. The
default port is ``5432`` — the standard Postgres port and the port used by the
bundled Docker Compose stack. Every statement carries ``statement_timeout`` and
every connection carries ``connect_timeout`` so a wedged server cannot pin the
API process.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

try:  # optional at import-time; the client is a hard dependency in pyproject
    from dotenv import load_dotenv

    # CLI entry points need the environment loaded before settings are read.
    # load_dotenv never overrides variables that are already set.
    load_dotenv()
except Exception:  # noqa: BLE001 - dotenv is a convenience, not a requirement
    pass


DEFAULT_PORT = "5432"

DB_HOST = os.environ.get("SUPABASE_DB_HOST", os.environ.get("POSTGRES_HOST", "127.0.0.1"))
DB_PORT = os.environ.get("SUPABASE_DB_PORT", os.environ.get("POSTGRES_PORT", DEFAULT_PORT))
DB_USER = os.environ.get("SUPABASE_DB_USER", os.environ.get("POSTGRES_USER", "postgres"))
DB_PASS = os.environ.get("SUPABASE_DB_PASSWORD", os.environ.get("POSTGRES_PASSWORD", "postgres"))
DB_NAME = os.environ.get("SUPABASE_DB_NAME", os.environ.get("POSTGRES_DB", "postgres"))

DB_CONNECT_TIMEOUT_S = 5
DB_STATEMENT_TIMEOUT_MS = 10_000
# Kept for callers/tests that imported the legacy process-budget constant.
DB_PROCESS_TIMEOUT_S = 20

DEFAULT_POOL_MIN = 0
DEFAULT_POOL_MAX = 8

_SERVICE_ROLE = "SET LOCAL ROLE service_role"


class DatabaseError(RuntimeError):
    """Database operation failed; message is safe for API/log boundaries."""


class DatabaseTimeoutError(DatabaseError):
    """Database operation exceeded its connection or statement budget."""


class DatabaseUnavailableError(DatabaseError):
    """The server could not be reached — callers may spool/retry."""


def sql_literal(value: Any) -> str:
    """Render one SQL literal, escaping single quotes.

    ``None`` becomes ``NULL``; booleans become lowercase SQL booleans; numbers
    are emitted verbatim; everything else is single-quoted with ``''``
    escaping. New code should bind values with ``%s`` placeholders instead;
    this helper remains for the call sites that interpolate a validated
    identifier.
    """
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("sql_literal rejects non-finite floats")
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def _env(*names: str, default: str) -> str:
    for name in names:
        value = os.environ.get(name)
        if value is not None and value.strip():
            return value
    return default


def connection_params() -> dict[str, Any]:
    """Resolve connection settings for the current environment.

    ``DATABASE_URL`` wins when set (standard libpq URI); otherwise the
    ``SUPABASE_DB_*`` names take precedence over generic ``POSTGRES_*`` names.
    Resolution happens per call so tests and CLI tools can change the
    environment after import.
    """
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        return {"conninfo": url}
    return {
        "host": _env("SUPABASE_DB_HOST", "POSTGRES_HOST", default=DB_HOST),
        "port": int(_env("SUPABASE_DB_PORT", "POSTGRES_PORT", default=DB_PORT)),
        "user": _env("SUPABASE_DB_USER", "POSTGRES_USER", default=DB_USER),
        "password": _env("SUPABASE_DB_PASSWORD", "POSTGRES_PASSWORD", default=DB_PASS),
        "dbname": _env("SUPABASE_DB_NAME", "POSTGRES_DB", default=DB_NAME),
    }


def _timeouts(timeout_s: float | None) -> tuple[int, int]:
    """Return (connect_timeout_s, statement_timeout_ms) within caller budget."""
    process_timeout = float(DB_PROCESS_TIMEOUT_S)
    if timeout_s is not None:
        if not math.isfinite(timeout_s) or timeout_s <= 0:
            raise ValueError("database timeout must be positive and finite")
        process_timeout = min(process_timeout, timeout_s)
    connect_timeout = min(DB_CONNECT_TIMEOUT_S, max(1, math.ceil(process_timeout)))
    statement_timeout = min(DB_STATEMENT_TIMEOUT_MS, max(1, int(process_timeout * 1000)))
    return connect_timeout, statement_timeout


def _pool_wait_seconds(timeout_s: float | None) -> float:
    """Seconds a caller may wait for a free pooled connection.

    Bounded by the same budget that governs the statement, so a saturated pool
    fails as a :class:`DatabaseTimeoutError` instead of pinning a request.
    """
    connect_timeout, statement_timeout = _timeouts(timeout_s)
    return max(0.05, min(float(connect_timeout), statement_timeout / 1000.0))


def _pool_setting(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, value)


def _pool_min() -> int:
    return _pool_setting("DB_POOL_MIN", DEFAULT_POOL_MIN)


def _pool_max() -> int:
    return _pool_setting("DB_POOL_MAX", DEFAULT_POOL_MAX, minimum=1)


def _open_connection(*, timeout_s: float | None = None, autocommit: bool = True):
    """Open a psycopg connection with bounded connect/statement timeouts."""
    try:
        import psycopg  # imported lazily so tooling without the wheel stays usable
    except Exception:  # noqa: BLE001 - surfacing as DatabaseError keeps errors sanitized
        raise DatabaseError("database client unavailable") from None

    connect_timeout, statement_timeout = _timeouts(timeout_s)
    params = connection_params()
    pgoptions = os.environ.get("PGOPTIONS", "").strip()
    options = f"{pgoptions} -c statement_timeout={statement_timeout}".strip()
    try:
        if "conninfo" in params:
            return psycopg.connect(
                params["conninfo"],
                connect_timeout=connect_timeout,
                options=options,
                autocommit=autocommit,
            )
        return psycopg.connect(
            **params,
            connect_timeout=connect_timeout,
            options=options,
            autocommit=autocommit,
        )
    except DatabaseError:
        raise
    except Exception as exc:  # noqa: BLE001 - map by type without echoing secrets
        raise _classify(exc) from None


def _connect(*, timeout_s: float | None = None, autocommit: bool = True):
    """Open one driver connection (monkeypatch seam used by tests).

    The pool calls this only while it is the module's own function; once a test
    replaces ``_connect`` the transport opens and closes dedicated connections
    instead of caching the fake.
    """
    return _open_connection(timeout_s=timeout_s, autocommit=autocommit)


#: Identity guard: ``_connect`` is bypassed by the pool when it was replaced.
_DEFAULT_CONNECT = _connect


def _classify(exc: BaseException) -> DatabaseError:
    """Map a psycopg failure to the sanitized error hierarchy."""
    name = type(exc).__name__
    message = str(exc).lower()
    # psycopg raises QueryCanceled when statement_timeout fires.
    if "querycanceled" in name.lower() or "statement timeout" in message or "timeout expired" in message:
        return DatabaseTimeoutError("database query timed out")
    module = type(exc).__module__ or ""
    if "psycopg" in module and "OperationalError" in name:
        return DatabaseUnavailableError("database unavailable")
    return DatabaseError("database query failed")


def _cells(values: tuple[Any, ...]) -> list[str]:
    """Text cells for one row; ``None`` renders as an empty cell (psql -A).

    psycopg decodes ``json``/``jsonb`` columns into Python objects, while psql
    prints them as JSON text. Serialize them back so callers that parse the
    payload with ``json.loads`` behave the same on both transports.
    """
    return ["" if value is None else _cell_text(value) for value in values]


def _cell_text(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False)
    return str(value)


def _format_row(values: tuple[Any, ...]) -> str:
    return "|".join(_cells(values))


def _format_aligned(columns: list[str], rows: list[tuple[Any, ...]]) -> str:
    """Render a psql-like aligned table (no command tags for DML)."""
    if not rows:
        return ""
    flat = [_cells(row) for row in rows]
    widths = [len(columns[i]) for i in range(len(columns))]
    for row in flat:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def line(cells: list[str]) -> str:
        return " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(cells)).rstrip()

    out = [line(columns), "-+-".join("-" * width for width in widths)]
    out.extend(line(row) for row in flat)
    out.append(f"({len(flat)} row{'s' if len(flat) != 1 else ''})")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Connection pool
# ---------------------------------------------------------------------------


def _pool_key(params: dict[str, Any], statement_timeout: int) -> tuple[Any, ...]:
    """Identity of a pool: resolved connection parameters + statement budget."""
    if "conninfo" in params:
        return ("conninfo", params["conninfo"], statement_timeout)
    return (
        "params",
        params["host"],
        params["port"],
        params["user"],
        params["password"],
        params["dbname"],
        statement_timeout,
    )


def _pool_label(params: dict[str, Any]) -> str:
    """Human label for stats; never carries a password or a full URL."""
    if "conninfo" in params:
        return "conninfo"
    return f"{params['user']}@{params['host']}:{params['port']}/{params['dbname']}"


def _close_quietly(conn: Any) -> None:
    try:
        conn.close()
    except Exception:  # noqa: BLE001 - closing must never mask the query error
        pass


def _connection_alive(conn: Any) -> bool:
    """False for connections that cannot serve another statement."""
    if conn is None:
        return False
    try:
        if getattr(conn, "closed", False):
            return False
    except Exception:  # noqa: BLE001 - a driver that cannot answer is unusable
        return False
    try:
        if getattr(conn, "broken", False):
            return False
    except Exception:  # noqa: BLE001 - ``broken`` raises once the socket is gone
        return False
    return True


def _reset_connection(conn: Any) -> bool:
    """Roll back any open transaction before the connection is reused."""
    try:
        conn.rollback()
    except Exception:  # noqa: BLE001 - a failed reset marks the connection broken
        return False
    return True


class ConnectionPool:
    """Bounded, thread-safe pool of connections for one connection key.

    Connections are opened lazily (up to ``DB_POOL_MAX``, default 8) and kept
    idle afterwards; ``DB_POOL_MIN`` (default 0) pre-opens that many
    connections when the pool is created. A caller that cannot get a free
    connection within its own timeout budget receives a
    :class:`DatabaseTimeoutError`. ``release`` always rolls the transaction
    back, and connections that fail a reset or report themselves closed are
    discarded instead of being handed to the next caller.
    """

    def __init__(self, key: tuple[Any, ...], label: str):
        self.key = key
        self.label = label
        self._condition = threading.Condition()
        self._idle: list[Any] = []
        self._in_use = 0
        self._created = 0
        self._closed = False
        self._prefilled = False

    # -- introspection -----------------------------------------------------
    @property
    def closed(self) -> bool:
        return self._closed

    def stats(self) -> dict[str, Any]:
        with self._condition:
            return {
                "key": self.label,
                "idle": len(self._idle),
                "in_use": self._in_use,
                "created": self._created,
                "min": _pool_min(),
                "max": _pool_max(),
                "closed": self._closed,
            }

    # -- lifecycle ---------------------------------------------------------
    def prefill(self, *, timeout_s: float | None = None) -> None:
        """Open connections up to ``DB_POOL_MIN`` (best effort, no-op by default).

        A server that is unreachable must not break the caller that merely
        created the pool: the borrow that follows reports the real error.
        """
        with self._condition:
            if self._prefilled or self._closed:
                return
            self._prefilled = True
            target = min(_pool_min(), _pool_max())
        for _ in range(target):
            try:
                conn = _connect(timeout_s=timeout_s, autocommit=False)
            except Exception:  # noqa: BLE001 - the next borrow surfaces the error
                return
            with self._condition:
                keep = not self._closed and len(self._idle) + self._in_use < _pool_max()
                if keep:
                    self._idle.append(conn)
                    self._created += 1
            if not keep:
                _close_quietly(conn)
                return

    def acquire(self, *, timeout_s: float | None = None):
        """Borrow one connection, waiting at most the caller's timeout budget."""
        deadline = time.monotonic() + _pool_wait_seconds(timeout_s)
        stale: list[Any] = []
        try:
            while True:
                with self._condition:
                    if self._closed:
                        raise DatabaseError("database pool closed")
                    while self._idle:
                        conn = self._idle.pop()
                        if _connection_alive(conn):
                            self._in_use += 1
                            return conn
                        stale.append(conn)
                        self._created = max(0, self._created - 1)
                    if self._in_use < _pool_max():
                        self._in_use += 1
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise DatabaseTimeoutError("database connection pool exhausted")
                    self._condition.wait(remaining)
        finally:
            for conn in stale:  # sockets are closed outside the pool lock
                _close_quietly(conn)
        try:
            conn = _connect(timeout_s=timeout_s, autocommit=False)
        except BaseException:
            with self._condition:
                self._in_use = max(0, self._in_use - 1)
                self._condition.notify()
            raise
        with self._condition:
            self._created += 1
        return conn

    def release(self, conn: Any) -> None:
        """Return a connection; reset it, or close it when it is unusable."""
        keep = not self._closed and _connection_alive(conn) and _reset_connection(conn)
        with self._condition:
            self._in_use = max(0, self._in_use - 1)
            if keep and not self._closed and len(self._idle) < _pool_max():
                self._idle.append(conn)
                self._condition.notify()
                return
            self._condition.notify()
        _close_quietly(conn)
        with self._condition:
            self._created = max(0, self._created - 1)

    def discard(self, conn: Any) -> None:
        """Close a broken connection and forget it."""
        _close_quietly(conn)
        with self._condition:
            self._in_use = max(0, self._in_use - 1)
            self._created = max(0, self._created - 1)
            self._condition.notify()

    def close(self) -> None:
        """Close every idle connection and mark the pool closed."""
        with self._condition:
            self._closed = True
            idle, self._idle = self._idle, []
            self._created = max(0, self._created - len(idle))
            self._condition.notify_all()
        for conn in idle:
            _close_quietly(conn)


#: Pools keyed by :func:`_pool_key`; guarded by ``_POOL_LOCK``.
_POOL: dict[tuple[Any, ...], ConnectionPool] = {}
_POOL_LOCK = threading.Lock()


def _pool_for(timeout_s: float | None = None) -> ConnectionPool:
    """Return (creating if needed) the pool for the current environment."""
    _connect_timeout, statement_timeout = _timeouts(timeout_s)
    params = connection_params()
    key = _pool_key(params, statement_timeout)
    created = False
    with _POOL_LOCK:
        pool = _POOL.get(key)
        if pool is None or pool.closed:
            pool = ConnectionPool(key, _pool_label(params))
            _POOL[key] = pool
            created = True
    if created:
        pool.prefill(timeout_s=timeout_s)
    return pool


def close_pool() -> None:
    """Close every pooled connection and forget the pools."""
    with _POOL_LOCK:
        pools = list(_POOL.values())
        _POOL.clear()
    for pool in pools:
        pool.close()


def pool_stats() -> dict[str, Any]:
    """Usage of every live pool, aggregated; credentials never appear."""
    with _POOL_LOCK:
        pools = list(_POOL.values())
    entries = [pool.stats() for pool in pools]
    return {
        "pools": entries,
        "idle": sum(entry["idle"] for entry in entries),
        "in_use": sum(entry["in_use"] for entry in entries),
        "created": sum(entry["created"] for entry in entries),
        "max": sum(entry["max"] for entry in entries),
    }


@contextmanager
def _borrow_conn(*, timeout_s: float | None = None) -> Iterator[Any]:
    """Yield one connection: pooled, or a dedicated one for a patched driver.

    Exceptions discard the connection so a failed/aborted transaction can
    never be handed to the next caller; a clean exit rolls any leftover
    transaction back and returns the connection to the pool.
    """
    _timeouts(timeout_s)  # validate the caller budget before touching the pool
    if _connect is not _DEFAULT_CONNECT:
        conn = _connect(timeout_s=timeout_s, autocommit=False)
        try:
            yield conn
        finally:
            _close_quietly(conn)
        return
    pool = _pool_for(timeout_s)
    conn = pool.acquire(timeout_s=timeout_s)
    try:
        yield conn
    except BaseException:
        _reset_connection(conn)
        pool.discard(conn)
        raise
    else:
        pool.release(conn)


# ---------------------------------------------------------------------------
# Parameterized statement execution
# ---------------------------------------------------------------------------


def _run(cur: Any, sql: str, params: Any = None) -> None:
    """Execute one statement; ``params=None`` sends the text untouched."""
    try:
        if params is None:
            cur.execute(sql)
        else:
            cur.execute(sql, params)
    except DatabaseError:
        raise
    except Exception as exc:  # noqa: BLE001 - sanitized classification
        raise _classify(exc) from None


def _row_count(cur: Any) -> int:
    count = cur.rowcount
    return count if isinstance(count, int) and count > 0 else 0


def _fetch_rows(cur: Any) -> list[tuple[Any, ...]]:
    if cur.description is None:
        return []
    return [tuple(row) for row in cur.fetchall()]


def _json_value(cell: Any, default: Any) -> Any:
    if cell is None:
        return default
    if isinstance(cell, (dict, list)):
        return cell
    if isinstance(cell, (int, float)):
        return cell
    try:
        return json.loads(cell)
    except (TypeError, ValueError):
        return default


def execute(sql: str, params: Any = None, *, timeout_s: float | None = None) -> int:
    """Run one statement and return the affected row count (0 when unknown)."""
    with _borrow_conn(timeout_s=timeout_s) as conn:
        cur = conn.cursor()
        _run(cur, sql, params)
        count = _row_count(cur)
        conn.commit()
    return count


def query_rows(sql: str, params: Any = None, *, timeout_s: float | None = None) -> list[tuple[Any, ...]]:
    """Run one statement and return every row as a tuple."""
    with _borrow_conn(timeout_s=timeout_s) as conn:
        cur = conn.cursor()
        _run(cur, sql, params)
        rows = _fetch_rows(cur)
        conn.commit()
    return rows


def query_one(sql: str, params: Any = None, *, timeout_s: float | None = None) -> tuple[Any, ...] | None:
    """Return the first row of a statement, or ``None`` when there is none."""
    rows = query_rows(sql, params, timeout_s=timeout_s)
    return rows[0] if rows else None


def query_json(sql: str, params: Any = None, *, default: Any = None,
               timeout_s: float | None = None) -> Any:
    """Parse the first column of the first row as JSON (``default`` when absent)."""
    row = query_one(sql, params, timeout_s=timeout_s)
    return _json_value(row[0] if row else None, default)


class ServiceSession:
    """Statements inside one ``service_role`` transaction.

    Obtained from :func:`service_session`. Every method binds ``%s``
    placeholders from ``params``; the surrounding context commits on a clean
    exit and rolls back (discarding the connection) on error.
    """

    def __init__(self, cursor: Any):
        self._cursor = cursor

    def execute(self, sql: str, params: Any = None) -> int:
        _run(self._cursor, sql, params)
        return _row_count(self._cursor)

    def rows(self, sql: str, params: Any = None) -> list[tuple[Any, ...]]:
        _run(self._cursor, sql, params)
        return _fetch_rows(self._cursor)

    def one(self, sql: str, params: Any = None) -> tuple[Any, ...] | None:
        rows = self.rows(sql, params)
        return rows[0] if rows else None

    def json(self, sql: str, params: Any = None, default: Any = None) -> Any:
        row = self.one(sql, params)
        return _json_value(row[0] if row else None, default)

    def text(self, sql: str, params: Any = None) -> str:
        """psql-compatible payload: rows only, no transaction/command tags."""
        _run(self._cursor, sql, params)
        chunks: list[str] = []
        while True:
            rows = _fetch_rows(self._cursor)
            if rows:
                chunks.append("\n".join(_format_row(row) for row in rows))
            if not self._cursor.nextset():
                break
        return "\n".join(chunk for chunk in chunks if chunk)


@contextmanager
def service_session(*, timeout_s: float | None = None) -> Iterator[ServiceSession]:
    """One transaction with ``SET LOCAL ROLE service_role`` and a cursor."""
    with _borrow_conn(timeout_s=timeout_s) as conn:
        cur = conn.cursor()
        try:
            cur.execute(_SERVICE_ROLE)
            yield ServiceSession(cur)
            conn.commit()
        except DatabaseError:
            raise
        except Exception as exc:  # noqa: BLE001 - sanitized classification
            raise _classify(exc) from None


def _service_call(sql: str, params: Any, *, timeout_s: float | None, fetch: bool) -> tuple[int, list[tuple[Any, ...]]]:
    with service_session(timeout_s=timeout_s) as session:
        if fetch:
            rows = session.rows(sql, params)
            return 0, rows
        return session.execute(sql, params), []


def execute_service(sql: str, params: Any = None, *, timeout_s: float | None = None) -> int:
    """Run one statement as ``service_role`` inside a committed transaction."""
    count, _rows = _service_call(sql, params, timeout_s=timeout_s, fetch=False)
    return count


def query_service_rows(sql: str, params: Any = None, *, timeout_s: float | None = None) -> list[tuple[Any, ...]]:
    """Rows of one statement run as ``service_role``."""
    _count, rows = _service_call(sql, params, timeout_s=timeout_s, fetch=True)
    return rows


def query_service_one(sql: str, params: Any = None, *, timeout_s: float | None = None) -> tuple[Any, ...] | None:
    """First row of one statement run as ``service_role``."""
    rows = query_service_rows(sql, params, timeout_s=timeout_s)
    return rows[0] if rows else None


def query_service_json(sql: str, params: Any = None, *, default: Any = None,
                       timeout_s: float | None = None) -> Any:
    """JSON of one statement run as ``service_role`` (``default`` when absent)."""
    row = query_service_one(sql, params, timeout_s=timeout_s)
    return _json_value(row[0] if row else None, default)


# ---------------------------------------------------------------------------
# Legacy text transport (psql-compatible)
# ---------------------------------------------------------------------------


def _execute(sql: str, *, tuples_only: bool, timeout_s: float | None = None, params: Any = None) -> str:
    with _borrow_conn(timeout_s=timeout_s) as conn:
        cur = conn.cursor()
        _run(cur, sql, params)
        columns = [column.name for column in cur.description] if cur.description is not None else []
        rows = _fetch_rows(cur)
        conn.commit()
    if tuples_only:
        return "\n".join(_format_row(row) for row in rows)
    return _format_aligned(columns, rows)


def psql(sql: str, tuples_only: bool = False, *, params: Any = None,
         timeout_s: float | None = None) -> str:
    """Execute SQL and return the row payload as text.

    ``tuples_only=True`` renders ``psql -t -A`` style output (``|`` separated,
    one row per line, ``NULL`` as an empty cell). DML statements return an
    empty string: command tags like ``INSERT 0 1`` are never exposed.
    ``params`` binds ``%s`` placeholders; legacy SQL text keeps working
    unchanged when it is omitted.
    """
    if timeout_s is not None:
        _timeouts(timeout_s)  # validate the caller budget before touching the network
    return _execute(sql, tuples_only=tuples_only, timeout_s=timeout_s, params=params)


def psql_service(sql: str, params: Any = None, *, timeout_s: float | None = None) -> str:
    """Run SQL in the ``service_role`` context and return only the row payload.

    Supabase RLS bypasses tenant policies for the service role; self-hosted
    deployments create the same role in the baseline migration. Protocol tags
    from the transaction/session wrapper are never part of the return value.
    ``params`` binds ``%s`` placeholders for the (single) statement.
    """
    with service_session(timeout_s=timeout_s) as session:
        return session.text(sql, params)


__all__ = [
    "ConnectionPool",
    "DB_CONNECT_TIMEOUT_S",
    "DB_HOST",
    "DB_NAME",
    "DB_PASS",
    "DB_PORT",
    "DB_PROCESS_TIMEOUT_S",
    "DB_STATEMENT_TIMEOUT_MS",
    "DB_USER",
    "DEFAULT_POOL_MAX",
    "DEFAULT_POOL_MIN",
    "DatabaseError",
    "DatabaseTimeoutError",
    "DatabaseUnavailableError",
    "ServiceSession",
    "close_pool",
    "connection_params",
    "execute",
    "execute_service",
    "pool_stats",
    "psql",
    "psql_service",
    "query_json",
    "query_one",
    "query_rows",
    "query_service_json",
    "query_service_one",
    "query_service_rows",
    "service_session",
    "sql_literal",
]

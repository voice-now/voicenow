"""Control-plane database transport (psycopg 3) with bounded statements.

This module is the single SQL transport for the control plane. It speaks the
same contract that callers relied on before the transport change:

* ``psql(sql, tuples_only=...)`` returns the rows as text (``|`` separated,
  newline terminated) and raises :class:`DatabaseError` on failure.
* ``psql_service(sql)`` runs the statement under ``SET LOCAL ROLE
  service_role`` (matching the Supabase service context) and returns only the
  row payload — never command tags such as ``INSERT 0 1`` or ``UPDATE 1``.
* ``sql_literal(value)`` renders a single-quoted SQL literal.

Connection settings resolve, in order, from ``DATABASE_URL`` and then the
individual ``SUPABASE_DB_*`` / ``POSTGRES_*`` environment variables. The
default port is ``5432`` — the standard Postgres port and the port used by the
bundled Docker Compose stack. Every statement carries ``statement_timeout`` and
every connection carries ``connect_timeout`` so a wedged server cannot pin the
API process. Error messages never include SQL text, credentials or server
stderr: callers may propagate them into HTTP responses and logs.
"""

from __future__ import annotations

import json
import math
import os
from typing import Any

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
    escaping. This mirrors the helper the provisioning code used and keeps the
    call sites that interpolate a validated identifier unchanged.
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


def _connect(*, timeout_s: float | None = None, autocommit: bool = True):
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


def _execute(sql: str, *, tuples_only: bool, timeout_s: float | None = None) -> str:
    conn = _connect(timeout_s=timeout_s, autocommit=True)
    try:
        with conn.cursor() as cur:
            try:
                cur.execute(sql)
            except Exception as exc:  # noqa: BLE001 - sanitized classification
                raise _classify(exc) from None
            if cur.description is None:
                return ""
            columns = [column.name for column in cur.description]
            rows = cur.fetchall()
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001 - closing must never mask the query error
            pass
    if tuples_only:
        return "\n".join(_format_row(row) for row in rows)
    return _format_aligned(columns, rows)


def psql(sql: str, tuples_only: bool = False, *, timeout_s: float | None = None) -> str:
    """Execute SQL and return the row payload as text.

    ``tuples_only=True`` renders ``psql -t -A`` style output (``|`` separated,
    one row per line, ``NULL`` as an empty cell). DML statements return an
    empty string: command tags like ``INSERT 0 1`` are never exposed.
    """
    if timeout_s is not None:
        _timeouts(timeout_s)  # validate the caller budget before touching the network
    return _execute(sql, tuples_only=tuples_only, timeout_s=timeout_s)


def psql_service(sql: str) -> str:
    """Run SQL in the ``service_role`` context and return only the row payload.

    Supabase RLS bypasses tenant policies for the service role; self-hosted
    deployments create the same role in the baseline migration. Protocol tags
    from the transaction/session wrapper are never part of the return value.
    """
    conn = _connect(autocommit=False)
    try:
        with conn.cursor() as cur:
            try:
                cur.execute("SET LOCAL ROLE service_role")
                cur.execute(sql)
                chunks: list[str] = []
                while True:
                    if cur.description is not None:
                        rows = cur.fetchall()
                        if rows:
                            chunks.append("\n".join(_format_row(row) for row in rows))
                    if not cur.nextset():
                        break
            except Exception as exc:  # noqa: BLE001 - sanitized classification
                try:
                    conn.rollback()
                except Exception:  # noqa: BLE001
                    pass
                raise _classify(exc) from None
        conn.commit()
        return "\n".join(chunk for chunk in chunks if chunk)
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


__all__ = [
    "DB_CONNECT_TIMEOUT_S",
    "DB_HOST",
    "DB_NAME",
    "DB_PASS",
    "DB_PORT",
    "DB_PROCESS_TIMEOUT_S",
    "DB_STATEMENT_TIMEOUT_MS",
    "DB_USER",
    "DatabaseError",
    "DatabaseTimeoutError",
    "DatabaseUnavailableError",
    "connection_params",
    "psql",
    "psql_service",
    "sql_literal",
]

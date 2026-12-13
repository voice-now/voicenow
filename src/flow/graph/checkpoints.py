"""The process-wide checkpoint store for graph conversations (run 2c5).

The timer tick has always opened its own checkpoint file (``--checkpoints``).
An inbound turn needs one too, or the next message in the conversation cannot
resume the thread it started. This module is that seam: one store per process,
selected once and shared by every turn.

Two backends exist:

* ``sqlite`` (default) — one file per process, named by
  ``FLOW_CHECKPOINTS_PATH`` (default ``data/flow_checkpoints.sqlite``), opened
  once and shared by every turn.
* ``postgres`` — a :class:`PostgresCheckpointSaver` over ``psycopg`` for
  deployments that run more than one worker. It implements LangGraph's
  ``BaseCheckpointSaver`` directly, so ``langgraph-checkpoint-postgres`` is not
  needed; the migration is ``migrations/0011_flow_checkpoints.sql`` and
  :meth:`PostgresCheckpointSaver.setup` runs the same idempotent DDL.

The backend is chosen by ``FLOW_CHECKPOINTS_BACKEND`` (``auto`` | ``sqlite`` |
``postgres``; default ``auto``) and ``FLOW_CHECKPOINTS_DSN``. An explicit SQLite
``path`` keeps the historical single-file behaviour, and passing a
``postgresql://`` / ``postgres://`` path selects Postgres, so an existing caller
that passes ``FLOW_CHECKPOINTS_PATH`` through unchanged still works.

The file/table holds checkpoints for every tenant; isolation is the thread key
(``f"{tenant_id}:{conversation_id}"``, see :mod:`src.flow.graph.identity`), not
the file. An operator who runs ``scripts/flow_timers_tick.py`` must point its
``--checkpoints`` at the same store so a timer resumes the thread the entry point
started; inbound timers are stored in the separate timer store
(``FLOW_TIMERS_PATH``, see :func:`src.flow.graph.timers.process_scheduler`), and
the tick resolves that store through :func:`src.flow.graph.timers.store_path` -
the same function the inbound scheduler uses, with no separate flag.

A store that cannot be opened is not swallowed here: the caller decides. The
orchestrator already treats a broken Flow as "answer with the model", while a
test that passes an explicit path gets the real error.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import threading
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    PendingWrite,
    SerializerProtocol,
    get_checkpoint_id,
    get_checkpoint_metadata,
    writes_sort_key,
)
from langgraph.checkpoint.sqlite import SqliteSaver

logger = logging.getLogger(__name__)

#: Environment variable that points every process at the checkpoint store.
STORE_ENV_VAR = "FLOW_CHECKPOINTS_PATH"

#: Store used when nothing is configured.
DEFAULT_STORE_PATH = "data/flow_checkpoints.sqlite"

#: Backend selector: ``auto`` (default), ``sqlite`` or ``postgres``.
BACKEND_ENV_VAR = "FLOW_CHECKPOINTS_BACKEND"

#: DSN used when the Postgres backend is selected without a URI path.
DSN_ENV_VAR = "FLOW_CHECKPOINTS_DSN"

BACKEND_AUTO = "auto"
BACKEND_SQLITE = "sqlite"
BACKEND_POSTGRES = "postgres"

#: Values accepted by :data:`BACKEND_ENV_VAR`.
BACKENDS = (BACKEND_AUTO, BACKEND_SQLITE, BACKEND_POSTGRES)

_POSTGRES_SCHEMES = ("postgresql://", "postgres://")

_LOCK = threading.Lock()
_SAVERS: dict[str, BaseCheckpointSaver] = {}


# ---------------------------------------------------------------------------
# Backend selection
# ---------------------------------------------------------------------------


def is_postgres_dsn(value: Any) -> bool:
    """True when ``value`` is a PostgreSQL connection URI."""
    text = str(value or "").strip().lower()
    return text.startswith(_POSTGRES_SCHEMES)


def _configured_backend() -> str:
    """``FLOW_CHECKPOINTS_BACKEND`` normalised; an invalid value is an error."""
    raw = os.environ.get(BACKEND_ENV_VAR, "").strip().lower() or BACKEND_AUTO
    if raw not in BACKENDS:
        raise ValueError(
            f"{BACKEND_ENV_VAR} must be one of {', '.join(BACKENDS)}; got {raw!r}"
        )
    return raw


def configured_dsn(path: str | Path | None = None) -> str:
    """The Postgres DSN for ``path``/this process, or ``""`` when unset."""
    explicit = str(path).strip() if path is not None else ""
    if is_postgres_dsn(explicit):
        return explicit
    env_store = os.environ.get(STORE_ENV_VAR, "").strip()
    if is_postgres_dsn(env_store):
        return env_store
    return os.environ.get(DSN_ENV_VAR, "").strip()


def resolve_backend(path: str | Path | None = None) -> str:
    """Resolve which backend ``path`` selects: ``"sqlite"`` or ``"postgres"``.

    Explicit arguments win over the environment: a SQLite path keeps the
    historical single-file saver even when a DSN is configured, and a
    ``postgresql://`` path selects Postgres even under ``auto``. With no path,
    the environment is authoritative.
    """
    if path is not None:
        return BACKEND_POSTGRES if is_postgres_dsn(path) else BACKEND_SQLITE
    env_store = os.environ.get(STORE_ENV_VAR, "").strip()
    if is_postgres_dsn(env_store):
        return BACKEND_POSTGRES
    choice = _configured_backend()
    if choice == BACKEND_AUTO:
        return BACKEND_POSTGRES if configured_dsn() else BACKEND_SQLITE
    return choice


def store_path(path: str | Path | None = None) -> Path:
    """The SQLite checkpoint store a process should use: explicit, configured, or default."""
    raw = str(path if path is not None else os.environ.get(STORE_ENV_VAR, "")).strip()
    return Path(raw) if raw else Path(DEFAULT_STORE_PATH)


def checkpointer(path: str | Path | None = None) -> BaseCheckpointSaver:
    """The shared saver selected for ``path`` (created on first use)."""
    if resolve_backend(path) == BACKEND_SQLITE:
        return _sqlite_checkpointer(store_path(path))
    dsn = configured_dsn(path)
    if not dsn:
        raise ValueError(
            "the Postgres checkpoint backend is selected but "
            f"{DSN_ENV_VAR} is not set (or pass a postgresql:// path)"
        )
    return _postgres_checkpointer(dsn)


def reset(path: str | Path | None = None) -> None:
    """Close and forget the cached saver(s); tests and shutdown only."""
    with _LOCK:
        if path is None:
            keys = list(_SAVERS)
        else:
            keys = _cache_keys(path)
        for key in keys:
            saver = _SAVERS.pop(key, None)
            if saver is not None:
                _close_saver(saver)


def _cache_keys(path: str | Path) -> list[str]:
    """Every cache key ``path`` may own (a path cannot be both, but cleanup stays total)."""
    raw = str(path).strip()
    keys = [f"sqlite:{store_path(path)}"]
    if is_postgres_dsn(raw):
        keys.insert(0, f"postgres:{raw}")
    return keys


def _sqlite_checkpointer(target: Path) -> SqliteSaver:
    key = f"sqlite:{target}"
    with _LOCK:
        saver = _SAVERS.get(key)
        if saver is None:
            target.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(target), timeout=30.0, check_same_thread=False)
            saver = SqliteSaver(conn)
            saver.setup()
            _SAVERS[key] = saver
        return cast(SqliteSaver, saver)


def _postgres_checkpointer(dsn: str) -> "PostgresCheckpointSaver":
    key = f"postgres:{dsn}"
    with _LOCK:
        saver = _SAVERS.get(key)
        if saver is None:
            saver = PostgresCheckpointSaver(dsn)
            # Deliberately lazy: no connection is opened until the first graph
            # turn, so selecting the backend never blocks application startup.
            _SAVERS[key] = saver
        return cast(PostgresCheckpointSaver, saver)


def _close_saver(saver: Any) -> None:
    """Close a cached saver without letting a dead handle break ``reset``."""
    close = getattr(saver, "close", None)
    try:
        if callable(close):
            close()
        else:
            conn = getattr(saver, "conn", None)
            if conn is not None:
                conn.close()
    except Exception:  # noqa: BLE001 - closing a dead handle must stay quiet
        logger.warning("flow checkpoints: closing a cached saver failed", exc_info=True)


# ---------------------------------------------------------------------------
# Postgres checkpointer
# ---------------------------------------------------------------------------


_SETUP_SQL = (
    """
    create table if not exists public.flow_checkpoints (
      thread_id            text not null,
      checkpoint_ns        text not null default '',
      checkpoint_id        text not null,
      parent_checkpoint_id text,
      type                 text not null,
      checkpoint           bytea not null,
      metadata             jsonb not null default '{}'::jsonb,
      created_at           timestamptz not null default now(),
      primary key (thread_id, checkpoint_ns, checkpoint_id)
    )
    """,
    """
    create index if not exists flow_checkpoints_latest_idx
      on public.flow_checkpoints (thread_id, checkpoint_ns, checkpoint_id desc)
    """,
    """
    create index if not exists flow_checkpoints_thread_idx
      on public.flow_checkpoints (thread_id)
    """,
    """
    create table if not exists public.flow_checkpoint_writes (
      thread_id     text not null,
      checkpoint_ns text not null default '',
      checkpoint_id text not null,
      task_id       text not null,
      task_path     text not null default '',
      idx           integer not null,
      channel       text not null,
      type          text not null,
      value         bytea not null,
      primary key (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
    )
    """,
    """
    create index if not exists flow_checkpoint_writes_lookup_idx
      on public.flow_checkpoint_writes
         (thread_id, checkpoint_ns, checkpoint_id, task_path, task_id, idx)
    """,
)

_INSERT_CHECKPOINT_SQL = """
    insert into public.flow_checkpoints
      (thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id,
       type, checkpoint, metadata)
    values (%s, %s, %s, %s, %s, %s, %s::jsonb)
    on conflict (thread_id, checkpoint_ns, checkpoint_id) do update
      set parent_checkpoint_id = excluded.parent_checkpoint_id,
          type = excluded.type,
          checkpoint = excluded.checkpoint,
          metadata = excluded.metadata
"""

_SELECT_CHECKPOINT_COLUMNS = """
    thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id,
    type, checkpoint, metadata
"""

_SELECT_LATEST_SQL = f"""
    select {_SELECT_CHECKPOINT_COLUMNS}
    from public.flow_checkpoints
    where thread_id = %s and checkpoint_ns = %s
    order by checkpoint_id desc
    limit 1
"""

_SELECT_ONE_SQL = f"""
    select {_SELECT_CHECKPOINT_COLUMNS}
    from public.flow_checkpoints
    where thread_id = %s and checkpoint_ns = %s and checkpoint_id = %s
"""

_SELECT_WRITES_SQL = """
    select task_id, channel, type, value, task_path, idx
    from public.flow_checkpoint_writes
    where thread_id = %s and checkpoint_ns = %s and checkpoint_id = %s
"""

_INSERT_WRITES_UPSERT_SQL = """
    insert into public.flow_checkpoint_writes
      (thread_id, checkpoint_ns, checkpoint_id, task_id, task_path,
       idx, channel, type, value)
    values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    on conflict (thread_id, checkpoint_ns, checkpoint_id, task_id, idx) do update
      set task_path = excluded.task_path,
          channel = excluded.channel,
          type = excluded.type,
          value = excluded.value
"""

_INSERT_WRITES_IGNORE_SQL = """
    insert into public.flow_checkpoint_writes
      (thread_id, checkpoint_ns, checkpoint_id, task_id, task_path,
       idx, channel, type, value)
    values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    on conflict (thread_id, checkpoint_ns, checkpoint_id, task_id, idx) do nothing
"""

_DELETE_WRITES_SQL = """
    delete from public.flow_checkpoint_writes where thread_id = %s
"""

_DELETE_CHECKPOINTS_SQL = """
    delete from public.flow_checkpoints where thread_id = %s
"""


def _is_disconnect(exc: BaseException) -> bool:
    """True for psycopg connection-level failures worth reconnecting."""
    name = type(exc).__name__.lower()
    return name in {"operationalerror", "interfaceerror"}


class PostgresCheckpointSaver(BaseCheckpointSaver[str]):
    """LangGraph checkpoint saver over ``psycopg`` and two plain tables.

    The class implements the synchronous ``BaseCheckpointSaver`` contract
    (``get_tuple``/``list``/``put``/``put_writes``/``delete_thread``) and thin
    async wrappers that run the same calls in a worker thread, so a graph can be
    invoked through either API. Payloads use LangGraph's own
    ``JsonPlusSerializer``, never a pickle.

    The connection is opened lazily on first use and the schema is ensured once
    per connection, which keeps backend selection cheap and lets a process start
    before the database is reachable. A connection-level failure drops the
    handle; the next operation reconnects and re-runs the idempotent DDL.
    """

    def __init__(
        self,
        dsn: str,
        *,
        connect_timeout: float = 10.0,
        autocommit: bool = True,
        serde: SerializerProtocol | None = None,
    ) -> None:
        super().__init__(serde=serde)
        if not is_postgres_dsn(dsn):
            raise ValueError("PostgresCheckpointSaver needs a postgresql:// DSN")
        self.dsn = dsn
        self.connect_timeout = float(connect_timeout)
        self.autocommit = bool(autocommit)
        self._lock = threading.RLock()
        self._conn: Any = None
        self._schema_ready = False
        self._closed = False

    # -- connection / schema -------------------------------------------------

    def connect(self) -> Any:
        """Open one psycopg connection (kept separate for tests and tooling)."""
        import psycopg  # imported lazily, like src.control_plane.db

        return psycopg.connect(
            self.dsn,
            connect_timeout=self.connect_timeout,
            autocommit=self.autocommit,
        )

    def setup(self) -> None:
        """Create the checkpoint tables and indexes if they do not exist."""
        with self._lock:
            conn = self._connection_locked()
            self._ensure_schema_locked(conn)

    @property
    def conn(self) -> Any:
        """The live connection, or ``None`` before first use."""
        return self._conn

    def _connection_locked(self) -> Any:
        if self._closed:
            raise RuntimeError("the Postgres checkpoint saver is closed")
        if self._conn is None:
            self._conn = self.connect()
            self._schema_ready = False
        return self._conn

    def _ensure_schema_locked(self, conn: Any) -> None:
        if self._schema_ready:
            return
        cursor = conn.cursor()
        try:
            for statement in _SETUP_SQL:
                cursor.execute(statement)
            if not self.autocommit:
                conn.commit()
        finally:
            try:
                cursor.close()
            except Exception:  # noqa: BLE001 - a dead cursor must not hide the cause
                pass
        self._schema_ready = True

    @contextmanager
    def cursor(self) -> Iterator[Any]:
        """Serialized cursor with schema setup and reconnect-on-disconnect."""
        with self._lock:
            conn = self._connection_locked()
            self._ensure_schema_locked(conn)
            cursor = conn.cursor()
            try:
                yield cursor
            except Exception as exc:
                if not self.autocommit:
                    try:
                        conn.rollback()
                    except Exception:  # noqa: BLE001 - the original error is what matters
                        pass
                if _is_disconnect(exc):
                    self._drop_connection_locked()
                raise
            else:
                if not self.autocommit:
                    conn.commit()
            finally:
                try:
                    cursor.close()
                except Exception:  # noqa: BLE001 - closing after success/failure
                    pass

    def _drop_connection_locked(self) -> None:
        conn, self._conn = self._conn, None
        self._schema_ready = False
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 - already broken
                pass

    def close(self) -> None:
        """Close the connection; the saver is not reusable afterwards."""
        with self._lock:
            self._closed = True
            conn, self._conn = self._conn, None
            self._schema_ready = False
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 - closing a dead handle
                logger.warning("flow checkpoints: closing the Postgres connection failed")

    # -- serialization -------------------------------------------------------

    def _loads_typed(self, type_: str, value: Any) -> Any:
        if isinstance(value, memoryview):
            value = value.tobytes()
        elif isinstance(value, bytearray):
            value = bytes(value)
        return self.serde.loads_typed((type_, value))

    @staticmethod
    def _load_metadata(value: Any) -> CheckpointMetadata:
        if value is None:
            return cast(CheckpointMetadata, {})
        if isinstance(value, dict):
            return cast(CheckpointMetadata, value)
        if isinstance(value, (bytes, bytearray, memoryview)):
            value = bytes(value).decode("utf-8")
        return cast(CheckpointMetadata, json.loads(value))

    def _load_writes(self, rows: Sequence[Sequence[Any]]) -> list[PendingWrite]:
        return [
            (task_id, channel, self._loads_typed(type_, value))
            for task_id, channel, type_, value, task_path, idx in sorted(
                rows, key=lambda row: writes_sort_key(row[4], row[0], row[5])
            )
        ]

    def _to_tuple(self, row: Sequence[Any], writes: Sequence[Sequence[Any]]) -> CheckpointTuple:
        thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, type_, blob, metadata = row
        config: RunnableConfig = {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }
        parent_config: RunnableConfig | None = (
            {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": parent_checkpoint_id,
                }
            }
            if parent_checkpoint_id
            else None
        )
        return CheckpointTuple(
            config,
            self._loads_typed(type_, blob),
            self._load_metadata(metadata),
            parent_config,
            self._load_writes(writes),
        )

    # -- BaseCheckpointSaver contract ---------------------------------------

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        configurable = config["configurable"]
        thread_id = str(configurable["thread_id"])
        checkpoint_ns = configurable.get("checkpoint_ns", "")
        checkpoint_id = get_checkpoint_id(config)
        with self.cursor() as cursor:
            if checkpoint_id:
                cursor.execute(_SELECT_ONE_SQL, (thread_id, checkpoint_ns, checkpoint_id))
            else:
                cursor.execute(_SELECT_LATEST_SQL, (thread_id, checkpoint_ns))
            row = cursor.fetchone()
            if row is None:
                return None
            cursor.execute(_SELECT_WRITES_SQL, (row[0], row[1], row[2]))
            writes = cursor.fetchall()
        return self._to_tuple(row, writes)

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        wheres: list[str] = []
        params: list[Any] = []
        if config is not None:
            configurable = config.get("configurable") or {}
            if configurable.get("thread_id") is not None:
                wheres.append("thread_id = %s")
                params.append(str(configurable["thread_id"]))
            if configurable.get("checkpoint_ns") is not None:
                wheres.append("checkpoint_ns = %s")
                params.append(configurable["checkpoint_ns"])
            checkpoint_id = get_checkpoint_id(config)
            if checkpoint_id:
                wheres.append("checkpoint_id = %s")
                params.append(checkpoint_id)
        if filter:
            wheres.append("metadata @> %s::jsonb")
            params.append(
                json.dumps(filter, ensure_ascii=False, separators=(",", ":"))
            )
        if before is not None:
            wheres.append("checkpoint_id < %s")
            params.append(get_checkpoint_id(before))
        query = f"select {_SELECT_CHECKPOINT_COLUMNS} from public.flow_checkpoints"
        if wheres:
            query += " where " + " and ".join(wheres)
        query += " order by checkpoint_id desc"
        if limit is not None:
            query += " limit %s"
            params.append(int(limit))

        # Materialise inside the lock: a generator would hold the cursor (and
        # the connection lock) across caller pauses.
        with self.cursor() as cursor:
            cursor.execute(query, tuple(params))
            rows = cursor.fetchall()
            writes_by_checkpoint: list[list[Sequence[Any]]] = []
            for row in rows:
                cursor.execute(_SELECT_WRITES_SQL, (row[0], row[1], row[2]))
                writes_by_checkpoint.append(cursor.fetchall())
        for row, writes in zip(rows, writes_by_checkpoint):
            yield self._to_tuple(row, writes)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        configurable = config["configurable"]
        thread_id = configurable["thread_id"]
        checkpoint_ns = configurable["checkpoint_ns"]
        type_, serialized_checkpoint = self.serde.dumps_typed(checkpoint)
        serialized_metadata = json.dumps(
            get_checkpoint_metadata(config, metadata), ensure_ascii=False
        )
        with self.cursor() as cursor:
            cursor.execute(
                _INSERT_CHECKPOINT_SQL,
                (
                    str(thread_id),
                    checkpoint_ns,
                    checkpoint["id"],
                    configurable.get("checkpoint_id"),
                    type_,
                    serialized_checkpoint,
                    serialized_metadata,
                ),
            )
        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint["id"],
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        configurable = config["configurable"]
        # LangGraph's reserved channels replace a row for the same task; an
        # ordinary channel keeps the first write (same rule as the SQLite saver).
        replace = all(channel in WRITES_IDX_MAP for channel, _ in writes)
        query = _INSERT_WRITES_UPSERT_SQL if replace else _INSERT_WRITES_IGNORE_SQL
        rows = [
            (
                str(configurable["thread_id"]),
                str(configurable["checkpoint_ns"]),
                str(configurable["checkpoint_id"]),
                task_id,
                task_path,
                WRITES_IDX_MAP.get(channel, idx),
                channel,
                *self.serde.dumps_typed(value),
            )
            for idx, (channel, value) in enumerate(writes)
        ]
        with self.cursor() as cursor:
            cursor.executemany(query, rows)

    def delete_thread(self, thread_id: str) -> None:
        with self.cursor() as cursor:
            cursor.execute(_DELETE_WRITES_SQL, (str(thread_id),))
            cursor.execute(_DELETE_CHECKPOINTS_SQL, (str(thread_id),))

    # -- async wrappers ------------------------------------------------------

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return await asyncio.to_thread(self.get_tuple, config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        items = await asyncio.to_thread(
            lambda: list(self.list(config, filter=filter, before=before, limit=limit))
        )
        for item in items:
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return await asyncio.to_thread(
            self.put, config, checkpoint, metadata, new_versions
        )

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        await asyncio.to_thread(self.delete_thread, thread_id)


__all__ = [
    "BACKEND_AUTO",
    "BACKEND_ENV_VAR",
    "BACKEND_POSTGRES",
    "BACKEND_SQLITE",
    "BACKENDS",
    "DEFAULT_STORE_PATH",
    "DSN_ENV_VAR",
    "PostgresCheckpointSaver",
    "STORE_ENV_VAR",
    "checkpointer",
    "configured_dsn",
    "is_postgres_dsn",
    "reset",
    "resolve_backend",
    "store_path",
]

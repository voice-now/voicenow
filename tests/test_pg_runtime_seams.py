"""Network-free proofs for the Postgres runtime seams (BE-5).

Two seams are covered without a live database:

* ``src.flow.graph.checkpoints.PostgresCheckpointSaver`` — a ``BaseCheckpointSaver``
  implemented directly over ``psycopg``. A fake psycopg connection records SQL
  and keeps the two tables in memory, so put/get/list/writes/delete round-trip
  through the real serializer exactly as they would in production.
* ``src.webchat.broker`` / ``src.sse_bus`` — the pluggable event-bus transport.
  ``SSE_BUS_BACKEND=postgres`` selects a ``LISTEN``/``NOTIFY`` backend; the
  tests assert the framed payload, the own-origin skip, the bounded replay queue
  and the fail-open warning, and keep the memory default unchanged.

Nothing here opens a socket: ``psycopg.connect`` is replaced by the fake.
"""

from __future__ import annotations

import asyncio
import json
import queue
from pathlib import Path
from typing import Any

import psycopg
import pytest
from langgraph.checkpoint.sqlite import SqliteSaver

from src.flow.graph import checkpoints
from src import sse_bus
from src.webchat import broker

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATION = REPO_ROOT / "migrations" / "0011_flow_checkpoints.sql"
THREAD = "11111111-1111-4111-8111-111111111111:628111222333"
DSN = "postgresql://voicenow:secret@localhost:5432/voicenow"


def _norm(sql: str) -> str:
    return " ".join(str(sql).split()).lower()


# ---------------------------------------------------------------------------
# Fake psycopg driver
# ---------------------------------------------------------------------------


class FakeCursor:
    def __init__(self, conn: "FakeConnection") -> None:
        self._conn = conn
        self._rows: list[tuple[Any, ...]] = []

    def execute(self, sql: str, params: Any = None) -> "FakeCursor":
        self._rows = self._conn.handle(sql, params)
        return self

    def executemany(self, sql: str, rows: Any) -> "FakeCursor":
        for params in rows:
            self._conn.handle(sql, params)
        self._rows = []
        return self

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows.pop(0) if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        rows, self._rows = self._rows, []
        return rows

    def close(self) -> None:
        return None

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


class FakeConnection:
    """Enough of psycopg's connection/cursor contract for both seams."""

    def __init__(self, dsn: str = DSN) -> None:
        self.dsn = dsn
        self.autocommit = True
        self.closed = False
        self.executed: list[tuple[str, Any]] = []
        self.checkpoints: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.writes: dict[tuple[str, str, str, str, int], dict[str, Any]] = {}

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        return None

    def notifies(self, timeout: float | None = None) -> Any:
        return iter(())

    def close(self) -> None:
        self.closed = True

    # -- SQL dispatch --------------------------------------------------------

    def handle(self, sql: str, params: Any) -> list[tuple[Any, ...]]:
        text = _norm(sql)
        self.executed.append((text, params))
        if text.startswith(("create table", "create index", "listen ")):
            return []
        if text.startswith("select pg_notify"):
            return []
        if text.startswith("insert into public.flow_checkpoints"):
            return self._insert_checkpoint(params)
        if text.startswith("insert into public.flow_checkpoint_writes"):
            return self._insert_write(text, params)
        if text.startswith("select thread_id, checkpoint_ns, checkpoint_id"):
            return self._select_checkpoints(text, params)
        if text.startswith("select task_id, channel, type, value"):
            return self._select_writes(params)
        if text.startswith("delete from public.flow_checkpoint_writes"):
            thread_id = params[0]
            self.writes = {
                key: row for key, row in self.writes.items() if key[0] != thread_id
            }
            return []
        if text.startswith("delete from public.flow_checkpoints"):
            thread_id = params[0]
            self.checkpoints = {
                key: row for key, row in self.checkpoints.items() if key[0] != thread_id
            }
            return []
        raise AssertionError(f"unexpected SQL in the fake driver: {text}")

    def _insert_checkpoint(self, params: Any) -> list[tuple[Any, ...]]:
        thread_id, checkpoint_ns, checkpoint_id, parent, type_, blob, metadata = params
        self.checkpoints[(thread_id, checkpoint_ns, checkpoint_id)] = {
            "thread_id": thread_id,
            "checkpoint_ns": checkpoint_ns,
            "checkpoint_id": checkpoint_id,
            "parent_checkpoint_id": parent,
            "type": type_,
            "checkpoint": bytes(blob),
            "metadata": json.loads(metadata),
        }
        return []

    def _insert_write(self, text: str, params: Any) -> list[tuple[Any, ...]]:
        thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, idx, channel, type_, value = params
        key = (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
        if key in self.writes and "do nothing" in text:
            return []
        self.writes[key] = {
            "thread_id": thread_id,
            "checkpoint_ns": checkpoint_ns,
            "checkpoint_id": checkpoint_id,
            "task_id": task_id,
            "task_path": task_path,
            "idx": idx,
            "channel": channel,
            "type": type_,
            "value": bytes(value),
        }
        return []

    def _select_checkpoints(self, text: str, params: Any) -> list[tuple[Any, ...]]:
        rows = list(self.checkpoints.values())
        where = text.split(" where ", 1)[1].split(" order by ", 1)[0] if " where " in text else ""
        values = list(params or ())
        position = 0

        def take() -> Any:
            nonlocal position
            value = values[position]
            position += 1
            return value

        for clause in where.split(" and ") if where else ():
            if clause == "thread_id = %s":
                thread_id = take()
                rows = [row for row in rows if row["thread_id"] == thread_id]
            elif clause == "checkpoint_ns = %s":
                checkpoint_ns = take()
                rows = [row for row in rows if row["checkpoint_ns"] == checkpoint_ns]
            elif clause == "checkpoint_id = %s":
                checkpoint_id = take()
                rows = [row for row in rows if row["checkpoint_id"] == checkpoint_id]
            elif clause == "checkpoint_id < %s":
                checkpoint_id = take()
                rows = [row for row in rows if row["checkpoint_id"] < checkpoint_id]
            elif clause == "metadata @> %s::jsonb":
                wanted = json.loads(take())
                rows = [
                    row
                    for row in rows
                    if all(row["metadata"].get(key) == value for key, value in wanted.items())
                ]
            else:  # pragma: no cover - catches a SQL shape the tests did not expect
                raise AssertionError(f"unexpected checkpoint predicate: {clause}")

        rows.sort(key=lambda row: row["checkpoint_id"], reverse=True)
        if " limit %s" in text:
            rows = rows[: int(values[-1])]
        elif " limit 1" in text:
            rows = rows[:1]
        return [
            (
                row["thread_id"],
                row["checkpoint_ns"],
                row["checkpoint_id"],
                row["parent_checkpoint_id"],
                row["type"],
                row["checkpoint"],
                row["metadata"],
            )
            for row in rows
        ]

    def _select_writes(self, params: Any) -> list[tuple[Any, ...]]:
        thread_id, checkpoint_ns, checkpoint_id = params
        rows = [
            row
            for row in self.writes.values()
            if (row["thread_id"], row["checkpoint_ns"], row["checkpoint_id"])
            == (thread_id, checkpoint_ns, checkpoint_id)
        ]
        rows.sort(key=lambda row: (row["task_path"], row["task_id"], row["idx"]))
        return [
            (
                row["task_id"],
                row["channel"],
                row["type"],
                row["value"],
                row["task_path"],
                row["idx"],
            )
            for row in rows
        ]


class FakePostgres:
    def __init__(self) -> None:
        self.connections: list[FakeConnection] = []
        self.fail = False

    def connect(self, dsn: str, **kwargs: Any) -> FakeConnection:
        if self.fail:
            raise RuntimeError("database unavailable")
        conn = FakeConnection(str(dsn))
        conn.connect_kwargs = kwargs  # type: ignore[attr-defined]
        self.connections.append(conn)
        return conn

    def sql(self, needle: str) -> list[tuple[str, Any]]:
        return [
            (sql, params)
            for conn in self.connections
            for sql, params in conn.executed
            if needle in sql
        ]


@pytest.fixture()
def fake_pg(monkeypatch) -> FakePostgres:
    fake = FakePostgres()
    monkeypatch.setattr(psycopg, "connect", fake.connect)
    return fake


@pytest.fixture(autouse=True)
def _clean_seam_env(monkeypatch):
    for variable in (
        "FLOW_CHECKPOINTS_PATH",
        checkpoints.BACKEND_ENV_VAR,
        checkpoints.DSN_ENV_VAR,
        "SSE_BUS_BACKEND",
        "SSE_BUS_DSN",
        "DATABASE_URL",
        "WEBCHAT_NOTIFY_CHANNEL",
        "SSE_BUS_CHANNEL",
    ):
        monkeypatch.delenv(variable, raising=False)
    checkpoints.reset()
    sse_bus.reset_bus_backend()
    yield
    checkpoints.reset()
    sse_bus.reset_bus_backend()


# ---------------------------------------------------------------------------
# Migration shape
# ---------------------------------------------------------------------------


def test_the_migration_creates_both_tables_and_latest_indexes():
    text = MIGRATION.read_text(encoding="utf-8")
    assert "create table if not exists public.flow_checkpoints" in text
    assert "create table if not exists public.flow_checkpoint_writes" in text
    assert "primary key (thread_id, checkpoint_ns, checkpoint_id)" in text
    assert "flow_checkpoints_latest_idx" in text
    assert "checkpoint_id desc" in text
    assert "jsonb" in text and "bytea" in text
    assert "schema_migrations" not in text


# ---------------------------------------------------------------------------
# PostgresCheckpointSaver
# ---------------------------------------------------------------------------


def _saver(fake_pg: FakePostgres) -> checkpoints.PostgresCheckpointSaver:
    return checkpoints.PostgresCheckpointSaver(DSN)


def _config(**configurable: Any) -> dict[str, Any]:
    return {"configurable": {"thread_id": THREAD, "checkpoint_ns": "", **configurable}}


def _checkpoint(checkpoint_id: str = "cp-01", count: int = 1) -> dict[str, Any]:
    return {
        "v": 1,
        "id": checkpoint_id,
        "ts": "2026-01-01T00:00:00+00:00",
        "channel_values": {"count": count},
        "channel_versions": {"count": "1"},
        "versions_seen": {},
        "updated_channels": ["count"],
    }


def test_setup_is_idempotent_and_creates_the_tables(fake_pg):
    saver = _saver(fake_pg)
    saver.setup()
    saver.setup()
    creates = fake_pg.sql("create table if not exists public.flow_checkpoints")
    assert len(creates) == 1
    assert fake_pg.sql("create table if not exists public.flow_checkpoint_writes")
    assert fake_pg.sql("create index if not exists flow_checkpoints_latest_idx")
    assert fake_pg.connections[0].connect_kwargs["autocommit"] is True


def test_put_and_get_tuple_round_trip_through_the_serializer(fake_pg):
    saver = _saver(fake_pg)
    first = saver.put(
        _config(),
        _checkpoint("cp-01"),
        {"source": "input", "step": 1, "parents": {}},
        {},
    )
    assert first == {
        "configurable": {
            "thread_id": THREAD,
            "checkpoint_ns": "",
            "checkpoint_id": "cp-01",
        }
    }
    row = fake_pg.connections[0].checkpoints[(THREAD, "", "cp-01")]
    assert row["type"] in {"json", "msgpack"}
    assert row["metadata"]["source"] == "input"

    tuple_ = saver.get_tuple(_config())
    assert tuple_ is not None
    assert tuple_.checkpoint == _checkpoint("cp-01")
    assert tuple_.metadata["source"] == "input"
    assert tuple_.config["configurable"]["checkpoint_id"] == "cp-01"
    assert tuple_.parent_config is None
    assert tuple_.pending_writes == []


def test_a_second_checkpoint_keeps_the_parent_chain(fake_pg):
    saver = _saver(fake_pg)
    saver.put(_config(), _checkpoint("cp-01"), {"source": "input", "step": 1}, {})
    saver.put(
        _config(checkpoint_id="cp-01"),
        _checkpoint("cp-02", count=2),
        {"source": "loop", "step": 2},
        {},
    )
    latest = saver.get_tuple(_config())
    assert latest is not None
    assert latest.checkpoint["id"] == "cp-02"
    assert latest.parent_config == {
        "configurable": {
            "thread_id": THREAD,
            "checkpoint_ns": "",
            "checkpoint_id": "cp-01",
        }
    }
    explicit = saver.get_tuple(_config(checkpoint_id="cp-01"))
    assert explicit is not None and explicit.checkpoint["channel_values"] == {"count": 1}
    assert saver.get_tuple(_config(checkpoint_id="cp-missing")) is None


def test_put_writes_round_trips_and_sorts_by_task_path(fake_pg):
    saver = _saver(fake_pg)
    saver.put(_config(checkpoint_id="cp-01"), _checkpoint("cp-01"), {"source": "loop"}, {})
    saver.put_writes(
        _config(checkpoint_id="cp-01"),
        [("messages", {"role": "assistant", "content": "later"})],
        task_id="task-b",
        task_path="path-b",
    )
    saver.put_writes(
        _config(checkpoint_id="cp-01"),
        [("messages", {"role": "assistant", "content": "earlier"})],
        task_id="task-a",
        task_path="path-a",
    )
    tuple_ = saver.get_tuple(_config(checkpoint_id="cp-01"))
    assert tuple_ is not None
    assert tuple_.pending_writes == [
        ("task-a", "messages", {"role": "assistant", "content": "earlier"}),
        ("task-b", "messages", {"role": "assistant", "content": "later"}),
    ]
    # An ordinary channel keeps the first write for a task (INSERT ... DO NOTHING).
    saver.put_writes(
        _config(checkpoint_id="cp-01"),
        [("messages", {"role": "assistant", "content": "replacement"})],
        task_id="task-a",
        task_path="path-a",
    )
    tuple_ = saver.get_tuple(_config(checkpoint_id="cp-01"))
    assert tuple_ is not None
    assert tuple_.pending_writes[0][2]["content"] == "earlier"


def test_list_orders_newest_first_and_honours_before_filter_and_limit(fake_pg):
    saver = _saver(fake_pg)
    for index, source in enumerate(("input", "loop", "loop"), start=1):
        saver.put(
            _config(),
            _checkpoint(f"cp-0{index}", count=index),
            {"source": source, "step": index},
            {},
        )
    everything = list(saver.list(_config()))
    assert [item.checkpoint["id"] for item in everything] == ["cp-03", "cp-02", "cp-01"]
    limited = list(saver.list(_config(), limit=2))
    assert [item.checkpoint["id"] for item in limited] == ["cp-03", "cp-02"]
    before = list(saver.list(_config(), before=_config(checkpoint_id="cp-03")))
    assert [item.checkpoint["id"] for item in before] == ["cp-02", "cp-01"]
    loops = list(saver.list(_config(), filter={"source": "loop"}))
    assert [item.checkpoint["id"] for item in loops] == ["cp-03", "cp-02"]
    everything_again = list(saver.list(None))
    assert len(everything_again) == 3


def test_delete_thread_removes_checkpoints_and_writes(fake_pg):
    saver = _saver(fake_pg)
    saver.put(_config(checkpoint_id="cp-01"), _checkpoint("cp-01"), {"source": "loop"}, {})
    saver.put_writes(
        _config(checkpoint_id="cp-01"), [("messages", "x")], task_id="task", task_path=""
    )
    assert fake_pg.connections[0].checkpoints
    assert fake_pg.connections[0].writes
    saver.delete_thread(THREAD)
    assert fake_pg.connections[0].checkpoints == {}
    assert fake_pg.connections[0].writes == {}
    assert saver.get_tuple(_config()) is None


def test_async_wrappers_use_the_same_store(fake_pg):
    saver = _saver(fake_pg)

    async def scenario() -> None:
        await saver.aput(_config(), _checkpoint("cp-01"), {"source": "input"}, {})
        loaded = await saver.aget_tuple(_config())
        assert loaded is not None and loaded.checkpoint["id"] == "cp-01"
        await saver.aput_writes(
            _config(checkpoint_id="cp-01"), [("messages", "hi")], task_id="task", task_path=""
        )
        with_writes = await saver.aget_tuple(_config())
        assert with_writes is not None and with_writes.pending_writes == [("task", "messages", "hi")]
        history = [item async for item in saver.alist(_config())]
        assert [item.checkpoint["id"] for item in history] == ["cp-01"]
        await saver.adelete_thread(THREAD)
        assert await saver.aget_tuple(_config()) is None

    asyncio.run(scenario())


def test_a_real_langgraph_graph_resumes_through_the_postgres_saver(fake_pg):
    from typing import TypedDict

    from langgraph.graph import END, START, StateGraph

    class State(TypedDict):
        count: int

    builder = StateGraph(State)
    builder.add_node("bump", lambda state: {"count": state["count"] + 1})
    builder.add_edge(START, "bump")
    builder.add_edge("bump", END)
    graph = builder.compile(checkpointer=_saver(fake_pg))
    config = {"configurable": {"thread_id": "thread-1"}}

    assert graph.invoke({"count": 0}, config)["count"] == 1
    state = graph.get_state(config)
    assert state.values["count"] == 1
    # The checkpoint is read back on a second call; no node runs again at END.
    assert graph.invoke(None, config)["count"] == 1


def test_metadata_is_decoded_from_both_jsonb_shapes(fake_pg):
    saver = _saver(fake_pg)
    assert saver._load_metadata({"source": "input", "step": 1}) == {
        "source": "input",
        "step": 1,
    }
    assert saver._load_metadata('{"source": "loop"}') == {"source": "loop"}
    assert saver._load_metadata(b'{"source": "update"}') == {"source": "update"}
    assert saver._load_metadata(None) == {}


def test_a_disconnect_drops_the_connection_and_the_next_call_reconnects(fake_pg, monkeypatch):
    saver = _saver(fake_pg)
    saver.setup()
    first_conn = fake_pg.connections[0]
    original_handle = first_conn.handle

    def broken(sql: str, params: Any) -> list[tuple[Any, ...]]:
        if _norm(sql).startswith("select thread_id"):
            error = psycopg.OperationalError("server closed the connection")
            raise error
        return original_handle(sql, params)

    monkeypatch.setattr(first_conn, "handle", broken)
    with pytest.raises(psycopg.OperationalError):
        saver.get_tuple(_config())
    assert first_conn.closed is True
    assert saver.conn is None
    # A fresh connection is opened and the idempotent DDL runs again.
    saver.put(_config(), _checkpoint("cp-01"), {"source": "input"}, {})
    assert len(fake_pg.connections) == 2
    assert saver.get_tuple(_config()) is not None


# ---------------------------------------------------------------------------
# checkpointer() backend selection
# ---------------------------------------------------------------------------


def test_default_backend_is_sqlite_and_cached(tmp_path):
    path = tmp_path / "flow_checkpoints.sqlite"
    assert checkpoints.resolve_backend(path) == checkpoints.BACKEND_SQLITE
    saver = checkpoints.checkpointer(path)
    assert isinstance(saver, SqliteSaver)
    assert checkpoints.checkpointer(path) is saver
    checkpoints.reset(path)
    assert checkpoints.checkpointer(path) is not saver


def test_auto_with_a_dsn_selects_postgres_without_connecting(monkeypatch):
    monkeypatch.setenv(checkpoints.DSN_ENV_VAR, DSN)
    assert checkpoints.resolve_backend() == checkpoints.BACKEND_POSTGRES
    saver = checkpoints.checkpointer()
    assert isinstance(saver, checkpoints.PostgresCheckpointSaver)
    assert saver.dsn == DSN
    assert saver.conn is None  # selection never opens a connection
    assert checkpoints.checkpointer() is saver
    checkpoints.reset()
    assert saver.conn is None


def test_backend_postgres_env_selects_postgres(monkeypatch):
    monkeypatch.setenv(checkpoints.BACKEND_ENV_VAR, "postgres")
    monkeypatch.setenv(checkpoints.DSN_ENV_VAR, DSN)
    saver = checkpoints.checkpointer()
    assert isinstance(saver, checkpoints.PostgresCheckpointSaver)
    assert saver.dsn == DSN


def test_a_postgres_uri_path_selects_postgres(monkeypatch):
    saver = checkpoints.checkpointer(DSN)
    assert isinstance(saver, checkpoints.PostgresCheckpointSaver)
    assert saver.dsn == DSN
    assert checkpoints.checkpointer(DSN) is saver


def test_backend_sqlite_wins_over_auto_dsn(tmp_path, monkeypatch):
    monkeypatch.setenv(checkpoints.BACKEND_ENV_VAR, "sqlite")
    monkeypatch.setenv(checkpoints.DSN_ENV_VAR, DSN)
    path = tmp_path / "explicit.sqlite"
    assert checkpoints.resolve_backend(path) == checkpoints.BACKEND_SQLITE
    assert isinstance(checkpoints.checkpointer(path), SqliteSaver)
    # An explicit SQLite path also beats a Postgres backend selection.
    monkeypatch.setenv(checkpoints.BACKEND_ENV_VAR, "postgres")
    assert isinstance(checkpoints.checkpointer(path), SqliteSaver)


def test_backend_postgres_without_a_dsn_is_an_operator_error(monkeypatch):
    monkeypatch.setenv(checkpoints.BACKEND_ENV_VAR, "postgres")
    with pytest.raises(ValueError, match=checkpoints.DSN_ENV_VAR):
        checkpoints.checkpointer()


def test_an_unknown_backend_value_is_rejected(monkeypatch):
    monkeypatch.setenv(checkpoints.BACKEND_ENV_VAR, "redis")
    with pytest.raises(ValueError, match=checkpoints.BACKEND_ENV_VAR):
        checkpoints.resolve_backend()


def test_reset_closes_both_backends(tmp_path, monkeypatch):
    sqlite_path = tmp_path / "flow_checkpoints.sqlite"
    sqlite_saver = checkpoints.checkpointer(sqlite_path)
    monkeypatch.setenv(checkpoints.DSN_ENV_VAR, DSN)
    postgres_saver = checkpoints.checkpointer()
    assert isinstance(postgres_saver, checkpoints.PostgresCheckpointSaver)
    checkpoints.reset()
    assert checkpoints.checkpointer(sqlite_path) is not sqlite_saver
    assert checkpoints.checkpointer() is not postgres_saver


# ---------------------------------------------------------------------------
# Event-bus transport: selection and framing
# ---------------------------------------------------------------------------


class RecordingBackend(broker.BusBackend):
    name = "recording"

    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []
        self.handlers: list[Any] = []
        self.started = 0
        self.closed = 0

    def start(self) -> None:
        self.started += 1

    def publish(self, event: dict[str, Any]) -> None:
        self.published.append(event)

    def subscribe(self, handler: Any) -> None:
        self.handlers.append(handler)

    def close(self) -> None:
        self.closed += 1


def test_memory_is_the_default_event_bus():
    backend = broker.get_bus_backend()
    assert isinstance(backend, broker.MemoryBusBackend)
    assert backend.name == "memory"


def test_broker_selects_the_postgres_transport(monkeypatch):
    monkeypatch.setenv(broker.BUS_BACKEND_ENV_VAR, "postgres")
    monkeypatch.setenv(broker.BUS_DSN_ENV_VAR, DSN)
    backend = broker.get_bus_backend(autostart=False)
    assert isinstance(backend, broker.PostgresNotifyBackend)
    assert backend.channel == broker.DEFAULT_BUS_CHANNEL
    assert backend.dsn == DSN


def test_postgres_without_a_dsn_falls_back_to_memory(monkeypatch, caplog):
    monkeypatch.setenv(broker.BUS_BACKEND_ENV_VAR, "postgres")
    with caplog.at_level("WARNING"):
        backend = broker.get_bus_backend()
    assert isinstance(backend, broker.MemoryBusBackend)
    assert any("memory backend" in record.message for record in caplog.records)


def test_unknown_bus_backend_falls_back_to_memory(monkeypatch, caplog):
    monkeypatch.setenv(broker.BUS_BACKEND_ENV_VAR, "redis")
    with caplog.at_level("WARNING"):
        backend = broker.get_bus_backend()
    assert isinstance(backend, broker.MemoryBusBackend)
    assert any("unknown" in record.message for record in caplog.records)


def test_stream_broker_publishes_to_the_transport_and_ingests_remote_events():
    transport = RecordingBackend()
    stream = broker.StreamBroker(backend=transport, autostart=False)
    event = stream.publish("conversation-1", sender="ai", text="hello")
    assert transport.published == [event]
    assert list(stream._buffers["conversation-1"]) == [event]

    remote = {
        **event,
        "id": event["id"] + 1,
        "text": "from another worker",
        "conversation_id": "conversation-1",
    }
    assert transport.handlers
    transport.handlers[0](remote)
    assert [item["text"] for item in stream._buffers["conversation-1"]] == [
        "hello",
        "from another worker",
    ]
    # A remote event is never republished (no loop between workers).
    assert transport.published == [event]
    stream.close()
    assert transport.closed == 1


def test_notify_payload_framing_round_trips(fake_pg):
    backend = broker.PostgresNotifyBackend(DSN, channel="voicenow_test_events")
    event = {
        "id": 42,
        "type": "message",
        "conversation_id": "conversation-1",
        "tenant_id": "tenant-1",
    }
    backend.publish(event)
    assert len(fake_pg.connections) == 1
    calls = fake_pg.sql("select pg_notify")
    assert len(calls) == 1
    params = calls[0][1]
    assert params[0] == "voicenow_test_events"
    origin, decoded = broker.decode_notify_payload(params[1])
    assert origin == backend._origin
    assert decoded == event
    assert len(json.dumps(decoded)) > 0


def test_own_notifications_are_ignored_and_remote_ones_are_dispatched():
    backend = broker.PostgresNotifyBackend(DSN)
    seen: list[dict[str, Any]] = []
    backend.subscribe(seen.append)
    own = broker.encode_notify_payload({"type": "message"}, origin=backend._origin)
    backend._dispatch(own)
    assert seen == []
    remote = broker.encode_notify_payload({"type": "message", "id": 1}, origin="other")
    backend._dispatch(remote)
    assert seen == [{"type": "message", "id": 1}]
    backend._dispatch("not json")
    assert seen == [{"type": "message", "id": 1}]


def test_publish_fails_open_and_keeps_a_bounded_replay_queue(fake_pg, caplog):
    fake_pg.fail = True
    backend = broker.PostgresNotifyBackend(DSN, replay_size=2)
    with caplog.at_level("WARNING"):
        for index in range(5):
            backend.publish({"type": "message", "id": index})
    assert len(backend._replay) == 2  # bounded, oldest were dropped
    assert any("local delivery continues" in record.message for record in caplog.records)

    fake_pg.fail = False
    conn = fake_pg.connect(DSN)
    backend._flush_replay(conn)
    assert len(backend._replay) == 0
    assert len(fake_pg.sql("select pg_notify")) == 2


def test_an_oversized_notification_stays_local(fake_pg, caplog):
    backend = broker.PostgresNotifyBackend(DSN)
    with caplog.at_level("WARNING"):
        backend.publish({"type": "message", "text": "x" * (broker.MAX_NOTIFY_PAYLOAD_BYTES + 10)})
    assert fake_pg.connections == []
    assert any("stays local" in record.message for record in caplog.records)


def test_notify_channel_rejects_injection_and_falls_back():
    assert broker.notify_channel("voicenow_ok_1") == "voicenow_ok_1"
    assert broker.notify_channel('bad"; drop table x') == broker.DEFAULT_BUS_CHANNEL


# ---------------------------------------------------------------------------
# sse_bus seam
# ---------------------------------------------------------------------------


def test_sse_bus_default_backend_is_memory():
    backend = sse_bus.get_bus_backend(autostart=False)
    assert isinstance(backend, broker.MemoryBusBackend)


def test_sse_bus_selects_postgres_on_its_own_channel(monkeypatch):
    monkeypatch.setenv(sse_bus.SSE_BUS_BACKEND_ENV_VAR, "postgres")
    monkeypatch.setenv(sse_bus.SSE_BUS_DSN_ENV_VAR, DSN)
    backend = sse_bus.get_bus_backend(autostart=False)
    assert isinstance(backend, broker.PostgresNotifyBackend)
    assert backend.channel == sse_bus.DEFAULT_SSE_BUS_CHANNEL


def test_push_event_publishes_to_the_backend_and_remote_events_do_not_loop():
    local = queue.Queue()
    token = sse_bus.set_queue_for_context(local)
    transport = RecordingBackend()
    sse_bus._backend = transport
    try:
        sse_bus.push_event({"type": "call_started"})
        delivered = local.get_nowait()
        assert delivered["type"] == "call_started"
        assert transport.published == [delivered]

        sse_bus._ingest_remote_event({"type": "call_started", "remote": True})
        assert local.get_nowait()["remote"] is True
        assert transport.published == [delivered]
    finally:
        sse_bus._backend = None
        sse_bus.reset_queue_for_context(token)


def test_push_event_survives_a_failing_backend(caplog):
    local = queue.Queue()
    token = sse_bus.set_queue_for_context(local)

    class BrokenBackend(RecordingBackend):
        def publish(self, event: dict[str, Any]) -> None:
            raise RuntimeError("transport down")

    sse_bus._backend = BrokenBackend()
    try:
        with caplog.at_level("WARNING"):
            sse_bus.push_event({"type": "call_started"})
        assert local.get_nowait()["type"] == "call_started"
        assert any("fail-open" in record.message for record in caplog.records)
    finally:
        sse_bus._backend = None
        sse_bus.reset_queue_for_context(token)

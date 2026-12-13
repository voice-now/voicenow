"""Transport contract for :mod:`src.control_plane.db` (psycopg, not psql).

These tests are network-free: fake driver connections prove the SQL text and
bound parameters travel through the driver API, DML never leaks command tags,
the bounded pool reuses healthy connections and discards broken ones, the
service-role transaction commits or rolls back, and the default connection
settings follow the self-hosted/Docker defaults.
"""

from __future__ import annotations

import importlib
import inspect
import time

import pytest

from src.control_plane import db as db_module

_MISSING = object()


class _FakeCursor:
    def __init__(self, columns: list[str] | None = None, rows: list[tuple] | None = None,
                 *, rowcount: int = 1, error: BaseException | None = None):
        self.description = [type("Col", (), {"name": name}) for name in columns] if columns else None
        self._rows = list(rows or [])
        self.rowcount = rowcount
        self._error = error
        self.executed: list[str] = []
        self.calls: list[tuple[str, object]] = []

    def execute(self, sql: str, params: object = _MISSING):  # noqa: ANN001, ANN201
        self.executed.append(sql)
        self.calls.append((sql, params))
        if self._error is not None:
            raise self._error

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def nextset(self) -> bool:
        return False

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None


class _FakeConnection:
    def __init__(self, cursor: _FakeCursor | None = None, *, cursor_factory=None):
        self._cursor = cursor
        self._factory = cursor_factory
        self.cursors: list[_FakeCursor] = []
        self.closed = False
        self.commits = 0
        self.rollbacks = 0
        self.committed = False
        self.rolled_back = False
        self.connect_kwargs: dict = {}

    def cursor(self):
        if self._factory is not None:
            cursor = self._factory()
            self.cursors.append(cursor)
            return cursor
        return self._cursor

    def commit(self):
        self.commits += 1
        self.committed = True

    def rollback(self):
        self.rollbacks += 1
        self.rolled_back = True

    def close(self):
        self.closed = True


def _install(monkeypatch, cursor: _FakeCursor) -> _FakeConnection:
    """Patch ``_connect`` (the documented test seam): the pool is bypassed."""
    conn = _FakeConnection(cursor)

    def fake_connect(**kwargs):  # noqa: ANN003, ANN202
        assert "psql" not in str(kwargs)
        conn.connect_kwargs = kwargs
        return conn

    monkeypatch.setattr(db_module, "_connect", fake_connect)
    return conn


def _driver(monkeypatch, *, rows: list[tuple] | None = None, columns: list[str] | None = None,
            rowcount: int = 1) -> list[_FakeConnection]:
    """Patch the low-level driver opener, keeping the pool in the path."""
    opened: list[_FakeConnection] = []

    def opener(**kwargs):  # noqa: ANN003, ANN202
        def factory() -> _FakeCursor:
            return _FakeCursor(columns=columns or ["v"], rows=rows if rows is not None else [(1,)],
                               rowcount=rowcount)

        conn = _FakeConnection(cursor_factory=factory)
        conn.connect_kwargs = kwargs
        opened.append(conn)
        return conn

    monkeypatch.setattr(db_module, "_open_connection", opener)
    return opened


@pytest.fixture(autouse=True)
def _isolated_pool(monkeypatch):
    """Every test starts and ends with no pooled connections or pool env."""
    db_module.close_pool()
    for name in ("DB_POOL_MIN", "DB_POOL_MAX", "DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    yield
    db_module.close_pool()


def test_module_uses_no_subprocess():
    source = inspect.getsource(db_module)
    assert "subprocess" not in source
    assert "psql:" not in source
    assert "psycopg" in source


def test_sql_literal_escapes_single_quotes():
    assert db_module.sql_literal(None) == "NULL"
    assert db_module.sql_literal("O'Brien") == "'O''Brien'"
    assert db_module.sql_literal("a'; drop table tenants; --") == "'a''; drop table tenants; --'"
    assert db_module.sql_literal(True) == "true"
    assert db_module.sql_literal(False) == "false"
    assert db_module.sql_literal(42) == "42"
    assert db_module.sql_literal(3.5) == "3.5"


def test_dml_returns_empty_string_without_command_tag(monkeypatch):
    cursor = _FakeCursor(columns=None)
    _install(monkeypatch, cursor)

    out = db_module.psql("INSERT INTO public.tenants (id) VALUES ('x')")

    assert out == ""
    assert "INSERT 0 1" not in out
    assert cursor.executed == ["INSERT INTO public.tenants (id) VALUES ('x')"]
    assert cursor.calls == [("INSERT INTO public.tenants (id) VALUES ('x')", _MISSING)]


def test_select_tuples_only_renders_rows_without_header(monkeypatch):
    cursor = _FakeCursor(columns=["a", "b"], rows=[(1, None), (2, "x")])
    _install(monkeypatch, cursor)

    assert db_module.psql("SELECT a, b FROM t", tuples_only=True) == "1|\n2|x"


def test_psql_binds_params_and_still_returns_text(monkeypatch):
    cursor = _FakeCursor(columns=["a"], rows=[("x",)])
    _install(monkeypatch, cursor)

    out = db_module.psql("SELECT a FROM t WHERE a = %s", tuples_only=True, params=("x",))

    assert out == "x"
    assert cursor.calls == [("SELECT a FROM t WHERE a = %s", ("x",))]


def test_service_query_returns_payload_without_transaction_tags(monkeypatch):
    cursor = _FakeCursor(columns=["v"], rows=[("1",)])
    conn = _install(monkeypatch, cursor)

    out = db_module.psql_service("SELECT 1 AS v")

    assert out == "1"
    assert "BEGIN" not in out and "COMMIT" not in out and "SET" not in out
    assert cursor.executed[0] == "SET LOCAL ROLE service_role"
    assert conn.committed is True
    assert conn.closed is True


def test_service_query_binds_params(monkeypatch):
    cursor = _FakeCursor(columns=["v"], rows=[("1",)])
    conn = _install(monkeypatch, cursor)

    out = db_module.psql_service("SELECT count(*) FROM t WHERE id = %s", ("id-1",))

    assert out == "1"
    assert cursor.executed == ["SET LOCAL ROLE service_role", "SELECT count(*) FROM t WHERE id = %s"]
    assert cursor.calls[1] == ("SELECT count(*) FROM t WHERE id = %s", ("id-1",))
    assert conn.committed is True


def test_timeout_budget_is_validated(monkeypatch):
    cursor = _FakeCursor(columns=None)
    _install(monkeypatch, cursor)
    with pytest.raises(ValueError):
        db_module.psql("SELECT 1", timeout_s=0)


def test_database_url_takes_precedence(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/app")
    assert db_module.connection_params() == {"conninfo": "postgresql://u:p@db:5432/app"}


def test_default_port_is_standard_postgres(monkeypatch):
    import dotenv

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_DB_PORT", raising=False)
    monkeypatch.delenv("POSTGRES_PORT", raising=False)
    # `db` calls load_dotenv() at import, which walks up from its own file to the
    # repo-root `.env` — a developer `.env` there would inject the compose port.
    # Neutralise the loader so the test asserts the code default.
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    reloaded = importlib.reload(db_module)
    try:
        assert reloaded.DB_PORT == "5432"
        assert reloaded.connection_params()["port"] == 5432
    finally:
        importlib.reload(db_module)


def test_port_prefers_supabase_env_then_postgres(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SUPABASE_DB_PORT", "6543")
    monkeypatch.setenv("POSTGRES_PORT", "7777")
    assert db_module.connection_params()["port"] == 6543
    monkeypatch.delenv("SUPABASE_DB_PORT")
    assert db_module.connection_params()["port"] == 7777


def test_json_cells_are_serialized_as_json_text():
    # psycopg returns json/jsonb columns as Python objects; the transport must
    # render them as JSON text (like psql -A) so callers can json.loads() them.
    row = db_module._format_row(({"tenant_id": "t1"}, [1, 2], None))
    assert row == '{"tenant_id":"t1"}|[1,2]|'


# ---------------------------------------------------------------------------
# Parameterized API
# ---------------------------------------------------------------------------


def test_parameterized_queries_bind_values_and_never_interpolate(monkeypatch):
    cursor = _FakeCursor(columns=["v"], rows=[(5,)])
    _install(monkeypatch, cursor)

    assert db_module.query_rows("SELECT v FROM t WHERE v = %s", (5,)) == [(5,)]
    assert db_module.query_one("SELECT v FROM t WHERE v = %s", (6,)) == (5,)
    assert db_module.query_json("SELECT v FROM t WHERE v = %s", (7,)) == 5
    assert db_module.execute("UPDATE t SET v = %s WHERE id = %s", (8, "id-1")) == 1

    assert cursor.calls == [
        ("SELECT v FROM t WHERE v = %s", (5,)),
        ("SELECT v FROM t WHERE v = %s", (6,)),
        ("SELECT v FROM t WHERE v = %s", (7,)),
        ("UPDATE t SET v = %s WHERE id = %s", (8, "id-1")),
    ]
    assert all(str(call[0]).count("%s") == len(call[1]) for call in cursor.calls if call[1] is not _MISSING)


def test_no_params_sends_the_sql_text_untouched(monkeypatch):
    cursor = _FakeCursor(columns=["v"], rows=[(1,)])
    _install(monkeypatch, cursor)

    db_module.psql("SELECT '100%' AS v")

    assert cursor.calls == [("SELECT '100%' AS v", _MISSING)]


def test_query_json_parses_text_and_uses_the_default(monkeypatch):
    cursor = _FakeCursor(columns=["v"], rows=[('{"tenant_id": "t1"}',)])
    _install(monkeypatch, cursor)
    assert db_module.query_json("SELECT payload FROM t") == {"tenant_id": "t1"}

    cursor = _FakeCursor(columns=["v"], rows=[])
    _install(monkeypatch, cursor)
    assert db_module.query_json("SELECT payload FROM t", default={"none": True}) == {"none": True}

    cursor = _FakeCursor(columns=["v"], rows=[("not json",)])
    _install(monkeypatch, cursor)
    assert db_module.query_json("SELECT payload FROM t", default="fallback") == "fallback"


def test_execute_reports_the_affected_row_count(monkeypatch):
    cursor = _FakeCursor(columns=None, rowcount=3)
    _install(monkeypatch, cursor)
    assert db_module.execute("UPDATE t SET v = %s", (1,)) == 3

    cursor = _FakeCursor(columns=None, rowcount=-1)
    _install(monkeypatch, cursor)
    assert db_module.execute("CREATE TABLE t (id int)") == 0


# ---------------------------------------------------------------------------
# Pool lifecycle
# ---------------------------------------------------------------------------


def test_pool_reuses_healthy_connections_across_calls(monkeypatch):
    opened = _driver(monkeypatch)

    assert db_module.psql("SELECT 1", tuples_only=True) == "1"
    assert db_module.psql("SELECT 2", tuples_only=True) == "1"

    assert len(opened) == 1
    conn = opened[0]
    assert conn.connect_kwargs.get("autocommit") is False
    assert conn.commits == 2
    assert conn.rollbacks == 2  # released connections are rolled back/reset
    assert [cursor.executed for cursor in conn.cursors] == [["SELECT 1"], ["SELECT 2"]]
    stats = db_module.pool_stats()
    assert stats["idle"] == 1 and stats["in_use"] == 0 and stats["created"] == 1


def test_pool_binds_params_for_parameterized_queries(monkeypatch):
    opened = _driver(monkeypatch, rows=[(7,)])

    assert db_module.query_one("SELECT v FROM t WHERE v = %s", (7,)) == (7,)
    assert db_module.query_one("SELECT v FROM t WHERE v = %s", (8,)) == (7,)

    assert len(opened) == 1
    assert opened[0].cursors[0].calls == [("SELECT v FROM t WHERE v = %s", (7,))]
    assert opened[0].cursors[1].calls == [("SELECT v FROM t WHERE v = %s", (8,))]


def test_pool_stats_report_a_checked_out_connection(monkeypatch):
    opened = _driver(monkeypatch)

    with db_module._borrow_conn() as conn:
        assert conn is opened[0]
        stats = db_module.pool_stats()
        assert stats["in_use"] == 1 and stats["idle"] == 0

    stats = db_module.pool_stats()
    assert stats["in_use"] == 0 and stats["idle"] == 1


def test_pool_discards_a_broken_connection_on_error(monkeypatch):
    opened: list[_FakeConnection] = []
    broken = {"on": True}

    def opener(**kwargs):  # noqa: ANN003, ANN202
        def factory() -> _FakeCursor:
            error = RuntimeError("connection lost") if broken["on"] else None
            return _FakeCursor(columns=["v"], rows=[(1,)], error=error)

        conn = _FakeConnection(cursor_factory=factory)
        conn.connect_kwargs = kwargs
        opened.append(conn)
        return conn

    monkeypatch.setattr(db_module, "_open_connection", opener)

    with pytest.raises(db_module.DatabaseError):
        db_module.query_one("SELECT 1")

    assert opened[0].rolled_back is True
    assert opened[0].closed is True
    assert db_module.pool_stats()["idle"] == 0

    broken["on"] = False
    assert db_module.query_one("SELECT 1") == (1,)
    assert len(opened) == 2
    assert db_module.pool_stats()["idle"] == 1


def test_pool_discards_a_connection_that_closed_while_idle(monkeypatch):
    opened = _driver(monkeypatch)
    assert db_module.psql("SELECT 1", tuples_only=True) == "1"

    opened[0].closed = True  # the server dropped it while it sat in the pool
    assert db_module.psql("SELECT 1", tuples_only=True) == "1"

    assert len(opened) == 2
    assert db_module.pool_stats()["created"] == 1


def test_pool_is_keyed_by_the_statement_budget(monkeypatch):
    opened = _driver(monkeypatch)

    assert db_module.psql("SELECT 1", tuples_only=True) == "1"
    assert db_module.psql("SELECT 1", tuples_only=True, timeout_s=1) == "1"

    # A tighter per-call budget must not reuse a connection whose PGOPTIONS
    # statement_timeout was opened for a different budget.
    assert len(opened) == 2
    assert len(db_module.pool_stats()["pools"]) == 2


def test_psql_service_shares_the_pool_with_bound_params(monkeypatch):
    opened = _driver(monkeypatch, rows=[("1",)])

    out = db_module.psql_service("SELECT 1 AS v WHERE %s = %s", (1, 1))

    assert out == "1"
    assert len(opened) == 1
    cursor = opened[0].cursors[0]
    assert cursor.executed == ["SET LOCAL ROLE service_role", "SELECT 1 AS v WHERE %s = %s"]
    assert cursor.calls[1] == ("SELECT 1 AS v WHERE %s = %s", (1, 1))
    assert opened[0].commits == 1
    assert db_module.pool_stats()["idle"] == 1


def test_pool_key_follows_resolved_connection_parameters(monkeypatch):
    opened = _driver(monkeypatch)

    assert db_module.psql("SELECT 1", tuples_only=True) == "1"
    monkeypatch.setenv("SUPABASE_DB_HOST", "db2.internal")
    assert db_module.psql("SELECT 1", tuples_only=True) == "1"

    assert len(opened) == 2
    labels = [pool["key"] for pool in db_module.pool_stats()["pools"]]
    assert "postgres@db2.internal:5432/postgres" in labels
    assert all("password" not in label for label in labels)


def test_pool_is_bypassed_when_connect_is_patched(monkeypatch):
    opened = _driver(monkeypatch)  # would be used if the pool stayed active
    cursor = _FakeCursor(columns=["v"], rows=[(1,)])
    conn = _install(monkeypatch, cursor)

    assert db_module.query_one("SELECT 1") == (1,)

    assert conn.closed is True
    assert db_module.pool_stats()["pools"] == []
    assert opened == []


def test_pool_wait_is_bounded_by_the_caller_timeout(monkeypatch):
    monkeypatch.setenv("DB_POOL_MAX", "1")
    monkeypatch.setattr(db_module, "DB_STATEMENT_TIMEOUT_MS", 100)
    _driver(monkeypatch)

    started = time.monotonic()
    with db_module._borrow_conn():
        with pytest.raises(db_module.DatabaseTimeoutError):
            db_module.psql("SELECT 1", tuples_only=True)

    assert time.monotonic() - started < 2.0


def test_pool_min_prefills_idle_connections(monkeypatch):
    monkeypatch.setenv("DB_POOL_MIN", "2")
    opened = _driver(monkeypatch)

    assert db_module.psql("SELECT 1", tuples_only=True) == "1"

    assert len(opened) == 2
    stats = db_module.pool_stats()
    assert stats["idle"] == 2 and stats["created"] == 2
    assert stats["pools"][0]["min"] == 2


def test_pool_min_never_exceeds_max(monkeypatch):
    monkeypatch.setenv("DB_POOL_MIN", "5")
    monkeypatch.setenv("DB_POOL_MAX", "2")
    opened = _driver(monkeypatch)

    assert db_module.psql("SELECT 1", tuples_only=True) == "1"

    assert len(opened) == 2
    assert db_module.pool_stats()["pools"][0]["max"] == 2


def test_pool_stats_and_close_pool(monkeypatch):
    opened = _driver(monkeypatch)
    assert db_module.psql("SELECT 1", tuples_only=True) == "1"

    stats = db_module.pool_stats()
    assert stats["idle"] == 1 and stats["created"] == 1
    label = stats["pools"][0]["key"]
    assert "@" in label and "/" in label and "conninfo" != label

    db_module.close_pool()

    assert opened[0].closed is True
    assert db_module.pool_stats() == {"pools": [], "idle": 0, "in_use": 0, "created": 0, "max": 0}

    # A later call opens a fresh pool instead of reusing the closed one.
    assert db_module.psql("SELECT 1", tuples_only=True) == "1"
    assert len(opened) == 2


def test_close_pool_discards_a_checked_out_connection_on_return(monkeypatch):
    opened = _driver(monkeypatch)

    with db_module._borrow_conn() as conn:
        db_module.close_pool()
        assert db_module.pool_stats()["pools"] == []

    assert conn is opened[0]
    assert conn.closed is True


# ---------------------------------------------------------------------------
# service_role transaction
# ---------------------------------------------------------------------------


def test_service_apis_bind_params_and_commit(monkeypatch):
    cursor = _FakeCursor(columns=["v"], rows=[({"a": 1},)])
    conn = _install(monkeypatch, cursor)

    assert db_module.query_service_rows("SELECT v FROM t WHERE id = %s", ("id-1",)) == [({"a": 1},)]
    assert db_module.query_service_one("SELECT v FROM t WHERE id = %s", ("id-2",)) == ({"a": 1},)
    assert db_module.query_service_json("SELECT v FROM t WHERE id = %s", ("id-3",)) == {"a": 1}
    assert db_module.execute_service("UPDATE t SET v = %s WHERE id = %s", (1, "id-4")) == 1

    assert cursor.executed == [
        "SET LOCAL ROLE service_role",
        "SELECT v FROM t WHERE id = %s",
        "SET LOCAL ROLE service_role",
        "SELECT v FROM t WHERE id = %s",
        "SET LOCAL ROLE service_role",
        "SELECT v FROM t WHERE id = %s",
        "SET LOCAL ROLE service_role",
        "UPDATE t SET v = %s WHERE id = %s",
    ]
    assert cursor.calls[1] == ("SELECT v FROM t WHERE id = %s", ("id-1",))
    assert cursor.calls[3] == ("SELECT v FROM t WHERE id = %s", ("id-2",))
    assert cursor.calls[5] == ("SELECT v FROM t WHERE id = %s", ("id-3",))
    assert cursor.calls[7] == ("UPDATE t SET v = %s WHERE id = %s", (1, "id-4"))
    assert conn.committed is True
    assert conn.closed is True


def test_service_query_uses_the_pool_and_commits(monkeypatch):
    opened = _driver(monkeypatch, rows=[(1,)])

    assert db_module.query_service_one("SELECT 1 WHERE %s = %s", (1, 1)) == (1,)

    assert len(opened) == 1
    cursor = opened[0].cursors[0]
    assert cursor.executed[0] == "SET LOCAL ROLE service_role"
    assert cursor.calls[1] == ("SELECT 1 WHERE %s = %s", (1, 1))
    assert opened[0].commits == 1
    assert db_module.pool_stats()["idle"] == 1


def test_service_failure_rolls_back_and_discards_the_connection(monkeypatch):
    opened: list[_FakeConnection] = []
    broken = {"on": True}

    def opener(**kwargs):  # noqa: ANN003, ANN202
        def factory() -> _FakeCursor:
            error = RuntimeError("boom") if broken["on"] else None
            return _FakeCursor(columns=["v"], rows=[(1,)], error=error)

        conn = _FakeConnection(cursor_factory=factory)
        conn.connect_kwargs = kwargs
        opened.append(conn)
        return conn

    monkeypatch.setattr(db_module, "_open_connection", opener)

    with pytest.raises(db_module.DatabaseError):
        db_module.execute_service("UPDATE t SET v = %s", (1,))

    assert opened[0].rolled_back is True
    assert opened[0].closed is True
    assert db_module.pool_stats()["idle"] == 0

    broken["on"] = False
    assert db_module.query_service_one("SELECT 1") == (1,)
    assert len(opened) == 2


def test_service_statement_timeout_is_classified(monkeypatch):
    class QueryCanceled(Exception):
        pass

    cursor = _FakeCursor(columns=None, error=QueryCanceled("canceling statement due to statement timeout"))
    _install(monkeypatch, cursor)

    with pytest.raises(db_module.DatabaseTimeoutError):
        db_module.query_service_rows("SELECT 1")

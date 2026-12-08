"""Transport contract for :mod:`src.control_plane.db` (psycopg, not psql).

These tests are network-free: a fake psycopg connection proves the SQL text is
sent through the driver API, DML never leaks command tags, and the default
connection settings follow the self-hosted/Docker defaults.
"""

from __future__ import annotations

import importlib
import inspect

import pytest

from src.control_plane import db as db_module


class _FakeCursor:
    def __init__(self, columns: list[str] | None = None, rows: list[tuple] | None = None):
        self.description = [type("Col", (), {"name": name}) for name in columns] if columns else None
        self._rows = rows or []
        self.executed: list[str] = []

    def execute(self, sql: str, params=None):  # noqa: ANN001, ANN201
        self.executed.append(sql)

    def fetchall(self):
        return list(self._rows)

    def nextset(self) -> bool:
        return False

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None


class _FakeConnection:
    def __init__(self, cursor: _FakeCursor):
        self._cursor = cursor
        self.closed = False
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


def _install(monkeypatch, cursor: _FakeCursor) -> _FakeConnection:
    conn = _FakeConnection(cursor)

    def fake_connect(**kwargs):  # noqa: ANN003, ANN202
        assert "psql" not in str(kwargs)
        return conn

    monkeypatch.setattr(db_module, "_connect", fake_connect)
    return conn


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


def test_select_tuples_only_renders_rows_without_header(monkeypatch):
    cursor = _FakeCursor(columns=["a", "b"], rows=[(1, None), (2, "x")])
    _install(monkeypatch, cursor)

    assert db_module.psql("SELECT a, b FROM t", tuples_only=True) == "1|\n2|x"


def test_service_query_returns_payload_without_transaction_tags(monkeypatch):
    cursor = _FakeCursor(columns=["v"], rows=[("1",)])
    conn = _install(monkeypatch, cursor)

    out = db_module.psql_service("SELECT 1 AS v")

    assert out == "1"
    assert "BEGIN" not in out and "COMMIT" not in out and "SET" not in out
    assert cursor.executed[0] == "SET LOCAL ROLE service_role"
    assert conn.committed is True
    assert conn.closed is True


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

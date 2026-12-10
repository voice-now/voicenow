"""Baseline environment hygiene for the extracted core suite.

``src/*`` calls ``load_dotenv(.env)`` at import. Without clearing the developer's
``SUPABASE_URL`` the JWT middleware would suddenly enforce bearer tokens on all
``/api/*`` routes, so business-logic tests are designed to run in explicit
dev-open mode. Tests that exercise auth set the variable through ``monkeypatch``
themselves.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _clean_baseline_env(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("TENANT_ID", raising=False)
    # Explicit local dev-open mode: the JWT middleware is bypassed.
    monkeypatch.setenv("ALLOW_OPEN_API", "1")
    # No commercial prelaunch gate in the open-source core.
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    # A developer `.env` (loaded by `src/*` at import) must not change behaviour:
    # AGENT_TZ silently flips the hours evaluator and spoken-date resolution,
    # and the DB port variables leak into connection-parameter tests.
    for _var in (
        "AGENT_TZ",
        "DATABASE_URL",
        "SUPABASE_DB_PORT",
        "POSTGRES_PORT",
        # The timer store is process-wide; a developer's path must not let a
        # test conversation end and delete real pending timers.
        "FLOW_TIMERS_PATH",
        # The cross-process turn guard is a real SQLite claim row too; the
        # fixture below points every test at its own temporary file.
        "FLOW_TURN_LOCK_PATH",
    ):
        monkeypatch.delenv(_var, raising=False)


@pytest.fixture(autouse=True)
def _flow_turn_lock_store(_clean_baseline_env, tmp_path, monkeypatch):
    """Keep the turn guard's claim row out of the repo and out of other tests."""
    monkeypatch.setenv(
        "FLOW_TURN_LOCK_PATH", str(tmp_path / "flow_turn_locks.sqlite")
    )
    yield
    from src.flow.graph import locks

    locks.reset()


@pytest.fixture(autouse=True)
def _kb_lookup_cache_isolated():
    """Reset process-global KB caches so tenant data cannot leak across tests."""
    try:
        import src.storage.rag as rag_mod
        import src.tools as tools_mod
    except Exception:  # noqa: BLE001 - optional modules
        yield
        return
    tools_mod._KB_LOOKUP_CACHE.clear()
    rag_mod._KB_TOKEN_CACHE.clear()
    yield
    tools_mod._KB_LOOKUP_CACHE.clear()
    rag_mod._KB_TOKEN_CACHE.clear()


@pytest.fixture(autouse=True)
def _no_audit_writes(request, monkeypatch):
    """App-level tests must never file real audit rows.

    ``tests/test_audit_log.py`` drives the writer itself and is exempt.
    """
    if request.module.__name__.endswith("test_audit_log"):
        return
    from src import audit as mod

    monkeypatch.setattr(mod, "_submit", lambda *a, **k: None)

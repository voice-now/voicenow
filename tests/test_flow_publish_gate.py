"""Flow publishing has no consent gate in the self-hosted open-source core.

The baseline schema and the publish RPCs no longer check a consent row, and
0016 upgrades existing databases by redefining those RPCs before dropping the
legacy consent objects.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = ROOT / "migrations"
BASELINE = MIGRATIONS / "0001_init.sql"
INBOX_MIGRATION = MIGRATIONS / "0007_inbox_ai_first.sql"
DROP_MIGRATION = MIGRATIONS / "0016_drop_consents.sql"

PUBLISH_FUNCTIONS = (
    "publish_agent_config",
    "begin_console_agent_publish",
    "finish_console_agent_publish",
)


def _function_sql(text: str, name: str) -> str:
    start = text.lower().index(f"create or replace function public.{name}(")
    end = text.index("$$;", start) + 3
    return text[start:end].lower()


def test_baseline_has_no_consent_objects_or_publish_gate():
    sql = BASELINE.read_text(encoding="utf-8").lower()
    for forbidden in (
        "public.consents",
        "public.ai_inbox_consent",
        "public.has_current_consent",
        "public.current_consent_versions",
        "consent_required",
    ):
        assert forbidden not in sql, f"0001_init.sql still contains {forbidden}"
    for name in PUBLISH_FUNCTIONS:
        assert "has_current_consent" not in _function_sql(sql, name)


def test_0007_only_keeps_the_inbox_state_machine():
    sql = INBOX_MIGRATION.read_text(encoding="utf-8").lower()
    assert "create or replace function public.whatsapp_channel_bound" not in sql
    assert "create or replace function public.has_current_consent" not in sql
    assert "add column if not exists state text" in sql
    assert "add column if not exists assignee_id uuid" in sql
    assert "add column if not exists waiting_since timestamptz" in sql
    assert "add column if not exists closed_at timestamptz" in sql
    assert "check (state in ('ai_handling','needs_human','human','closed'))" in sql


def test_0016_drops_legacy_consent_objects_idempotently_and_keeps_unrelated_tables():
    sql = DROP_MIGRATION.read_text(encoding="utf-8").lower()
    assert "schema_migrations" not in sql
    for statement in (
        "drop table if exists public.ai_inbox_consent_evidence",
        "drop table if exists public.ai_inbox_consent_revocations",
        "drop table if exists public.consents",
        "drop sequence if exists public.ai_inbox_consent_event_sequence",
        "drop function if exists public.ai_inbox_consent_compare_write(",
        "drop function if exists public.ai_inbox_consent_owner_guard()",
        "drop function if exists public.ai_inbox_invalidate_on_owner_change()",
        "drop function if exists public.has_current_consent(uuid, uuid)",
        "drop function if exists public.current_consent_versions()",
        "drop function if exists public.whatsapp_channel_bound(uuid)",
        "drop trigger if exists ai_inbox_invalidate_on_owner_change on public.tenants",
    ):
        assert statement in sql, f"0016 is missing: {statement}"
    for unrelated in ("public.tenants;", "public.profiles;", "public.inbox_threads;", "public.channel_bindings;"):
        assert f"drop table if exists {unrelated}" not in sql
    # The publish RPCs must be redefined without the consent predicate before
    # the helper is dropped, or existing installs would fail on publish.
    for name in PUBLISH_FUNCTIONS:
        body = _function_sql(sql, name)
        assert "has_current_consent" not in body
        assert "consent_required" not in body
        assert "create or replace function" in body

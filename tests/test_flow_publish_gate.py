"""Flow publishing must not demand a WhatsApp consent row on a web-chat-only install.

The gate is a SQL function because every publish path (the console RPC and the
direct RPC) is guarded by ``has_current_consent``. These tests pin the contract
of the migration that changed it.
"""

from __future__ import annotations

from pathlib import Path

MIGRATION = Path(__file__).resolve().parent.parent / "migrations" / "0007_inbox_ai_first.sql"


def test_publish_gate_is_scoped_to_the_bound_whatsapp_channel():
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    assert "create or replace function public.whatsapp_channel_bound" in sql
    assert "from public.meta_channels" in sql
    assert "from public.channel_bindings" in sql
    # The decisive rule: without a WhatsApp binding there is nothing to consent to.
    assert "when not public.whatsapp_channel_bound(p_tenant) then true" in sql


def test_publish_still_requires_the_current_consent_tuple_when_whatsapp_is_bound():
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    assert "c.kind = 'whatsapp_link'" in sql
    assert "c.doc_version = v.doc_version" in sql
    assert "c.terms_version = v.terms_version" in sql
    assert "c.privacy_version = v.privacy_version" in sql


def test_state_machine_columns_and_backfill_are_additive():
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    assert "add column if not exists state text" in sql
    assert "add column if not exists assignee_id uuid" in sql
    assert "add column if not exists waiting_since timestamptz" in sql
    assert "add column if not exists closed_at timestamptz" in sql
    assert "check (state in ('ai_handling','needs_human','human','closed'))" in sql

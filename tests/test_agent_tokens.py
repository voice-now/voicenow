"""Agent tokens: minted once, stored hashed, scoped, revocable, rate limited."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException

from src import agent_tokens

TENANT = "11111111-1111-1111-1111-111111111111"
TOKEN_ID = "22222222-2222-2222-2222-222222222222"


@pytest.fixture(autouse=True)
def _clean_limits():
    agent_tokens.reset_rate_limits()
    yield
    agent_tokens.reset_rate_limits()


def _row(**overrides):
    row = {
        "id": TOKEN_ID,
        "name": "Claude Code",
        "token_hint": "abcd1234",
        "scopes": ["read", "channels:write"],
        "created_at": "2026-12-09T10:00:00+00:00",
        "expires_at": None,
        "revoked_at": None,
        "last_used_at": None,
    }
    row.update(overrides)
    return row


def test_new_token_defaults_to_read_and_channels_write():
    raw = agent_tokens.mint_token()
    assert raw.startswith("vna_")
    assert agent_tokens.valid_token_shape(raw)
    # 32 random bytes -> 43 url-safe characters, no padding.
    assert len(raw) == len("vna_") + 43
    assert agent_tokens.default_scopes() == ["read", "channels:write"]
    assert agent_tokens.available_scopes() == ["read", "channels:write", "flows:publish"]


def test_tokens_are_unique_and_hint_is_not_the_value():
    first = agent_tokens.mint_token()
    second = agent_tokens.mint_token()
    assert first != second
    assert agent_tokens.token_hint(first) != first
    assert len(agent_tokens.token_hint(first)) == 8


def test_create_stores_only_the_hash(monkeypatch):
    seen: list[str] = []

    def fake_query(sql: str) -> str:
        seen.append(sql)
        return json.dumps(_row(scopes=["read", "flows:publish"]))

    monkeypatch.setattr(agent_tokens.meta_channel, "query", fake_query)
    plain, row = agent_tokens.create(
        TENANT, name="Codex", scopes=["read", "flows:publish"], expires_in_days=30
    )
    sql = "\n".join(seen)
    assert plain not in sql
    assert agent_tokens.hash_token(plain).encode().hex() in sql
    assert "interval '30 days'" in sql
    assert row["scopes"] == ["read", "flows:publish"]
    assert "token" not in row  # public row never carries the plain value


def test_create_rejects_unknown_scope_and_bad_name():
    with pytest.raises(HTTPException) as exc:
        agent_tokens.normalize_scopes(["admin"])
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException):
        agent_tokens.normalize_name("")
    assert agent_tokens.expiry_days(0) is None
    with pytest.raises(HTTPException):
        agent_tokens.expiry_days(-1)
    with pytest.raises(HTTPException):
        agent_tokens.expiry_days(400)


def _verify_row(**overrides):
    row = {
        "tenant_id": TENANT,
        "token_id": TOKEN_ID,
        "name": "Claude Code",
        "scopes": ["read", "channels:write"],
        "expires_at": None,
    }
    row.update(overrides)
    return row


def _verify_query(row: dict):
    def fake_query(sql: str) -> str:
        if "agent_tokens" in sql and "token_hash=" in sql:
            return json.dumps(row)
        return ""

    return fake_query


def test_verify_resolves_tenant_and_scopes(monkeypatch):
    raw = agent_tokens.mint_token()
    monkeypatch.setattr(agent_tokens.meta_channel, "query", _verify_query(_verify_row()))
    identity = agent_tokens.verify(raw)
    assert identity is not None
    assert identity.tenant_id == TENANT
    assert identity.token_id == TOKEN_ID
    assert identity.has_scope("read") and identity.has_scope("channels:write")
    assert not identity.has_scope("flows:publish")


def test_verify_rejects_expired_token(monkeypatch):
    raw = agent_tokens.mint_token()
    past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    monkeypatch.setattr(agent_tokens.meta_channel, "query", _verify_query(_verify_row(expires_at=past)))
    assert agent_tokens.verify(raw) is None


def test_verify_rejects_revoked_and_unknown_tokens(monkeypatch):
    raw = agent_tokens.mint_token()
    # A revoked token is filtered by the SQL predicate itself.
    monkeypatch.setattr(agent_tokens.meta_channel, "query", lambda sql: "null")
    assert agent_tokens.verify(raw) is None
    assert agent_tokens.verify("vna_not-a-real-token-value-0000") is None
    assert agent_tokens.verify("Bearer something") is None
    assert agent_tokens.verify("") is None


def test_verify_fails_closed_on_unreadable_expiry(monkeypatch):
    raw = agent_tokens.mint_token()
    monkeypatch.setattr(
        agent_tokens.meta_channel, "query", _verify_query(_verify_row(expires_at="not-a-timestamp"))
    )
    assert agent_tokens.verify(raw) is None


def test_verify_surfaces_database_failure_as_503(monkeypatch):
    raw = agent_tokens.mint_token()

    def broken(sql: str) -> str:
        raise HTTPException(503, "store unavailable")

    monkeypatch.setattr(agent_tokens.meta_channel, "query", broken)
    with pytest.raises(HTTPException) as exc:
        agent_tokens.verify(raw)
    assert exc.value.status_code == 503


def test_touch_is_at_most_once_per_minute_and_best_effort(monkeypatch):
    calls: list[str] = []

    def fake_query(sql: str) -> str:
        calls.append(sql)
        return ""

    monkeypatch.setattr(agent_tokens.meta_channel, "query", fake_query)
    identity = agent_tokens.AgentIdentity(
        tenant_id=TENANT, token_id=TOKEN_ID, name="x", scopes=("read",)
    )
    agent_tokens.touch(identity)
    assert "last_used_at < now() - interval '1 minute'" in calls[0]

    def boom(sql: str) -> str:
        raise RuntimeError("db down")

    monkeypatch.setattr(agent_tokens.meta_channel, "query", boom)
    agent_tokens.touch(identity)  # must not raise


def test_audit_row_carries_no_token_material(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(agent_tokens.meta_channel, "query", lambda sql: seen.append(sql) or "")
    agent_tokens.record_call(TENANT, TOKEN_ID, "voicenow_webhook_settings", "ok")
    sql = seen[0]
    assert "agent_token_audit" in sql
    assert TENANT in sql and TOKEN_ID in sql
    assert "voicenow_webhook_settings".encode().hex() in sql
    assert "ok".encode().hex() in sql
    # No value that could be a token: the only quoted strings are tool/outcome.
    assert "vna_" not in sql
    assert "Bearer" not in sql


def test_audit_never_raises(monkeypatch):
    def boom(sql: str) -> str:
        raise RuntimeError("db down")

    monkeypatch.setattr(agent_tokens.meta_channel, "query", boom)
    agent_tokens.record_call(TENANT, TOKEN_ID, "voicenow_channel_status", "error")
    agent_tokens.record_call(TENANT, None, "voicenow_channel_status", "denied")


def test_revoke_is_scoped_to_the_tenant(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(agent_tokens.meta_channel, "query", lambda sql: seen.append(sql) or "null")
    assert agent_tokens.revoke(TENANT, TOKEN_ID) is None
    assert TENANT in seen[0] and TOKEN_ID in seen[0]
    with pytest.raises(ValueError):
        agent_tokens.revoke(TENANT, "not-a-uuid")


def test_rate_limit_is_per_token_and_reports_limit(monkeypatch):
    monkeypatch.setenv("MCP_RATE_LIMIT_PER_MINUTE", "3")
    assert agent_tokens.rate_limit() == 3
    assert [agent_tokens.rate_limit_ok("a") for _ in range(4)] == [True, True, True, False]
    # A different token keeps its own window.
    assert agent_tokens.rate_limit_ok("b") is True
    assert agent_tokens.rate_limit_ok("a", limit=5) is True


def test_rate_limit_ignores_garbage_env(monkeypatch):
    monkeypatch.setenv("MCP_RATE_LIMIT_PER_MINUTE", "not-a-number")
    assert agent_tokens.rate_limit() == agent_tokens.DEFAULT_RATE_LIMIT

"""The self-hosted OSS core has no WhatsApp/AI Inbox consent gate, route or record.

These tests pin the removal across the API surface, the inbox status contract,
the publish helpers and the policy metadata so consent cannot quietly return.
"""

from __future__ import annotations

from types import SimpleNamespace

from src.policy_metadata import current_policy, validate_policy

TENANT = "11111111-1111-1111-1111-111111111111"


def test_consent_routes_and_modules_are_removed():
    import importlib.util

    import src.unified_server as us

    paths = us.app.openapi()["paths"]
    for path in (
        "/api/inbox/consent",
        "/api/inbox/consent/revoke",
        "/api/inbox/consent/revocation-state",
    ):
        assert path not in paths, f"legacy consent endpoint still exists: {path}"
    assert importlib.util.find_spec("src.control_plane.ai_inbox_consent") is None
    assert importlib.util.find_spec("src.routes.inbox.consent") is None


def test_inbox_status_has_no_consent_fields_and_does_not_read_consent(monkeypatch):
    from src import inbox_wa
    from src.control_plane import inbox_entitlement
    from src.routes.inbox import status as status_routes

    monkeypatch.setattr(status_routes._facade, "_tenant", lambda request: TENANT)
    monkeypatch.setattr(status_routes._facade, "_owner", lambda request: "owner-1")
    monkeypatch.setattr(status_routes, "inbox_wa", inbox_wa)
    monkeypatch.setattr(inbox_wa, "readiness_any", lambda tenant: (True, "ready", ("whatsapp",)))
    monkeypatch.setattr(inbox_wa, "channel_statuses", lambda tenant: [])
    monkeypatch.setattr(inbox_entitlement, "entitlement", lambda **kwargs: {"entitled": True})
    # A status call must not issue any SQL: there is no consent row to read.
    import src.control_plane.db as db

    def fail_sql(*args, **kwargs):  # pragma: no cover - failure path
        raise AssertionError("inbox status must not query consent storage")

    monkeypatch.setattr(db, "psql_service", fail_sql)

    out = status_routes.inbox_status(SimpleNamespace(state=SimpleNamespace(team_actor=None)))
    assert out["reason"] == "ready"
    assert out["activation_allowed"] is True
    assert "consent_accepted" not in out
    assert "consent_revision" not in out


def test_chat_access_denial_only_checks_inbox_entitlement(monkeypatch):
    from src.control_plane import inbox_entitlement
    from src.meta_runtime_parts import inbox

    monkeypatch.setattr(inbox_entitlement, "inbox_entitled", lambda **kwargs: True)
    assert inbox._chat_access_denial(TENANT, "whatsapp") is None
    assert inbox._chat_access_denial(TENANT, "webchat") is None
    monkeypatch.setattr(inbox_entitlement, "inbox_entitled", lambda **kwargs: False)
    assert inbox._chat_access_denial(TENANT, "whatsapp") == "not_entitled"


def test_mcp_publish_promotion_sql_has_no_consent_predicate(monkeypatch):
    from src.mcp_tools_parts import data as mcp_data

    statements: list[str] = []
    monkeypatch.setattr(mcp_data.meta_channel, "tenant_uuid", lambda value: value)
    monkeypatch.setattr(
        mcp_data.meta_channel,
        "query",
        lambda sql: statements.append(sql) or "null",
    )
    assert mcp_data._promote_draft(TENANT) is None
    assert len(statements) == 1
    sql = statements[0].lower()
    assert "has_current_consent" not in sql
    assert "status not in ('deleted','suspended')" in sql


def test_policy_metadata_has_no_consent_version():
    policy = current_policy()
    assert "consent_version" not in policy
    assert validate_policy({**policy, "consent_version": "c1.6"}) == policy
    assert validate_policy(policy) == policy

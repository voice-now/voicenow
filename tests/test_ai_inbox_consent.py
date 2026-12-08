"""Consent evidence parsing across the two database transports.

The psql transport renders a boolean as ``t``/``f``; the psycopg transport used
by the server renders ``True``/``False``. Both mean the same answer, and a
mismatch used to keep every chat fail-closed with ``consent_unverified``.
"""

from __future__ import annotations

import pytest

from src.control_plane import ai_inbox_consent as consent

TENANT = "11111111-1111-1111-1111-111111111111"
OWNER = "22222222-2222-4222-8222-222222222222"


@pytest.mark.parametrize("answer", ["t", "true", "True"])
def test_current_evidence_accepts_both_boolean_spellings(monkeypatch, answer):
    monkeypatch.setattr(consent.db, "psql_service", lambda sql: answer)
    assert consent.current_evidence(tenant_id=TENANT, owner_id=OWNER) is True


@pytest.mark.parametrize("answer", ["f", "false", "False"])
def test_current_evidence_rejects_both_boolean_spellings(monkeypatch, answer):
    monkeypatch.setattr(consent.db, "psql_service", lambda sql: answer)
    assert consent.current_evidence(tenant_id=TENANT, owner_id=OWNER) is False


def test_current_evidence_fails_closed_on_an_unknown_answer(monkeypatch):
    monkeypatch.setattr(consent.db, "psql_service", lambda sql: "maybe")
    with pytest.raises(consent.ConsentUnavailable):
        consent.current_evidence(tenant_id=TENANT, owner_id=OWNER)

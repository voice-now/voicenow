"""Credit gate + concurrency cap — all tests run without network or DB.

Ledger functions in ``src.control_plane.quota`` are patched; what is under test
is the gate decision itself.
"""

from __future__ import annotations

import pytest

from src.channels import gate
from src.contracts.d24 import QuotaState
from src.control_plane import quota as ledger

CONCURRENCY_CAP = {
    "starter": ledger.plan_concurrency_cap("starter"),
    "pro": ledger.plan_concurrency_cap("pro"),
    "business": ledger.plan_concurrency_cap("business"),
}

TENANT = "11111111-1111-1111-1111-111111111111"


def _quota(balance=1200, plan=1500, active=0, cap=2) -> QuotaState:
    return QuotaState(
        tenant_id=TENANT,
        balance=balance,
        plan_credits=plan,
        used_credits=max(0, plan - balance),
        concurrency_active=active,
        concurrency_cap=cap,
    )


@pytest.fixture()
def quiet_alerts(monkeypatch):
    """Alert tidak menyentuh DB/email pada uji gate."""
    monkeypatch.setattr(ledger, "current_cycle_key", lambda tenant: "cycle-1")
    monkeypatch.setattr(ledger, "alert_due", lambda tenant, threshold, cycle: False)
    return True


def test_hard_stop_at_zero_credits_pauses_ai_and_falls_back(monkeypatch, quiet_alerts):
    monkeypatch.setattr(ledger, "quota_state", lambda tenant: _quota(balance=0))
    monkeypatch.setattr(ledger, "try_acquire_call", lambda *a, **k: pytest.fail("lease tidak boleh diambil"))

    decision = gate.preflight(TENANT, "msg-1", channel="whatsapp", reserve_call=False)
    assert decision.allow is False
    assert decision.reason == "ai_paused_quota"
    assert decision.human_inbox_fallback is True
    assert decision.ai_paused is True
    assert decision.quota is not None and decision.quota.pause_reason == "ai_paused_quota"
    payload = decision.to_payload()
    assert payload["human_inbox_fallback"] is True
    assert payload["quota"]["ai_paused"] is True


@pytest.mark.parametrize(
    ("plan_code", "expected"),
    [("starter", 2), ("pro", 2), ("business", 2)],
)
def test_concurrency_denied_at_plan_cap(monkeypatch, quiet_alerts, plan_code, expected):
    assert ledger.plan_concurrency_cap(plan_code) == expected == CONCURRENCY_CAP[plan_code]
    denied: list[tuple[str, str, int]] = []
    monkeypatch.setattr(ledger, "quota_state", lambda tenant: _quota(active=expected, cap=expected))

    def deny(tenant, call_id, *, cap, ttl_seconds=None):
        denied.append((tenant, call_id, cap))
        return False

    monkeypatch.setattr(ledger, "try_acquire_call", deny)
    decision = gate.preflight(TENANT, "call-1")
    assert decision.allow is False
    assert decision.reason == "concurrency_cap"
    assert decision.human_inbox_fallback is False
    assert decision.lease_acquired is False
    assert denied == [(TENANT, "call-1", expected)]


def test_concurrency_lease_acquired_below_cap(monkeypatch, quiet_alerts):
    seen: list[int] = []
    monkeypatch.setattr(ledger, "quota_state", lambda tenant: _quota(active=1, cap=3))

    def acquire(tenant, call_id, *, cap, ttl_seconds=None):
        seen.append(cap)
        return True

    monkeypatch.setattr(ledger, "try_acquire_call", acquire)
    decision = gate.preflight(TENANT, "call-2")
    assert decision.allow is True and decision.reason == "ok"
    assert decision.lease_acquired is True
    assert seen == [3]


def test_chat_preflight_does_not_take_a_call_slot(monkeypatch, quiet_alerts):
    monkeypatch.setattr(ledger, "quota_state", lambda tenant: _quota())
    monkeypatch.setattr(ledger, "try_acquire_call", lambda *a, **k: pytest.fail("chat tidak butuh lease"))
    decision = gate.preflight(TENANT, "wamid.1", reserve_call=False)
    assert decision.allow is True and decision.lease_acquired is False


@pytest.mark.parametrize("error", [ledger.CreditLedgerUnavailable, ledger.CreditLedgerError])
def test_ledger_unreachable_fails_closed(monkeypatch, quiet_alerts, error):
    def boom(tenant):
        raise error("db down")

    monkeypatch.setattr(ledger, "quota_state", boom)
    decision = gate.preflight(TENANT, "call-1")
    assert decision.allow is False
    assert decision.reason == "ledger_unavailable"
    assert decision.human_inbox_fallback is True
    assert decision.quota is None


def test_lease_failure_after_balance_fails_closed(monkeypatch, quiet_alerts):
    monkeypatch.setattr(ledger, "quota_state", lambda tenant: _quota())

    def boom(*args, **kwargs):
        raise ledger.CreditLedgerUnavailable("timeout")

    monkeypatch.setattr(ledger, "try_acquire_call", boom)
    decision = gate.preflight(TENANT, "call-9")
    assert decision.allow is False and decision.reason == "ledger_unavailable"
    assert decision.human_inbox_fallback is True


def test_alerts_due_at_80_and_100(monkeypatch):
    monkeypatch.setattr(ledger, "current_cycle_key", lambda tenant: "cycle-42")
    monkeypatch.setattr(ledger, "alert_due", lambda tenant, threshold, cycle: True)
    # 0 credits = 100% used → both thresholds (80 & 100) are due together.
    monkeypatch.setattr(ledger, "quota_state", lambda tenant: _quota(balance=0, plan=1500))
    monkeypatch.setattr(ledger, "try_acquire_call", lambda *a, **k: True)

    decision = gate.preflight(TENANT, "call-1")
    assert decision.reason == "ai_paused_quota"
    assert decision.alerts == (80, 100)


def test_alerts_not_duplicated_when_claim_lost(monkeypatch):
    monkeypatch.setattr(ledger, "current_cycle_key", lambda tenant: "cycle-42")
    monkeypatch.setattr(ledger, "alert_due", lambda tenant, threshold, cycle: False)
    monkeypatch.setattr(ledger, "quota_state", lambda tenant: _quota(balance=100, plan=1500))
    monkeypatch.setattr(ledger, "try_acquire_call", lambda *a, **k: True)
    decision = gate.preflight(TENANT, "call-1")
    assert decision.alerts == ()


def test_inactive_channel_is_rejected():
    decision = gate.preflight(TENANT, "evt-1", channel="tiktok")
    assert decision.allow is False and decision.reason == "channel_inactive"


def test_global_concurrency_pressure_threshold(monkeypatch):
    monkeypatch.setenv("AI_MAX_CONCURRENT_CALLS", "40")
    at_threshold = gate.global_concurrency_pressure(live_calls=28)
    assert at_threshold["available"] is True
    assert at_threshold["pressure"] is True and at_threshold["alert"] is True
    assert at_threshold["ratio"] == 0.7
    assert at_threshold["threshold_pct"] == 70

    below = gate.global_concurrency_pressure(live_calls=27)
    assert below["pressure"] is False and below["alert"] is False

    monkeypatch.setenv("AI_MAX_CONCURRENT_CALLS", "not-a-number")
    assert gate.global_concurrency_pressure(live_calls=1)["max_concurrent"] == gate.DEFAULT_MAX_CONCURRENT


def test_global_pressure_unavailable_when_ledger_unreadable(monkeypatch):
    from src.control_plane import db

    def boom(*args, **kwargs):
        raise db.DatabaseUnavailableError("down")

    monkeypatch.setattr(db, "psql", boom)
    pressure = gate.global_concurrency_pressure()
    assert pressure["available"] is False
    assert pressure["pressure"] is False
    assert pressure["reason"] == "call_leases_unavailable"


def test_release_call_is_idempotent_and_never_raises(monkeypatch):
    calls: list[tuple] = []
    monkeypatch.setattr(ledger, "release_call", lambda tenant, call: calls.append((tenant, call)))
    gate.release_call(TENANT, "call-1")
    assert calls == [(TENANT, "call-1")]

    def boom(*args):
        raise RuntimeError("db down")

    monkeypatch.setattr(ledger, "release_call", boom)
    gate.release_call(TENANT, "call-2")  # tidak melempar

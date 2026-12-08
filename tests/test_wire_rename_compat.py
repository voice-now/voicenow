"""The de-commercialized wire names stay neutral and the old ones keep working.

Three values changed at the same time as ``migrations/0004``:

* persisted ``handoff_reason``: commercial spelling -> ``ai_paused_usage_limit``;
* webhook reply field: ``credits_charged`` -> ``units_charged``;
* inbox access keys: ``plan_entitled`` / ``plan_not_entitled`` / ``plan_code``
  -> ``entitled`` / ``not_entitled`` (no plan name at all).

Rows and clients written by the previous release are still readable for one
release, so this file pins both halves of that contract.
"""

from __future__ import annotations

from src.channels.gate import GateDecision
from src.contracts.d24 import PAUSED_USAGE_LIMIT, normalize_handoff_reason
from src.meta_runtime import EventOutcome


def test_usage_limit_reason_is_the_neutral_name():
    assert PAUSED_USAGE_LIMIT == "ai_paused_usage_limit"
    decision = GateDecision(allow=False, reason="ai_paused_usage_limit", human_inbox_fallback=True)
    assert decision.ai_paused is True


def test_legacy_persisted_handoff_reason_is_still_read():
    # Rows written by the previous release (or by old code after 0004 landed).
    assert normalize_handoff_reason("ai_paused_quota") == "ai_paused_usage_limit"
    assert normalize_handoff_reason("ai_paused_usage_limit") == "ai_paused_usage_limit"
    assert normalize_handoff_reason("needs_staff_decision") == "needs_staff_decision"
    assert normalize_handoff_reason(None) is None
    assert normalize_handoff_reason("") == ""


def test_event_outcome_payload_carries_units_charged_only():
    payload = EventOutcome("evt-1", "text", "ai_replied", units_charged=1).to_payload()
    assert payload["units_charged"] == 1
    assert "credits_charged" not in payload

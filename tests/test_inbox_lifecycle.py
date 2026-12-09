"""The Human Inbox ownership state machine is explicit and testable."""

from __future__ import annotations

import pytest

from src import inbox_lifecycle as lifecycle


def test_state_vocabulary_is_exactly_four_states():
    assert lifecycle.STATES == ("ai_handling", "needs_human", "human", "closed")


def test_agent_handoff_then_takeover_then_return_to_ai():
    needs = lifecycle.transition("ai_handling", lifecycle.ACTION_HANDOFF)
    assert needs == "needs_human"
    owned = lifecycle.transition(needs, lifecycle.ACTION_TAKE_OVER)
    assert owned == "human"
    assert lifecycle.transition(owned, lifecycle.ACTION_RETURN_TO_AI) == "ai_handling"


def test_assignment_makes_a_staff_member_the_owner():
    assert lifecycle.transition("needs_human", lifecycle.ACTION_ASSIGN) == "human"
    assert lifecycle.transition("ai_handling", lifecycle.ACTION_ASSIGN) == "human"


def test_close_is_allowed_from_every_open_state_and_reopens_to_ai():
    for state in ("ai_handling", "needs_human", "human"):
        assert lifecycle.transition(state, lifecycle.ACTION_CLOSE) == "closed"
    assert lifecycle.transition("closed", lifecycle.ACTION_REOPEN) == "ai_handling"


def test_ai_can_only_be_handed_back_while_it_is_still_handling():
    # The agent cannot "return to AI" from its own state: only staff hand back.
    with pytest.raises(lifecycle.InvalidTransition):
        lifecycle.transition("ai_handling", lifecycle.ACTION_RETURN_TO_AI)


def test_an_opted_out_customer_never_returns_to_the_ai():
    with pytest.raises(lifecycle.InvalidTransition):
        lifecycle.transition("human", lifecycle.ACTION_RETURN_TO_AI, opted_out=True)
    with pytest.raises(lifecycle.InvalidTransition):
        lifecycle.transition("closed", lifecycle.ACTION_REOPEN, opted_out=True)


def test_unknown_state_or_action_is_rejected():
    with pytest.raises(lifecycle.InvalidTransition):
        lifecycle.transition("pending", lifecycle.ACTION_CLOSE)
    with pytest.raises(lifecycle.InvalidTransition):
        lifecycle.transition("human", "teleport")


def test_derive_state_reads_legacy_rows_without_a_state_column():
    assert lifecycle.derive_state(mode="ai") == "ai_handling"
    assert lifecycle.derive_state(mode="human", handoff_reason="ai_no_answer") == "needs_human"
    assert lifecycle.derive_state(mode="human") == "human"
    assert lifecycle.derive_state(mode="ai", closed_at="2026-01-01T00:00:00Z") == "closed"
    # An explicit state is authoritative.
    assert lifecycle.derive_state(mode="human", stored="ai_handling") == "ai_handling"


def test_next_assignee_clears_when_handing_back_or_closing_handoff():
    assert lifecycle.next_assignee(lifecycle.ACTION_TAKE_OVER, current=None, actor="staff-1") == "staff-1"
    assert lifecycle.next_assignee(lifecycle.ACTION_ASSIGN, current=None, actor="staff-2") == "staff-2"
    assert lifecycle.next_assignee(lifecycle.ACTION_RETURN_TO_AI, current="staff-1", actor=None) is None
    assert lifecycle.next_assignee(lifecycle.ACTION_HANDOFF, current="staff-1", actor=None) is None
    assert lifecycle.next_assignee(lifecycle.ACTION_CLOSE, current="staff-1", actor=None) == "staff-1"


def test_handoff_categories_cover_the_four_reasons_the_ui_shows():
    assert lifecycle.handoff_category("knowledge_unavailable") == "out_of_scope"
    assert lifecycle.handoff_category("ai_paused_usage_limit") == "usage_limit"
    assert lifecycle.handoff_category("human_requested") == "customer_asked"
    assert lifecycle.handoff_category("provider_send_failed") == "error"
    assert lifecycle.handoff_category(None) == "error"


def test_action_for_state_maps_the_ui_buttons():
    assert lifecycle.action_for_state("human") == lifecycle.ACTION_TAKE_OVER
    assert lifecycle.action_for_state("ai_handling") == lifecycle.ACTION_RETURN_TO_AI
    assert lifecycle.action_for_state("closed") == lifecycle.ACTION_CLOSE
    with pytest.raises(lifecycle.InvalidTransition):
        lifecycle.action_for_state("archived")

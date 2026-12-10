"""Run-2c2 timer storage: the table, its atomic claim and the retry budget."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src.flow.graph import MAX_ATTEMPTS
from src.flow.graph import timers

NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)


def store(tmp_path):
    return timers.connect(tmp_path / "timers.sqlite")


def schedule(conn, **overrides):
    values = {
        "conversation_id": "conv-1",
        "node_id": "pause",
        "reason": "wait",
        "due_at": NOW,
        "payload": {"kind": "wait", "target": "follow_up"},
    }
    values.update(overrides)
    return timers.schedule(conn, **values)


def test_the_table_has_the_documented_columns(tmp_path):
    conn = store(tmp_path)
    columns = [row[1] for row in conn.execute("PRAGMA table_info(flow_timers)")]
    assert columns == [
        "id",
        "tenant_id",
        "conversation_id",
        "node_id",
        "due_at",
        "reason",
        "payload",
        "fired_at",
        "attempts",
    ]


def test_schedule_is_idempotent_per_conversation_node_reason(tmp_path):
    conn = store(tmp_path)
    first = schedule(conn)
    later = NOW + timedelta(minutes=30)
    second = schedule(
        conn,
        due_at=later,
        payload={"kind": "timeout", "target": "next"},
    )
    assert second["id"] == first["id"]
    assert conn.execute("SELECT count(*) FROM flow_timers").fetchone()[0] == 1
    assert second["due_at"] == later
    assert second["payload"]["target"] == "next"
    assert second["fired_at"] is None
    assert second["attempts"] == 0

    other = schedule(conn, node_id="other")
    assert other["id"] != first["id"]
    assert len(timers.due(conn, later)) == 2


def test_schedule_resets_a_fired_row_for_the_next_turn(tmp_path):
    conn = store(tmp_path)
    timer = schedule(conn)
    claimed = timers.claim(conn, timer["id"], NOW)
    assert claimed is not None
    assert timers.mark_fired(conn, timer["id"], NOW) is True
    assert timers.due(conn, NOW + timedelta(days=1)) == []

    # The same node asks again on a later turn: one row, live again.
    again = schedule(conn, due_at=NOW + timedelta(hours=1))
    assert again["id"] == timer["id"]
    assert again["fired_at"] is None
    assert again["attempts"] == 0
    assert [row["id"] for row in timers.due(conn, NOW + timedelta(hours=1))] == [timer["id"]]


def test_due_only_returns_unfired_timers_whose_time_has_passed(tmp_path):
    conn = store(tmp_path)
    timer = schedule(conn, due_at=NOW + timedelta(hours=1))
    assert timers.due(conn, NOW) == []
    assert [row["id"] for row in timers.due(conn, NOW + timedelta(hours=1))] == [
        timer["id"]
    ]
    assert timers.claim(conn, timer["id"], NOW) is not None
    assert timers.due(conn, NOW + timedelta(days=1)) == []


def test_claim_is_atomic_across_two_connections(tmp_path):
    path = tmp_path / "timers.sqlite"
    writer = timers.connect(path)
    timer = schedule(writer)
    first_conn = timers.connect(path)
    second_conn = timers.connect(path)

    first = timers.claim(first_conn, timer["id"], NOW)
    assert first is not None
    assert first["attempts"] == 1
    # The second tick sees the row, tries to claim it and loses.
    assert timers.due(second_conn, NOW) == []
    assert timers.claim(second_conn, timer["id"], NOW) is None
    assert timers.claim(first_conn, timer["id"], NOW) is None
    assert timers.claim(second_conn, -1, NOW) is None

    assert timers.mark_fired(second_conn, timer["id"], NOW) is True
    assert timers.claim(first_conn, timer["id"], NOW) is None


def test_a_failed_resume_retries_the_same_due_time_until_the_budget_is_spent(tmp_path):
    conn = store(tmp_path)
    timer = schedule(conn)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        assert [row["id"] for row in timers.due(conn, NOW)] == [timer["id"]]
        claimed = timers.claim(conn, timer["id"], NOW)
        assert claimed is not None
        assert claimed["attempts"] == attempt
        assert claimed["due_at"] == NOW
        assert timers.fail(conn, timer["id"]) is True
        if attempt < MAX_ATTEMPTS:
            assert timers.stuck(conn) == []

    # The sixth attempt is never made, however late the tick runs.
    assert timers.due(conn, NOW + timedelta(days=1)) == []
    assert timers.claim(conn, timer["id"], NOW) is None
    stuck = timers.stuck(conn)
    assert [row["id"] for row in stuck] == [timer["id"]]
    assert stuck[0]["attempts"] == MAX_ATTEMPTS
    assert stuck[0]["fired_at"] is None
    assert stuck[0]["due_at"] == NOW


def test_cancel_removes_the_pending_timers_of_a_conversation(tmp_path):
    conn = store(tmp_path)
    schedule(conn, node_id="first")
    schedule(conn, node_id="second")
    kept = schedule(conn, conversation_id="conv-2")
    fired = schedule(conn, node_id="already-fired")
    claimed = timers.claim(conn, fired["id"], NOW)
    assert claimed is not None
    timers.mark_fired(conn, fired["id"], NOW)

    assert timers.cancel(conn, "conv-1") == 2
    assert [row["id"] for row in timers.due(conn, NOW)] == [kept["id"]]
    assert timers.cancel(conn, "conv-2") == 1
    assert timers.due(conn, NOW) == []
    assert timers.cancel(conn, "conv-2") == 0


def test_relative_durations_use_the_declared_unit():
    assert timers.due_at_for({"amount": 15, "unit": "minute"}, NOW) == NOW + timedelta(minutes=15)
    assert timers.due_at_for({"amount": 2, "unit": "hour"}, NOW) == NOW + timedelta(hours=2)
    assert timers.due_at_for({"amount": 3, "unit": "day"}, NOW) == NOW + timedelta(days=3)
    assert timers.due_at_for({"amount": 45, "unit": "second"}, NOW) == NOW + timedelta(seconds=45)
    with pytest.raises(ValueError, match="amount"):
        timers.delta({"amount": 0, "unit": "minute"})
    with pytest.raises(ValueError, match="unit"):
        timers.delta({"amount": 1, "unit": "week"})

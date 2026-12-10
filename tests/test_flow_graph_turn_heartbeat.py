"""Run-2d: a held turn lock is renewed, so only a silent owner can be taken over.

The turn guard (run 2c6) gives one thread one owner for a 300 s lease. A turn
that legitimately runs longer - a slow model, a hanging tool - would then be
taken over while it is still alive, and both processes would write a checkpoint
for the same thread. These tests prove the heartbeat closes that hole:

* a live heartbeat keeps extending the lease, so a second connection cannot take
  the row even after the *original* lease expired;
* once the heartbeat stops, the lease really expires and a second connection
  takes it over exactly once;
* an owner that was already taken over cannot renew the row back and its lease
  carries the ``lost`` flag;
* two failed renewals in a row lose the lease too, with a warning that names the
  thread id and nothing from the message;
* release is idempotent, and a lost lease stops the turn with the customer
  message instead of writing a checkpoint.

The timing tests use a short lease (0.6 s) with a real clock; the rest fake the
renewal callable so they never depend on wall-clock scheduling.
"""
from __future__ import annotations

import logging
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver

from src.flow.graph import identity, locks, timers
from src.flow.graph.session import run_graph_turn

TENANT = "11111111-1111-4111-8111-111111111111"
CONVERSATION = "628111222333"
NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
THREAD = identity.thread_id(TENANT, CONVERSATION)


@pytest.fixture(autouse=True)
def _isolated_timer_store(tmp_path, monkeypatch, _clean_baseline_env):
    """Never let a turn path touch the developer's default timer file."""
    monkeypatch.setenv(timers.STORE_ENV_VAR, str(tmp_path / "flow_timers.sqlite"))
    timers.reset()
    yield
    timers.reset()
    locks.reset()


# --------------------------------------------------------------- helpers ---


def _wait_until(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def _expiry_text(conn: sqlite3.Connection) -> str:
    return str(
        conn.execute(
            f"SELECT expires_at FROM {locks.TABLE} WHERE thread_id = ?", (THREAD,)
        ).fetchone()[0]
    )


def _expiry_at(conn: sqlite3.Connection) -> datetime:
    return datetime.fromisoformat(_expiry_text(conn).replace("Z", "+00:00"))


def _owner(conn: sqlite3.Connection) -> str:
    return str(
        conn.execute(
            f"SELECT owner_id FROM {locks.TABLE} WHERE thread_id = ?", (THREAD,)
        ).fetchone()[0]
    )


class _LostHeartbeat:
    """A heartbeat that has already seen the lease taken over."""

    lost = True

    def stop(self) -> None:
        return None


# ------------------------------------------- S2: takeover and silence -----


def test_a_live_heartbeat_makes_takeover_impossible(tmp_path):
    path = tmp_path / "locks.sqlite"
    first = locks.connect(path)
    second = locks.connect(path)
    lease = locks.acquire(first, THREAD, ttl=0.6)
    try:
        original_end = _expiry_at(first)
        # Wait until the *original* 0.6 s lease is in the past while the row is
        # still renewed into the future. Then attempt the takeover at once, so
        # the proof does not depend on how scheduling interleaves the sleeps.
        assert _wait_until(
            lambda: locks.utcnow() > original_end
            and _expiry_at(first) > locks.utcnow() + timedelta(seconds=0.25)
        )
        with pytest.raises(locks.TurnBusy):
            locks.acquire(second, THREAD, wait=0, ttl=0.6, heartbeat=False)
        assert lease.lost is False
    finally:
        assert locks.release(first, lease)
        first.close()
        second.close()


def test_when_the_heartbeat_stops_the_expired_lease_is_taken_over_once(tmp_path):
    path = tmp_path / "locks.sqlite"
    first = locks.connect(path)
    second = locks.connect(path)
    lease = locks.acquire(first, THREAD, ttl=0.6)
    try:
        original_end = _expiry_at(first)
        assert _wait_until(lambda: _expiry_at(first) > original_end)
        lease.stop_heartbeat()
        # Nothing renews now: wait out whatever the last beat wrote, so the row
        # is genuinely expired and silence must be takeover-able.
        remaining = (
            _expiry_at(first) - locks.utcnow()
        ).total_seconds()
        time.sleep(max(0.0, remaining) + 0.05)
        new = locks.acquire(second, THREAD, wait=0, ttl=5, heartbeat=False)
        assert new.owner_id != lease.owner_id
        assert _owner(first) == new.owner_id
        # Exactly once: the new owner is live, so a third attempt is busy.
        with pytest.raises(locks.TurnBusy):
            locks.acquire(first, THREAD, wait=0, heartbeat=False)
        assert locks.release(first, lease) is False
        assert locks.release(second, new) is True
    finally:
        locks.release(first, lease)
        first.close()
        second.close()


# -------------------------------------------- S1: the owner-id guard -----


def test_a_taken_over_owner_cannot_renew_the_lease_back(tmp_path):
    path = tmp_path / "locks.sqlite"
    first = locks.connect(path)
    second = locks.connect(path)
    old = locks.acquire(first, THREAD, ttl=0.15, heartbeat=False)
    time.sleep(0.3)
    new = locks.acquire(second, THREAD, ttl=60, heartbeat=False)
    try:
        before = _expiry_text(second)
        # The UPDATE is scoped to owner_id, so it changes no row and cannot
        # extend the old owner's lost lease back over the new one.
        assert locks.renew(first, old, ttl=60) is False
        assert _expiry_text(second) == before
        assert _owner(first) == new.owner_id
    finally:
        assert locks.release(second, new)
        first.close()
        second.close()


def test_the_heartbeat_marks_a_taken_over_lease_lost(tmp_path, caplog):
    path = tmp_path / "locks.sqlite"
    first = locks.connect(path)
    second = locks.connect(path)
    old = locks.acquire(first, THREAD, ttl=0.15, heartbeat=False)
    time.sleep(0.3)
    new = locks.acquire(second, THREAD, ttl=60, heartbeat=False)
    beat = locks.Heartbeat(
        lambda: locks.renew(first, old, ttl=0.15),
        thread_id=THREAD,
        interval=0.02,
    )
    try:
        with caplog.at_level(logging.WARNING, logger="src.flow.graph.locks"):
            beat.start()
            assert _wait_until(lambda: beat.lost)
        assert beat.reason == "lease taken over"
        warnings = [
            record
            for record in caplog.records
            if record.levelno == logging.WARNING
            and "lease lost" in record.getMessage()
        ]
        assert warnings, "a lost lease must leave a warning"
        line = warnings[0].getMessage()
        assert THREAD in line
        assert "halo" not in line  # never message content
    finally:
        beat.stop()
        assert locks.release(second, new)
        first.close()
        second.close()


def test_two_failed_renewals_in_a_row_lose_the_lease(caplog):
    outcomes: list[Any] = [
        sqlite3.OperationalError("database is locked"),
        True,  # a successful renewal resets the streak
        sqlite3.OperationalError("database is locked"),
        sqlite3.OperationalError("closed"),
    ]

    def renew_call() -> bool:
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return bool(outcome)

    beat = locks.Heartbeat(renew_call, thread_id=THREAD, interval=10)
    with caplog.at_level(logging.WARNING, logger="src.flow.graph.locks"):
        assert beat.beat() is False
        assert beat.lost is False  # one failure is retried
        assert beat.beat() is True
        assert beat.lost is False
        assert beat.beat() is False
        assert beat.lost is False  # first of a new streak
        assert beat.beat() is False
    assert beat.lost is True
    assert beat.reason == "renewal failed twice"
    warnings = [
        record for record in caplog.records if record.levelno == logging.WARNING
    ]
    assert warnings and THREAD in warnings[0].getMessage()


# --------------------------------------------- S1: release idempotence ---


def test_release_is_idempotent(tmp_path):
    path = tmp_path / "locks.sqlite"
    conn = locks.connect(path)
    lease = locks.acquire(conn, THREAD, ttl=30)
    assert locks.release(conn, lease) is True
    # Releasing a lock this owner no longer holds is a no-op, not an error.
    assert locks.release(conn, lease) is False
    conn.close()


def test_turn_lock_raises_the_busy_message_when_the_lease_was_lost(tmp_path):
    path = tmp_path / "locks.sqlite"
    with pytest.raises(locks.TurnBusy) as excinfo:
        with locks.turn_lock(THREAD, path=path, ttl=30) as lease:
            lease.stop_heartbeat()
            object.__setattr__(lease, "heartbeat", _LostHeartbeat())
            # The body finishes normally; the lost lease must still stop it.
    assert str(excinfo.value) == locks.BUSY_MESSAGE

    conn = locks.connect(path)
    again = locks.acquire(conn, THREAD, wait=0, heartbeat=False)
    assert locks.release(conn, again)
    conn.close()


# ------------------------------------------------ S1: no write after loss -


def _say_graph() -> dict[str, Any]:
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e1"]},
            "greet": {
                "type": "say",
                "message": {"mode": "literal", "text": "Halo."},
                "edge_order": ["e2"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": "start_node",
                "target": "greet",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "greet",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def test_a_lost_lease_cannot_write_a_checkpoint(monkeypatch):
    @contextmanager
    def lost_lock(thread_id, **_kwargs):
        yield _LostHeartbeat()

    monkeypatch.setattr(locks, "turn_lock", lost_lock)
    saver = MemorySaver()
    with pytest.raises(locks.TurnBusy):
        run_graph_turn(
            _say_graph(),
            [{"role": "user", "content": "halo"}],
            tenant_id=TENANT,
            conversation_id=CONVERSATION,
            checkpointer=saver,
        )
    # The guarded saver refused the very first checkpoint: nothing was written.
    assert saver.get_tuple(identity.thread_config(TENANT, CONVERSATION)) is None


def test_the_tick_leaves_the_timer_pending_when_its_own_lease_is_lost(
    tmp_path, monkeypatch
):
    path = tmp_path / "flow_timers.sqlite"
    conn = timers.connect(path)
    timers.schedule(
        conn,
        tenant_id=TENANT,
        conversation_id=CONVERSATION,
        node_id="ask",
        reason="prompt_agent",
        due_at=datetime(2026, 1, 1, 9, 59, tzinfo=timezone.utc),
        payload={"kind": timers.TIMEOUT_KIND, "entry": "__ask_timeout__"},
    )
    real_acquire = locks.acquire

    def already_lost(*args, **kwargs):
        lease = real_acquire(*args, **kwargs)
        lease.stop_heartbeat()
        object.__setattr__(lease, "heartbeat", _LostHeartbeat())
        return lease

    monkeypatch.setattr(locks, "acquire", already_lost)
    lines: list[str] = []
    summary = timers.run_tick(conn, object(), NOW, log=lines.append, lock_wait=0.1)

    # No resume was started, and the timer is still there for the next tick.
    assert summary["fired"] == 0
    assert summary["locked"] == 1
    assert [row["node_id"] for row in timers.due(conn, NOW)] == ["ask"]
    assert any("lost its turn lease" in line for line in lines)
    conn.close()

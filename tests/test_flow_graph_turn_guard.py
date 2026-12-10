"""Run-2c6: one cross-process turn guard per conversation thread.

The guard is a claim row in the shared SQLite store. These tests prove the
properties the run asked for: two separate connections cannot hold one thread at
the same time, a second turn waits for the first and gives up with a clear,
non-technical message after a bounded wait, and an owner that crashed (or
overran its lease) stops owning the thread when the lease expires.
"""
from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver

from src.flow.graph import identity, locks, timers
from src.flow.graph.session import run_graph_turn, turn_reply
from src.contracts.d24 import ChannelInboundEvent
from src.orchestrator import whatsapp as orch
from src.providers.registry import ProviderRegistry

TENANT = "11111111-1111-4111-8111-111111111111"
CONVERSATION = "628111222333"
NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
THREAD = identity.thread_id(TENANT, CONVERSATION)
ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------- documents ---


def say_graph() -> dict[str, Any]:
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


def tool_graph() -> dict[str, Any]:
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e1"]},
            "work": {
                "type": "tool",
                "tool": "slow",
                "arguments": {},
                "result_key": "result",
                "edge_order": ["e2"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": "start_node",
                "target": "work",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "work",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


# ----------------------------------------------------------- the store -----


def test_two_connections_cannot_hold_the_same_thread(tmp_path):
    path = tmp_path / "locks.sqlite"
    first = locks.connect(path)
    second = locks.connect(path)
    lease = locks.acquire(first, THREAD, now=lambda: NOW, wait=0)
    try:
        with pytest.raises(locks.TurnBusy) as excinfo:
            locks.acquire(second, THREAD, now=lambda: NOW, wait=0.15)
        assert str(excinfo.value) == locks.BUSY_MESSAGE
        # The message is what a customer reads: no ids, no storage vocabulary.
        for token in ("sqlite", "thread", "row", "BEGIN", TENANT, CONVERSATION):
            assert token not in str(excinfo.value)
    finally:
        assert locks.release(first, lease)


def test_a_second_connection_waits_for_the_first_to_release(tmp_path):
    path = tmp_path / "locks.sqlite"
    first = locks.connect(path)
    second = locks.connect(path)
    lease = locks.acquire(first, THREAD, wait=0)
    released = threading.Event()

    def holder() -> None:
        time.sleep(0.2)
        locks.release(first, lease)
        released.set()

    worker = threading.Thread(target=holder)
    worker.start()
    started = time.monotonic()
    taken = locks.acquire(second, THREAD, wait=3)
    elapsed = time.monotonic() - started
    worker.join(timeout=5)

    assert released.is_set()
    assert not worker.is_alive()
    assert taken.owner_id != lease.owner_id
    assert elapsed >= 0.15
    assert locks.release(second, taken)


def test_an_expired_lease_is_taken_over_and_the_old_owner_loses_its_release(tmp_path):
    path = tmp_path / "locks.sqlite"
    first = locks.connect(path)
    second = locks.connect(path)
    old = locks.acquire(first, THREAD, now=lambda: NOW, wait=0, ttl=60)

    # One second before the lease ends the row still belongs to its owner.
    with pytest.raises(locks.TurnBusy):
        locks.acquire(
            second, THREAD, now=lambda: NOW + timedelta(seconds=59), wait=0
        )

    new = locks.acquire(
        second, THREAD, now=lambda: NOW + timedelta(seconds=61), wait=0, ttl=60
    )
    assert new.owner_id != old.owner_id
    assert new.expires_at == NOW + timedelta(seconds=121)
    # The crashed owner's late release must not free the new owner's lease.
    assert locks.release(first, old) is False
    with pytest.raises(locks.TurnBusy):
        locks.acquire(
            first, THREAD, now=lambda: NOW + timedelta(seconds=61), wait=0
        )


def test_a_crashed_owner_keeps_the_thread_only_until_the_lease_expires(tmp_path):
    path = tmp_path / "locks.sqlite"
    first = locks.connect(path)
    second = locks.connect(path)
    # A process that dies between acquire and release leaves exactly this row.
    crashed = locks.acquire(first, THREAD, now=lambda: NOW, wait=0, ttl=30)
    assert crashed.expires_at == NOW + timedelta(seconds=30)

    with pytest.raises(locks.TurnBusy):
        locks.acquire(second, THREAD, now=lambda: NOW + timedelta(seconds=29), wait=0)

    recovered = locks.acquire(
        second, THREAD, now=lambda: NOW + timedelta(seconds=31), wait=0
    )
    assert recovered.owner_id != crashed.owner_id
    assert locks.release(second, recovered)


def test_a_crashed_process_does_not_hold_the_thread_forever(tmp_path):
    """A different OS process takes the lease and exits without releasing it."""
    path = tmp_path / "locks.sqlite"
    script = (
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from src.flow.graph import locks\n"
        f"conn = locks.connect({str(path)!r})\n"
        f"locks.acquire(conn, {THREAD!r}, wait=0, ttl=30)\n"
        "print('held', flush=True)\n"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    child = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert child.returncode == 0, child.stderr
    assert "held" in child.stdout

    # The child is gone and left its row: the thread stays locked, but only
    # until the lease it wrote expires.
    recovered_conn = locks.connect(path)
    with pytest.raises(locks.TurnBusy):
        locks.acquire(recovered_conn, THREAD, wait=0.1)
    later = locks.utcnow() + timedelta(seconds=31)
    recovered = locks.acquire(recovered_conn, THREAD, now=lambda: later, wait=0)
    assert locks.release(recovered_conn, recovered)


# --------------------------------------------------------- the turn path ---


def test_two_turns_for_one_thread_do_not_interleave():
    order: list[str] = []
    exceptions: list[BaseException] = []

    def slow(**_: Any) -> str:
        order.append("enter")
        time.sleep(0.15)
        order.append("leave")
        return "ok"

    saver = MemorySaver()
    kwargs = dict(
        tenant_id=TENANT,
        conversation_id=CONVERSATION,
        tools={"slow": slow},
        checkpointer=saver,
    )

    def turn(text: str) -> None:
        try:
            run_graph_turn(
                tool_graph(), [{"role": "user", "content": text}], **kwargs
            )
        except BaseException as exc:  # noqa: BLE001 - surfaced below
            exceptions.append(exc)

    first = threading.Thread(target=turn, args=("halo",))
    second = threading.Thread(target=turn, args=("halo lagi",))
    first.start()
    time.sleep(0.03)
    second.start()
    first.join(timeout=10)
    second.join(timeout=10)

    assert not exceptions
    # One conversation, two turns, no overlap: each tool call runs alone.
    assert order == ["enter", "leave", "enter", "leave"]


def test_a_turn_that_cannot_get_the_thread_fails_with_the_customer_message(
    tmp_path, caplog
):
    store = locks.store_path()
    holder = locks.connect(store)
    held = locks.acquire(holder, THREAD, wait=0)
    try:
        with caplog.at_level(logging.WARNING, logger="src.flow.graph.session"):
            with pytest.raises(locks.TurnBusy) as excinfo:
                turn_reply(
                    say_graph(),
                    [{"role": "user", "content": "halo"}],
                    tenant_id=TENANT,
                    conversation_id=CONVERSATION,
                    checkpointer=MemorySaver(),
                    guard_wait=0.1,
                )
        assert str(excinfo.value) == locks.BUSY_MESSAGE
        warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
        assert warnings, "a busy turn must leave a warning"
        assert any("busy" in record.getMessage() for record in warnings)
    finally:
        locks.release(holder, held)
        holder.close()


def test_the_tick_leaves_a_timer_pending_while_a_turn_owns_the_thread(tmp_path):
    path = tmp_path / "flow_timers.sqlite"
    conn = timers.connect(path)
    timers.schedule(
        conn,
        tenant_id=TENANT,
        conversation_id=CONVERSATION,
        node_id="ask",
        reason="prompt_agent",
        due_at=NOW - timedelta(minutes=1),
        payload={
            "kind": timers.TIMEOUT_KIND,
            "entry": "__ask_timeout__",
            "target": "after",
        },
    )
    holder = locks.connect(path)
    held = locks.acquire(holder, THREAD, wait=0)
    try:
        lines: list[str] = []
        # The graph is never reached: the live turn owns the thread.
        summary = timers.run_tick(
            conn, object(), NOW, log=lines.append, lock_wait=0.1
        )
    finally:
        locks.release(holder, held)
        holder.close()

    assert summary["locked"] == 1
    assert summary["fired"] == 0
    assert summary["skipped"] == 0
    assert any("busy" in line for line in lines)
    # The timer was not consumed: a later tick can still fire it.
    assert [row["node_id"] for row in timers.due(conn, NOW)] == ["ask"]
    conn.close()


# ------------------------------------------------------- the flow entry ----


def _event(text: str = "halo") -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id="wa-busy-in",
        kind="message",
        sender=CONVERSATION,
        recipient="1234567890",
        occurred_at=NOW,
        text=text,
    )


def _profile(config: dict[str, Any]) -> orch.TenantProfile:
    return orch.TenantProfile(
        tenant_id=TENANT,
        name="Warung Senja",
        vertical="restaurant",
        agent_config=config,
        voice_id="v-1",
    )


def test_the_inbound_flow_sends_the_busy_message_instead_of_a_second_turn(
    monkeypatch, tmp_path
):
    from src.flow.schema import default_flow_for_vertical

    monkeypatch.setenv("FLOW_ENGINE", "langgraph")
    monkeypatch.setenv("FLOW_CHECKPOINTS_PATH", str(tmp_path / "checkpoints.sqlite"))
    # The production bound is ten seconds; the test only needs to see the
    # timeout path, not wait for it.
    monkeypatch.setattr(locks, "DEFAULT_WAIT_SECONDS", 0.1)

    holder = locks.connect(locks.store_path())
    held = locks.acquire(holder, THREAD, wait=0)
    try:
        config = {
            "flow": default_flow_for_vertical("restaurant"),
            "flow_graph": say_graph(),
        }
        result = asyncio.run(
            orch.reply(
                TENANT,
                _event(),
                registry=ProviderRegistry(environ={}),
                profile_loader=lambda tenant: _profile(config),
                history_reader=lambda tenant, conversation: ([], 0),
                tool_executor=lambda name, args: _ok(),
            )
        )
    finally:
        locks.release(holder, held)
        holder.close()

    assert result.ok is True
    assert result.text == locks.BUSY_MESSAGE
    assert "Halo." not in (result.text or "")


async def _ok() -> dict[str, Any]:
    return {"ok": True, "results": []}

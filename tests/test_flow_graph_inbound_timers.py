"""Run-2c6: timers on the inbound (WhatsApp and webchat) turn path.

The graph engine only compiles a ``wait`` or an ``on_timeout`` when a scheduler
is injected. These tests drive the real entry point - the orchestrator's Flow
step, where WhatsApp and webchat inbound meet - with a fake clock and a real
SQLite timer store, then fire the timer with the same tick the worker runs.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from src.contracts.d24 import ChannelInboundEvent
from src.flow.graph import checkpoints, compile_graph, identity, timers
from src.flow.graph.session import _deterministic_llm
from src.orchestrator import whatsapp as orch
from src.providers.registry import ProviderRegistry

TENANT = "11111111-1111-4111-8111-111111111111"
PEER = "628111222333"
NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)


class Clock:
    """The fake clock the inbound scheduler and the tick read."""

    def __init__(self, start: datetime = NOW) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: Any) -> None:
        self.now += timedelta(**kwargs)


# ------------------------------------------------------------- documents ---


def wait_doc() -> dict[str, Any]:
    """start -> wait(15 minutes) -> after, with a timeout lane to follow_up."""
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e_start"]},
            "pause": {
                "type": "wait",
                "on_timeout": {
                    "after": {"amount": 15, "unit": "minute"},
                    "target": "follow_up",
                },
                "edge_order": ["e_after"],
            },
            "after": {
                "type": "say",
                "message": {"mode": "literal", "text": "Lanjut."},
                "edge_order": ["e_after_end"],
            },
            "follow_up": {
                "type": "say",
                "message": {"mode": "literal", "text": "Kami lanjutkan ya."},
                "edge_order": ["e_follow_end"],
            },
            "end_after": {"type": "end", "outcome": "success"},
            "end_follow": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": "start_node",
                "target": "pause",
                "forward_condition": {"type": "unconditional"},
            },
            "e_after": {
                "source": "pause",
                "target": "after",
                "forward_condition": {"type": "unconditional"},
            },
            "e_after_end": {
                "source": "after",
                "target": "end_after",
                "forward_condition": {"type": "unconditional"},
            },
            "e_follow_end": {
                "source": "follow_up",
                "target": "end_follow",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def ask_doc() -> dict[str, Any]:
    """start -> ask(prompt_agent, 1 hour timeout) -> ... keeps the timer pending.

    The only edge out of ``ask`` is a conditional one on a variable nothing
    sets, so the first turn ends in the ``no edge matched`` stop node - not in
    an ``end`` node, whose run-2c3 cancel would legitimately drop the timer.
    That is exactly a flow that asks a question and waits for the answer.
    """
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e_start"]},
            "ask": {
                "type": "prompt_agent",
                "additional_prompt": "Mau reservasi?",
                "on_timeout": {
                    "after": {"amount": 1, "unit": "hour"},
                    "target": "no_answer",
                },
                "edge_order": ["e_yes"],
            },
            "yes": {
                "type": "say",
                "message": {"mode": "literal", "text": "Oke, siap."},
                "edge_order": ["e_yes_end"],
            },
            "no_answer": {
                "type": "say",
                "message": {"mode": "literal", "text": "Kami tunggu kabarnya."},
                "edge_order": ["e_no_answer_end"],
            },
            "end_yes": {"type": "end", "outcome": "success"},
            "end_no_answer": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": "start_node",
                "target": "ask",
                "forward_condition": {"type": "unconditional"},
            },
            "e_yes": {
                "source": "ask",
                "target": "yes",
                "forward_condition": {
                    "type": "expression",
                    "expr": {"eq": [{"$var": "jawaban"}, "ya"]},
                },
            },
            "e_yes_end": {
                "source": "yes",
                "target": "end_yes",
                "forward_condition": {"type": "unconditional"},
            },
            "e_no_answer_end": {
                "source": "no_answer",
                "target": "end_no_answer",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


# --------------------------------------------------------------- harness ---


@pytest.fixture
def flow_store(tmp_path, monkeypatch):
    """A private checkpoint file and timer store for one inbound test."""
    timers_path = tmp_path / "flow_timers.sqlite"
    checkpoints_path = tmp_path / "flow_checkpoints.sqlite"
    monkeypatch.setenv(checkpoints.STORE_ENV_VAR, str(checkpoints_path))
    monkeypatch.setenv(timers.STORE_ENV_VAR, str(timers_path))
    yield timers_path
    checkpoints.reset()
    timers.reset()


def _event(text: str = "halo", *, channel: str = "whatsapp", sender: str = PEER):
    return ChannelInboundEvent(
        channel=channel,
        tenant_id=TENANT,
        event_id=f"{channel}-in",
        kind="message",
        sender=sender,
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


def _flow_config(graph: dict[str, Any]) -> dict[str, Any]:
    from src.flow.schema import default_flow_for_vertical

    return {"flow": default_flow_for_vertical("restaurant"), "flow_graph": graph}


class _Harness:
    """The orchestrator's Flow step with every data source injected."""

    def __init__(self, graph: dict[str, Any]) -> None:
        self.config = _flow_config(graph)

    async def executor(self, name, args):
        return {"ok": True, "results": []}

    def run(self, event: ChannelInboundEvent):
        return asyncio.run(
            orch.reply(
                TENANT,
                event,
                registry=ProviderRegistry(environ={}),
                profile_loader=lambda tenant: _profile(self.config),
                history_reader=lambda tenant, conversation: ([], 0),
                tool_executor=self.executor,
            )
        )


def _tick_graph(doc: dict[str, Any], clock: Clock, conn) -> Any:
    saver = checkpoints.checkpointer()
    return compile_graph(
        doc,
        llm=_deterministic_llm,
        checkpointer=saver,
        timer=timers.scheduler(conn, clock),
    )


def _state(graph: Any, conversation: str = PEER) -> dict[str, Any]:
    return dict(
        graph.get_state(identity.thread_config(TENANT, conversation)).values or {}
    )


def _pending(conn) -> list[dict[str, Any]]:
    return timers.due(conn, NOW + timedelta(days=30))


def _row_count(conn) -> int:
    return int(conn.execute("SELECT count(*) FROM flow_timers").fetchone()[0])


# ---------------------------------------------------- inbound injection ---


def test_the_whatsapp_inbound_turn_schedules_the_wait_timer(
    flow_store, monkeypatch
):
    clock = Clock()
    monkeypatch.setenv("FLOW_ENGINE", "langgraph")
    monkeypatch.setattr(timers, "utcnow", clock)
    _Harness(wait_doc()).run(_event("halo"))

    conn = timers.connect(flow_store)
    pending = _pending(conn)
    assert len(pending) == 1
    assert _row_count(conn) == 1
    timer = pending[0]
    assert (timer["tenant_id"], timer["conversation_id"], timer["node_id"]) == (
        TENANT,
        PEER,
        "pause",
    )
    assert timer["reason"] == timers.WAIT_KIND
    assert timer["due_at"] == NOW + timedelta(minutes=15)
    assert timer["payload"] == {"kind": "wait", "target": "follow_up"}
    conn.close()


def test_the_webchat_inbound_turn_uses_the_same_scheduler(flow_store, monkeypatch):
    clock = Clock()
    monkeypatch.setenv("FLOW_ENGINE", "langgraph")
    monkeypatch.setattr(timers, "utcnow", clock)
    session_conversation = "site-abc:session-1"
    _Harness(wait_doc()).run(
        _event("halo", channel="webchat", sender=session_conversation)
    )

    conn = timers.connect(flow_store)
    pending = _pending(conn)
    assert len(pending) == 1
    timer = pending[0]
    # The timer is keyed on the webchat conversation, not the widget session.
    assert (timer["tenant_id"], timer["conversation_id"], timer["node_id"]) == (
        TENANT,
        session_conversation,
        "pause",
    )
    conn.close()


def test_the_tick_fires_the_inbound_timer_and_the_conversation_continues(
    flow_store, monkeypatch
):
    clock = Clock()
    monkeypatch.setenv("FLOW_ENGINE", "langgraph")
    monkeypatch.setattr(timers, "utcnow", clock)
    _Harness(wait_doc()).run(_event("halo"))

    conn = timers.connect(flow_store)
    graph = _tick_graph(wait_doc(), clock, conn)
    # Still paused before the due time.
    assert timers.run_tick(conn, graph, clock.now)["fired"] == 0

    clock.advance(minutes=15)
    lines: list[str] = []
    summary = timers.run_tick(conn, graph, clock.now, log=lines.append)
    assert summary["fired"] == 1
    assert summary["cancelled"] == 0
    assert summary["locked"] == 0

    values = _state(graph)
    assert values["node_id"] == "end_follow"
    assert [
        message["content"]
        for message in values["messages"]
        if message["role"] == "assistant"
    ] == ["Kami lanjutkan ya."]
    # The timer is spent: the same tick does not resume it twice.
    assert timers.run_tick(conn, graph, clock.now)["fired"] == 0
    conn.close()


# ------------------------------------------------------ prompt_agent -----


def test_an_answer_cancels_the_prompt_agent_timeout(flow_store, monkeypatch):
    clock = Clock()
    monkeypatch.setenv("FLOW_ENGINE", "langgraph")
    monkeypatch.setattr(timers, "utcnow", clock)
    harness = _Harness(ask_doc())
    harness.run(_event("halo"))

    conn = timers.connect(flow_store)
    pending = _pending(conn)
    assert len(pending) == 1
    timer = pending[0]
    assert (timer["tenant_id"], timer["conversation_id"], timer["node_id"]) == (
        TENANT,
        PEER,
        "ask",
    )
    assert timer["payload"]["kind"] == timers.TIMEOUT_KIND

    # The customer answers before the hour is up: the turn cancels the timer.
    harness.run(_event("ya"))
    assert _pending(conn) == []
    assert _row_count(conn) == 0

    clock.advance(hours=2)
    summary = timers.run_tick(conn, _tick_graph(ask_doc(), clock, conn), clock.now)
    assert summary["fired"] == 0
    assert summary["cancelled"] == 0
    conn.close()


def test_a_fired_prompt_agent_timeout_is_not_re_fired_by_the_later_answer(
    flow_store, monkeypatch
):
    clock = Clock()
    monkeypatch.setenv("FLOW_ENGINE", "langgraph")
    monkeypatch.setattr(timers, "utcnow", clock)
    harness = _Harness(ask_doc())
    harness.run(_event("halo"))

    conn = timers.connect(flow_store)
    graph = _tick_graph(ask_doc(), clock, conn)
    clock.advance(hours=1)
    summary = timers.run_tick(conn, graph, clock.now)
    assert summary["fired"] == 1
    target = [
        message["content"]
        for message in _state(graph)["messages"]
        if message["role"] == "assistant"
    ]
    assert target == ["Kami tunggu kabarnya."]

    # The answer arrives after the timeout already resumed the conversation. It
    # is a normal turn: it must not resume the timeout lane a second time.
    harness.run(_event("ya"))
    assert timers.run_tick(conn, graph, clock.now)["fired"] == 0
    target = [
        message["content"]
        for message in _state(graph)["messages"]
        if message["role"] == "assistant"
    ]
    assert target == ["Kami tunggu kabarnya."]
    conn.close()

"""Run-2c2 timers at the engine level: wait, ask timeout, fire, retry and tick.

Every test drives a fake clock; nothing sleeps and no test depends on the wall
clock.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from src.flow.graph import (
    MAX_ATTEMPTS,
    START_NODE_ID,
    TIMED_OUT_VARIABLE,
    TIMEOUT_UNITS,
    GraphError,
    TimerStale,
    compile_graph,
    validate_graph,
)
from src.flow.graph import timers

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)


class Clock:
    """A clock the test moves by hand; compile_graph only sees the callable."""

    def __init__(self, start: datetime = NOW) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: Any) -> None:
        self.now += timedelta(**kwargs)


def wait_flow(target: str = "follow_up") -> dict[str, Any]:
    """start -> wait(15 minutes) -> after, with a timeout lane to ``target``."""
    flow: dict[str, Any] = {
        "version": 2,
        "nodes": {
            START_NODE_ID: {"type": "start", "edge_order": ["e_start"]},
            "pause": {
                "type": "wait",
                "on_timeout": {
                    "after": {"amount": 15, "unit": "minute"},
                    "target": target,
                },
                "edge_order": ["e_after"],
            },
            "after": {
                "type": "say",
                "message": {"mode": "literal", "text": "Lanjut."},
                "edge_order": ["e_after_end"],
            },
            "end_after": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": START_NODE_ID,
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
        },
    }
    if target == "follow_up":
        flow["nodes"]["follow_up"] = {
            "type": "say",
            "message": {"mode": "literal", "text": "Kami lanjutkan ya."},
            "edge_order": ["e_follow_end"],
        }
        flow["nodes"]["end_follow"] = {"type": "end", "outcome": "success"}
        flow["edges"]["e_follow_end"] = {
            "source": "follow_up",
            "target": "end_follow",
            "forward_condition": {"type": "unconditional"},
        }
    elif target == "boom":
        flow["nodes"]["boom"] = {
            "type": "prompt_agent",
            "additional_prompt": "BOOM",
            "edge_order": ["e_boom_end"],
        }
        flow["nodes"]["end_boom"] = {"type": "end", "outcome": "success"}
        flow["edges"]["e_boom_end"] = {
            "source": "boom",
            "target": "end_boom",
            "forward_condition": {"type": "unconditional"},
        }
    return flow


def ask_flow(target: str = "follow_up") -> dict[str, Any]:
    """start -> prompt_agent(1 hour) -> end, with a timeout lane to ``target``."""
    nodes: dict[str, Any] = {
        START_NODE_ID: {"type": "start", "edge_order": ["e_start"]},
        "ask": {
            "type": "prompt_agent",
            "additional_prompt": "Tanya mau datang?",
            "on_timeout": {
                "after": {"amount": 1, "unit": "hour"},
                "target": target,
            },
            "edge_order": ["e_ask_end"],
        },
        "end_node": {"type": "end", "outcome": "success"},
    }
    edges: dict[str, Any] = {
        "e_start": {
            "source": START_NODE_ID,
            "target": "ask",
            "forward_condition": {"type": "unconditional"},
        },
        "e_ask_end": {
            "source": "ask",
            "target": "end_node",
            "forward_condition": {"type": "unconditional"},
        },
    }
    if target == "follow_up":
        nodes["follow_up"] = {
            "type": "say",
            "message": {"mode": "literal", "text": "Kami tunggu kabarnya."},
            "edge_order": ["e_follow_end"],
        }
        nodes["end_follow"] = {"type": "end", "outcome": "success"}
        edges["e_follow_end"] = {
            "source": "follow_up",
            "target": "end_follow",
            "forward_condition": {"type": "unconditional"},
        }
    elif target == "boom":
        nodes["boom"] = {
            "type": "prompt_agent",
            "additional_prompt": "BOOM",
            "edge_order": ["e_boom_end"],
        }
        nodes["end_boom"] = {"type": "end", "outcome": "success"}
        edges["e_boom_end"] = {
            "source": "boom",
            "target": "end_boom",
            "forward_condition": {"type": "unconditional"},
        }
    return {"version": 2, "nodes": nodes, "edges": edges}


def start_state(conversation_id: str, text: str = "") -> dict[str, Any]:
    messages = [{"role": "user", "content": text}] if text else []
    return {
        "messages": messages,
        "node_id": "",
        "variables": {},
        "conversation_id": conversation_id,
    }


def test_valid_wait_and_ask_flows_pass_validation():
    assert validate_graph(wait_flow()) == []
    assert validate_graph(ask_flow()) == []


def test_wait_schedules_exactly_one_timer_and_continues_only_after_it_fires(tmp_path):
    clock = Clock()
    conn = timers.connect(tmp_path / "flow.sqlite")
    graph = compile_graph(
        wait_flow(),
        llm=lambda messages, text: True,
        checkpointer=MemorySaver(),
        timer=timers.scheduler(conn, clock),
    )
    config = {"configurable": {"thread_id": "conv-wait"}}
    stopped = graph.invoke(start_state("conv-wait"), config, durability="sync")

    assert stopped["__interrupt__"]
    assert stopped["node_id"] == "pause"
    # Nothing after the pause has run.
    assert [message["content"] for message in stopped["messages"]] == []

    clock.advance(minutes=14)
    assert timers.due(conn, clock.now) == []
    clock.advance(minutes=1)
    due = timers.due(conn, clock.now)
    assert len(due) == 1
    timer = due[0]
    assert (timer["conversation_id"], timer["node_id"], timer["reason"]) == (
        "conv-wait",
        "pause",
        "wait",
    )
    assert timer["due_at"] == NOW + timedelta(minutes=15)
    assert timer["payload"] == {"kind": "wait", "target": "follow_up"}

    assert [m["content"] for m in graph.get_state(config).values["messages"]] == []
    lines: list[str] = []
    summary = timers.run_tick(conn, graph, clock.now, log=lines.append)
    assert summary["fired"] == 1
    assert summary["stuck"] == 0
    assert len(lines) == 1
    assert "conv-wait" in lines[0] and "pause" in lines[0]

    values = graph.get_state(config).values
    assert values["node_id"] == "end_follow"
    assert values["variables"][TIMED_OUT_VARIABLE] is True
    assert [message["content"] for message in values["messages"]] == [
        "Kami lanjutkan ya."
    ]

    # The timer is spent: another tick fires nothing and never re-runs the lane.
    assert timers.run_tick(conn, graph, clock.now)["fired"] == 0
    assert timers.due(conn, clock.now + timedelta(days=1)) == []
    assert timers.stuck(conn) == []


def test_a_user_message_ends_the_wait_and_the_stale_timer_is_cancelled(tmp_path):
    clock = Clock()
    conn = timers.connect(tmp_path / "flow.sqlite")
    graph = compile_graph(
        wait_flow(),
        llm=lambda messages, text: True,
        checkpointer=MemorySaver(),
        timer=timers.scheduler(conn, clock),
    )
    config = {"configurable": {"thread_id": "conv-user"}}
    graph.invoke(start_state("conv-user"), config, durability="sync")

    resumed = graph.invoke(Command(resume={"text": "halo"}), config, durability="sync")
    assert resumed["node_id"] == "end_after"
    assert TIMED_OUT_VARIABLE not in resumed["variables"]
    assert [message["content"] for message in resumed["messages"]] == ["Lanjut."]

    clock.advance(minutes=15)
    summary = timers.run_tick(conn, graph, clock.now)
    assert summary["fired"] == 0
    assert summary["cancelled"] == 1
    assert timers.due(conn, clock.now) == []
    assert [message["content"] for message in graph.get_state(config).values["messages"]] == [
        "Lanjut."
    ]


def test_fire_refuses_a_timer_whose_wait_already_ended(tmp_path):
    clock = Clock()
    conn = timers.connect(tmp_path / "flow.sqlite")
    graph = compile_graph(
        wait_flow(),
        llm=lambda messages, text: True,
        checkpointer=MemorySaver(),
        timer=timers.scheduler(conn, clock),
    )
    config = {"configurable": {"thread_id": "conv-stale"}}
    graph.invoke(start_state("conv-stale"), config, durability="sync")
    clock.advance(minutes=15)
    timer = timers.due(conn, clock.now)[0]
    graph.invoke(Command(resume={"text": "halo"}), config, durability="sync")

    claimed = timers.claim(conn, timer["id"], clock.now)
    assert claimed is not None
    with pytest.raises(TimerStale):
        timers.fire(graph, config, claimed)


def test_ask_timeout_fires_the_target_node_when_no_answer_arrives(tmp_path):
    clock = Clock()
    conn = timers.connect(tmp_path / "flow.sqlite")
    graph = compile_graph(
        ask_flow(),
        llm=lambda messages, text: "",
        checkpointer=MemorySaver(),
        timer=timers.scheduler(conn, clock),
    )
    config = {"configurable": {"thread_id": "conv-ask"}}
    final = graph.invoke(start_state("conv-ask", "halo"), config, durability="sync")
    assert final["node_id"] == "end_node"
    assert timers.due(conn, clock.now) == []

    clock.advance(hours=1)
    due = timers.due(conn, clock.now)
    assert len(due) == 1
    timer = due[0]
    assert (timer["node_id"], timer["reason"]) == ("ask", "prompt_agent")
    assert timer["payload"]["kind"] == "timeout"
    assert timer["payload"]["target"] == "follow_up"

    lines: list[str] = []
    summary = timers.run_tick(conn, graph, clock.now, log=lines.append)
    assert summary["fired"] == 1
    assert len(lines) == 1
    assert "conv-ask" in lines[0] and "ask" in lines[0]

    values = graph.get_state(config).values
    assert values["node_id"] == "end_follow"
    assert values["variables"][TIMED_OUT_VARIABLE] is True
    assistants = [
        message["content"]
        for message in values["messages"]
        if message["role"] == "assistant"
    ]
    assert assistants == ["Kami tunggu kabarnya."]


def test_a_failing_resume_keeps_the_timer_until_stuck_reports_it(tmp_path):
    clock = Clock()
    conn = timers.connect(tmp_path / "flow.sqlite")
    calls: list[str] = []

    def llm(messages: list[dict[str, Any]], text: str) -> str:
        if text.endswith("BOOM"):
            calls.append(text)
            raise RuntimeError("model down")
        return ""

    graph = compile_graph(
        ask_flow(target="boom"),
        llm=llm,
        checkpointer=MemorySaver(),
        timer=timers.scheduler(conn, clock),
    )
    config = {"configurable": {"thread_id": "conv-retry"}}
    graph.invoke(start_state("conv-retry"), config, durability="sync")
    clock.advance(hours=1)

    lines: list[str] = []
    for _ in range(MAX_ATTEMPTS + 2):
        timers.run_tick(conn, graph, clock.now, log=lines.append)

    assert len(calls) == MAX_ATTEMPTS
    stuck = timers.stuck(conn)
    assert len(stuck) == 1
    assert stuck[0]["attempts"] == MAX_ATTEMPTS
    assert stuck[0]["fired_at"] is None
    assert timers.due(conn, clock.now) == []
    assert timers.claim(conn, stuck[0]["id"], clock.now) is None
    resume_lines = [line for line in lines if "resume failed" in line]
    assert len(resume_lines) == MAX_ATTEMPTS
    for line in resume_lines:
        assert "conv-retry" in line
        assert "Kami tunggu kabarnya." not in line
        assert "BOOM" not in line


def test_a_wait_lane_that_raises_is_retried_instead_of_cancelled(tmp_path):
    clock = Clock()
    conn = timers.connect(tmp_path / "flow.sqlite")
    calls: list[str] = []

    def llm(messages: list[dict[str, Any]], text: str) -> str:
        if text.endswith("BOOM"):
            calls.append(text)
            raise RuntimeError("model down")
        return ""

    graph = compile_graph(
        wait_flow(target="boom"),
        llm=llm,
        checkpointer=MemorySaver(),
        timer=timers.scheduler(conn, clock),
    )
    config = {"configurable": {"thread_id": "conv-wait-retry"}}
    graph.invoke(start_state("conv-wait-retry"), config, durability="sync")
    clock.advance(minutes=15)

    summaries = []
    for _ in range(MAX_ATTEMPTS + 1):
        summaries.append(timers.run_tick(conn, graph, clock.now))

    # The first attempt consumed the interrupt; the rest continue the run.
    assert len(calls) == MAX_ATTEMPTS
    assert all(summary["cancelled"] == 0 for summary in summaries)
    stuck = timers.stuck(conn)
    assert [row["attempts"] for row in stuck] == [MAX_ATTEMPTS]
    assert timers.due(conn, clock.now) == []


def test_timer_fields_are_rejected_with_the_field_named():
    flow = wait_flow()
    flow["nodes"]["pause"]["on_timeout"]["target"] = "nope"
    errors = validate_graph(flow)
    assert any(
        "node 'pause'" in error and "on_timeout.target 'nope' is not a node" in error
        for error in errors
    )

    flow = wait_flow()
    flow["nodes"]["pause"]["on_timeout"]["after"]["amount"] = 0
    errors = validate_graph(flow)
    assert any("on_timeout.after.amount must be a positive integer" in error for error in errors)

    flow = wait_flow()
    flow["nodes"]["pause"]["on_timeout"]["after"]["amount"] = -5
    errors = validate_graph(flow)
    assert any("on_timeout.after.amount must be a positive integer" in error for error in errors)

    flow = wait_flow()
    flow["nodes"]["pause"]["on_timeout"]["after"]["unit"] = "week"
    errors = validate_graph(flow)
    assert any(
        "on_timeout.after.unit must be one of second, minute, hour, day" in error
        for error in errors
    )

    flow = wait_flow()
    del flow["nodes"]["pause"]["on_timeout"]
    errors = validate_graph(flow)
    assert any(
        "node 'pause': wait requires on_timeout" in error for error in errors
    )

    flow = ask_flow()
    flow["nodes"]["end_node"]["on_timeout"] = {
        "after": {"amount": 1, "unit": "day"},
        "target": "follow_up",
    }
    errors = validate_graph(flow)
    assert any(
        "on_timeout is not supported on node type 'end'" in error for error in errors
    )


def test_compile_requires_a_timer_scheduler_for_a_timed_flow():
    with pytest.raises(GraphError) as excinfo:
        compile_graph(ask_flow(), llm=lambda messages, text: "")
    assert any("declares a timer" in message for message in excinfo.value.errors)


def test_shared_graph_schema_declares_wait_and_on_timeout():
    doc = json.loads(
        (ROOT / "shared" / "agent-flow.graph.schema.json").read_text(encoding="utf-8")
    )
    defs = doc["$defs"]
    assert defs["waitNode"]["properties"]["type"]["const"] == "wait"
    assert defs["onTimeout"]["required"] == ["after", "target"]
    assert defs["relativeDuration"]["properties"]["unit"]["enum"] == list(TIMEOUT_UNITS)
    assert "on_timeout" in defs["sayNode"]["properties"]
    assert "on_timeout" in defs["promptAgentNode"]["properties"]


def test_tick_script_fires_a_due_timer_and_logs_ids_only(tmp_path):
    flow = wait_flow()
    flow_path = tmp_path / "flow.json"
    flow_path.write_text(json.dumps(flow), encoding="utf-8")
    db = tmp_path / "flow.sqlite"

    checkpoint_conn = timers.connect(db)
    saver = SqliteSaver(checkpoint_conn)
    saver.setup()
    timer_conn = timers.connect(db)
    graph = compile_graph(
        flow,
        llm=lambda messages, text: True,
        checkpointer=saver,
        timer=timers.scheduler(timer_conn, lambda: NOW),
    )
    config = {"configurable": {"thread_id": "conv-cli"}}
    graph.invoke(start_state("conv-cli"), config, durability="sync")
    # Due in the past, so --once fires it without a wall-clock dependency.
    timers.schedule(
        timer_conn,
        conversation_id="conv-cli",
        node_id="pause",
        reason="wait",
        due_at=NOW - timedelta(minutes=1),
        payload={"kind": "wait", "target": "follow_up"},
    )
    checkpoint_conn.close()
    timer_conn.close()

    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    # The tick resolves the timer store from FLOW_TIMERS_PATH (the same file the
    # inbound scheduler writes); this test keeps both stores in one file.
    env[timers.STORE_ENV_VAR] = str(db)
    command = [
        sys.executable,
        str(ROOT / "scripts" / "flow_timers_tick.py"),
        "--flow", str(flow_path),
        "--checkpoints", str(db),
        "--once",
    ]
    proc = subprocess.run(
        command, cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    fired = [line for line in proc.stdout.splitlines() if "fired" in line]
    assert len(fired) == 1
    assert "conv-cli" in fired[0] and "pause" in fired[0]
    assert "Kami lanjutkan ya." not in proc.stdout

    read_conn = timers.connect(db)
    read_saver = SqliteSaver(read_conn)
    read_saver.setup()
    read_graph = compile_graph(
        flow,
        llm=lambda messages, text: True,
        checkpointer=read_saver,
        timer=timers.scheduler(read_conn, lambda: NOW),
    )
    values = read_graph.get_state(config).values
    assert values["node_id"] == "end_follow"
    assert values["variables"][TIMED_OUT_VARIABLE] is True
    assert timers.due(read_conn, NOW + timedelta(days=1)) == []
    read_conn.close()

    again = subprocess.run(
        command, cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120
    )
    assert again.returncode == 0, again.stdout + again.stderr
    assert "fired" not in again.stdout

"""Run-2c3: the tick resolves each conversation's flow from its stored record.

``--flow`` is only a debug override now; without it the tick reads the same
conversation record (``inbox_threads`` -> the tenant's published
``agent_config.flow_graph``) the engine reads when it starts a conversation.
These tests drive the real resolver with a canned Postgres row, so no database
is needed.
"""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver

from src.flow.graph import START_NODE_ID, compile_graph, timers
from src.flow.graph import binding

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)


def load_tick_script():
    spec = importlib.util.spec_from_file_location(
        "flow_timers_tick", ROOT / "scripts" / "flow_timers_tick.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def wait_flow() -> dict[str, Any]:
    """start -> wait(15 minutes, timeout lane) -> after, with a follow-up lane."""
    return {
        "version": 2,
        "nodes": {
            START_NODE_ID: {"type": "start", "edge_order": ["e_start"]},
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
            "end_node": {"type": "end", "outcome": "success"},
            "end_follow": {"type": "end", "outcome": "success"},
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
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
            "e_follow_end": {
                "source": "follow_up",
                "target": "end_follow",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def start_state(conversation_id: str) -> dict[str, Any]:
    return {
        "messages": [],
        "node_id": "",
        "variables": {},
        "conversation_id": conversation_id,
    }


# --------------------------------------------------------------- resolver ---


def test_the_stored_conversation_record_resolves_the_tenant_flow():
    flow = wait_flow()
    record = {
        "tenant_id": "0b4bc0f0-0000-4000-8000-000000000001",
        "channel": "whatsapp",
        "agent_config": {"flow_graph": flow},
    }
    seen: list[str] = []

    def query(sql: str) -> str:
        seen.append(sql)
        return json.dumps(record)

    assert binding.flow_for_conversation("628111", query=query) == flow
    assert seen and "628111".encode().hex() in seen[0]
    assert binding.CONVERSATION_TABLE in seen[0]
    assert binding.CONFIG_COLUMN in seen[0]


def test_an_unknown_conversation_has_no_flow():
    assert binding.flow_for_conversation("nobody", query=lambda sql: "null") is None
    assert binding.flow_for_conversation("", query=lambda sql: "null") is None


def test_a_conversation_whose_tenant_has_no_graph_has_no_flow():
    record = {"tenant_id": "t", "channel": "whatsapp", "agent_config": {"flow": {}}}
    assert (
        binding.flow_for_conversation(
            "628111", query=lambda sql: json.dumps(record)
        )
        is None
    )


# -------------------------------------------------------------- the tick ---


def prepare_tick(tmp_path):
    """Checkpoints and a paused conversation plus a due timer, as run 2c2 left them."""
    db = tmp_path / "flow.sqlite"
    checkpoint_conn = timers.connect(db)
    saver = SqliteSaver(checkpoint_conn)
    saver.setup()
    timer_conn = timers.connect(db)
    flow = wait_flow()
    graph = compile_graph(
        flow,
        llm=lambda messages, text: True,
        checkpointer=saver,
        timer=timers.scheduler(timer_conn, lambda: NOW),
    )
    config = {"configurable": {"thread_id": "conv-bound"}}
    stopped = graph.invoke(start_state("conv-bound"), config, durability="sync")
    assert stopped["__interrupt__"]
    timers.schedule(
        timer_conn,
        conversation_id="conv-bound",
        node_id="pause",
        reason="wait",
        due_at=NOW - timedelta(minutes=1),
        payload={"kind": "wait", "target": "follow_up"},
    )
    checkpoint_conn.close()
    timer_conn.close()
    return db, flow, config


def test_the_tick_fires_without_flow_from_the_stored_conversation(
    tmp_path, monkeypatch
):
    db, flow, config = prepare_tick(tmp_path)
    monkeypatch.setenv(timers.STORE_ENV_VAR, str(db))
    record = {
        "tenant_id": "0b4bc0f0-0000-4000-8000-000000000001",
        "channel": "whatsapp",
        "agent_config": {"flow_graph": flow},
    }

    def psql_service(sql: str) -> str:
        assert "conv-bound".encode().hex() in sql
        return json.dumps(record)

    from src.control_plane import db as control_db

    monkeypatch.setattr(control_db, "psql_service", psql_service)

    script = load_tick_script()
    assert script.main(["--checkpoints", str(db), "--once"]) == 0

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
    assert timers.due(read_conn, NOW + timedelta(days=1)) == []
    read_conn.close()


def test_a_due_timer_without_a_resolvable_flow_stays_pending(tmp_path, monkeypatch):
    db, _flow, _config = prepare_tick(tmp_path)
    monkeypatch.setenv(timers.STORE_ENV_VAR, str(db))

    from src.control_plane import db as control_db

    monkeypatch.setattr(control_db, "psql_service", lambda sql: "null")

    script = load_tick_script()
    assert script.main(["--checkpoints", str(db), "--once"]) == 0

    read_conn = timers.connect(db)
    assert len(timers.due(read_conn, NOW + timedelta(days=1))) == 1
    read_conn.close()


def test_the_flow_override_still_skips_the_stored_record(tmp_path, monkeypatch, capsys):
    db, flow, config = prepare_tick(tmp_path)
    monkeypatch.setenv(timers.STORE_ENV_VAR, str(db))
    flow_path = tmp_path / "flow.json"
    flow_path.write_text(json.dumps(flow), encoding="utf-8")

    from src.control_plane import db as control_db

    def forbidden(sql: str) -> str:  # the override must not consult the record
        raise AssertionError("the stored conversation record was read")

    monkeypatch.setattr(control_db, "psql_service", forbidden)

    script = load_tick_script()
    assert script.main(["--flow", str(flow_path), "--checkpoints", str(db), "--once"]) == 0
    capsys.readouterr()

    read_conn = timers.connect(db)
    read_saver = SqliteSaver(read_conn)
    read_saver.setup()
    read_graph = compile_graph(
        flow,
        llm=lambda messages, text: True,
        checkpointer=read_saver,
        timer=timers.scheduler(read_conn, lambda: NOW),
    )
    assert read_graph.get_state(config).values["node_id"] == "end_follow"
    read_conn.close()

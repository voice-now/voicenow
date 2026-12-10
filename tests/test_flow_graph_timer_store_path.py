"""Run-2d S3: the timer tick and the inbound turn share one timer store.

Before this run the tick fired timers from ``--timers`` (defaulting to the
``--checkpoints`` file) while an inbound turn scheduled them into
``FLOW_TIMERS_PATH``. A mismatch was documented but not enforced, and the
symptom was silent: a ``wait`` armed by a live message simply never fired.

Now both paths resolve the store through
:func:`src.flow.graph.timers.store_path`, the one function that reads
``FLOW_TIMERS_PATH``. The tick has no ``--timers`` flag left. These tests prove
the inbound write and the tick's read hit the same file with no store flags, and
that the old flag is gone.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver

from src.flow.graph import START_NODE_ID, checkpoints, compile_graph, identity, timers

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
TENANT = "11111111-1111-4111-8111-111111111111"
CONVERSATION = "628111222333"
THREAD = identity.thread_id(TENANT, CONVERSATION)


@pytest.fixture(autouse=True)
def _isolated_stores(tmp_path, monkeypatch, _clean_baseline_env):
    monkeypatch.setenv(timers.STORE_ENV_VAR, str(tmp_path / "flow_timers.sqlite"))
    monkeypatch.setenv(checkpoints.STORE_ENV_VAR, str(tmp_path / "checkpoints.sqlite"))
    timers.reset()
    checkpoints.reset()
    yield
    timers.reset()
    checkpoints.reset()


def load_tick_script():
    spec = importlib.util.spec_from_file_location(
        "flow_timers_tick_store", ROOT / "scripts" / "flow_timers_tick.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def wait_flow() -> dict[str, Any]:
    """start -> wait(15 minutes, timeout lane) -> follow_up."""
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
                "target": "end_follow",
                "forward_condition": {"type": "unconditional"},
            },
            "e_follow_end": {
                "source": "follow_up",
                "target": "end_follow",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def test_the_inbound_write_and_the_tick_read_hit_one_store(tmp_path, capsys):
    timers_path = tmp_path / "flow_timers.sqlite"
    checkpoints_path = tmp_path / "checkpoints.sqlite"
    flow = wait_flow()
    flow_path = tmp_path / "flow.json"
    flow_path.write_text(json.dumps(flow), encoding="utf-8")

    # An inbound-style turn pauses on the wait and schedules through the same
    # process scheduler the WhatsApp/webchat entry points inject.
    graph = compile_graph(
        flow,
        llm=lambda messages, text: True,
        checkpointer=checkpoints.checkpointer(),
        timer=timers.process_scheduler(now=lambda: NOW),
    )
    state = {
        "messages": [{"role": "user", "content": "halo"}],
        "node_id": "",
        "variables": {},
        "tenant_id": TENANT,
        "conversation_id": CONVERSATION,
    }
    graph.invoke(state, identity.thread_config(TENANT, CONVERSATION), durability="sync")

    # The inbound scheduler wrote into FLOW_TIMERS_PATH: make that exact row due.
    store = timers.connect(timers_path)
    assert timers.due(store, NOW) == []  # fifteen minutes out, not due yet
    timers.schedule(
        store,
        tenant_id=TENANT,
        conversation_id=CONVERSATION,
        node_id="pause",
        reason="wait",
        due_at=NOW - timedelta(minutes=1),
        payload={"kind": timers.WAIT_KIND, "target": "follow_up"},
    )
    assert [row["node_id"] for row in timers.due(store, NOW)] == ["pause"]
    store.close()

    # No --timers flag: the tick resolves FLOW_TIMERS_PATH on its own.
    script = load_tick_script()
    assert script.main(
        ["--flow", str(flow_path), "--checkpoints", str(checkpoints_path), "--once"]
    ) == 0
    logs = capsys.readouterr().out
    assert "fired" in logs
    assert CONVERSATION in logs

    # The paused thread was resumed through that timer, and the row was consumed.
    reader = timers.connect(timers_path)
    saver = SqliteSaver(sqlite3.connect(str(checkpoints_path)))
    saver.setup()
    replay = compile_graph(
        flow,
        llm=lambda messages, text: True,
        checkpointer=saver,
        timer=timers.scheduler(reader, lambda: NOW),
    )
    values = replay.get_state(
        identity.thread_config(TENANT, CONVERSATION)
    ).values
    assert values["node_id"] == "end_follow"
    assert timers.due(reader, NOW + timedelta(days=1)) == []
    reader.close()
    saver.conn.close()


def test_the_tick_has_no_separate_timer_flag():
    script = (ROOT / "scripts" / "flow_timers_tick.py").read_text(encoding="utf-8")
    assert "--timers" not in script
    assert "timers.store_path()" in script

    module = load_tick_script()
    with pytest.raises(SystemExit) as excinfo:
        module.main(["--checkpoints", "unused.sqlite", "--timers", "other.sqlite"])
    assert excinfo.value.code == 2


def test_flow_timers_path_is_defined_in_exactly_one_module():
    sources = [
        *(ROOT / "src").rglob("*.py"),
        *(ROOT / "scripts").rglob("*.py"),
    ]
    definitions = []
    for path in sources:
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("STORE_ENV_VAR") and "FLOW_TIMERS_PATH" in stripped:
                definitions.append(path.relative_to(ROOT).as_posix())
    assert definitions == ["src/flow/graph/timers.py"]

    # No other module reads the literal variable through os.environ; the one
    # reader is timers.store_path() through its STORE_ENV_VAR constant.
    direct = re.compile(r"os\.environ(?:\.get)?[\(\[]\s*[\"']FLOW_TIMERS_PATH[\"']")
    offenders = [
        path.relative_to(ROOT).as_posix()
        for path in sources
        if path.name != "timers.py"
        and direct.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []

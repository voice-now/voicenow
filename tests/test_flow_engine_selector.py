"""Run-2b engine selector: one default, one read, every entry point uses it."""
from __future__ import annotations

from pathlib import Path

import pytest

from src.flow.graph import ENV_VAR, LANGGRAPH, LEGACY, flow_engine
from src.flow.graph.session import engine_for, stored_graph, turn_reply

ROOT = Path(__file__).resolve().parents[1]


def simple_graph() -> dict:
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e1"]},
            "greet": {
                "type": "say",
                "message": {"mode": "literal", "text": "Halo {nama}"},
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


def handoff_graph() -> dict:
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e1"]},
            "hand": {
                "type": "handoff",
                "reason": "caller asks for a human",
                "edge_order": ["e2"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": "start_node",
                "target": "hand",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "hand",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def test_the_default_is_legacy_and_langgraph_is_selected_explicitly(monkeypatch):
    monkeypatch.delenv(ENV_VAR, raising=False)
    assert flow_engine() == LEGACY
    monkeypatch.setenv(ENV_VAR, LANGGRAPH)
    assert flow_engine() == LANGGRAPH


def test_an_unknown_value_fails_fast_with_a_clear_message():
    with pytest.raises(ValueError) as excinfo:
        flow_engine({ENV_VAR: "step-list"})
    message = str(excinfo.value)
    assert ENV_VAR in message
    assert LEGACY in message and LANGGRAPH in message
    assert "step-list" in message


def test_engine_for_selects_the_graph_only_when_it_is_stored(monkeypatch):
    monkeypatch.setenv(ENV_VAR, LANGGRAPH)
    engine, document = engine_for({})
    assert (engine, document) == (LANGGRAPH, None)

    engine, document = engine_for({"flow_graph": simple_graph()})
    assert engine == LANGGRAPH
    assert document["version"] == 2

    monkeypatch.setenv(ENV_VAR, LEGACY)
    engine, document = engine_for({"flow_graph": simple_graph()})
    assert (engine, document) == (LEGACY, None)


def test_a_version_1_flow_is_not_mistaken_for_a_graph():
    assert stored_graph({"flow": {"version": 1, "needs": []}}) is None
    assert stored_graph({"flow_graph": {"version": 1, "needs": []}}) is None


def test_turn_reply_returns_the_graph_text_or_a_handoff_request():
    reply = turn_reply(
        simple_graph(),
        [{"role": "user", "content": "Halo"}],
        tenant_id="tenant-1",
        conversation_id="conv-1",
        variables={"nama": "Budi"},
    )
    assert reply == {"kind": "reply", "text": "Halo Budi"}

    stopped = turn_reply(
        handoff_graph(),
        [{"role": "user", "content": "Saya mau bicara dengan orang"}],
        tenant_id="tenant-1",
        conversation_id="conv-1",
    )
    assert stopped["kind"] == "handoff"
    assert stopped["handoff"]["reason"] == "caller asks for a human"


def test_every_conversation_entry_point_reads_the_selector():
    call_sites = [
        ROOT / "src" / "orchestrator" / "parts" / "whatsapp" / "flow_step.py",
        ROOT / "src" / "routes" / "flow" / "flow.py",
    ]
    for path in call_sites:
        text = path.read_text(encoding="utf-8")
        assert "flow_engine()" in text or "engine_for(" in text, path
        # The env name itself stays in the selector module only.
        assert ENV_VAR not in text, path


def test_os_environ_is_read_in_exactly_one_module():
    readers = [
        path
        for path in (ROOT / "src").rglob("*.py")
        if "os.environ" in path.read_text(encoding="utf-8")
    ]
    flag = (ROOT / "src" / "flow" / "graph" / "flag.py").resolve()
    env_readers = [
        path
        for path in readers
        if ENV_VAR in path.read_text(encoding="utf-8")
    ]
    assert env_readers == [flag], env_readers

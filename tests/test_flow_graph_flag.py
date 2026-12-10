"""The FLOW_ENGINE flag stays opt-in and does not touch the legacy runtime."""
from __future__ import annotations

from pathlib import Path

import pytest

from src.flow import ask_gate, render, runtime, schema as S, trace
from src.flow.graph import (
    ENV_VAR,
    LANGGRAPH,
    LEGACY,
    flow_engine,
    langgraph_enabled,
)

ROOT = Path(__file__).resolve().parents[1]


def test_legacy_is_the_default_until_the_parity_gaps_close():
    assert flow_engine({}) == LEGACY
    assert flow_engine({ENV_VAR: ""}) == LEGACY
    assert flow_engine({ENV_VAR: "  "}) == LEGACY
    assert langgraph_enabled({}) is False


def test_langgraph_is_selected_explicitly():
    assert flow_engine({ENV_VAR: "langgraph"}) == LANGGRAPH
    assert flow_engine({ENV_VAR: " LANGGRAPH "}) == LANGGRAPH
    assert langgraph_enabled({ENV_VAR: "langgraph"}) is True


def test_legacy_remains_selectable():
    assert flow_engine({ENV_VAR: "legacy"}) == LEGACY
    assert flow_engine({ENV_VAR: " LEGACY "}) == LEGACY
    assert langgraph_enabled({ENV_VAR: "legacy"}) is False
    assert flow_engine({ENV_VAR: "langgraph"}) == LANGGRAPH
    assert flow_engine({ENV_VAR: " LANGGRAPH "}) == LANGGRAPH
    assert langgraph_enabled({ENV_VAR: "langgraph"}) is True


def test_unknown_engine_is_rejected_instead_of_silently_falling_back():
    with pytest.raises(ValueError) as excinfo:
        flow_engine({ENV_VAR: "langgraph2"})
    assert "FLOW_ENGINE" in str(excinfo.value)
    assert "legacy" in str(excinfo.value)
    assert "langgraph" in str(excinfo.value)


def test_only_the_run1_graph_entry_points_read_the_flag():
    readers = [
        path
        for path in (ROOT / "src").rglob("*.py")
        if "FLOW_ENGINE" in path.read_text(encoding="utf-8")
    ]
    assert readers, "the flag module itself should contain the environment name"
    graph_dir = (ROOT / "src" / "flow" / "graph").resolve()
    assert all(graph_dir in path.resolve().parents for path in readers), readers


def test_legacy_flag_leaves_every_existing_entry_point_unchanged(monkeypatch):
    flow = S.build_flow("receptionist", "restaurant")
    utterances = [
        "Halo",
        "Saya mau reservasi meja",
        "untuk empat orang besok jam tujuh malam",
        "nama saya Budi",
    ]

    def snapshot() -> dict:
        state = ask_gate.FlightState()
        state.need_id = flow["needs"][0]["id"]
        return {
            "replay": trace.replay(flow, utterances).as_dict(),
            "hint": runtime.turn_hint(state, flow),
            "ask": render.ask_text(flow["needs"][0]["fields"][0], "id"),
            "greeting": render.greeting_of({"name": "Klinik Sehat", "language": "id"}),
            "refusal": ask_gate.looks_like_refusal("tidak, terima kasih"),
            "human": ask_gate.looks_like_human_request("boleh bicara dengan orang?"),
        }

    monkeypatch.delenv(ENV_VAR, raising=False)
    before = snapshot()

    monkeypatch.setenv(ENV_VAR, LEGACY)
    assert snapshot() == before

    # Even the opt-in value changes nothing until an entry point opts in.
    monkeypatch.setenv(ENV_VAR, LANGGRAPH)
    assert snapshot() == before

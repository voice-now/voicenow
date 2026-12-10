"""Run-1 LangGraph compiler: build, edge_order, literal say, prompt turns."""
from __future__ import annotations

import pytest

from src.flow.graph import BASE_PROMPT, GraphError, compile_graph

START = "start_node"


def four_node_flow() -> dict:
    return {
        "version": 2,
        "nodes": {
            START: {"type": "start", "edge_order": ["e1"]},
            "greet": {
                "type": "say",
                "message": {"mode": "literal", "text": "Halo"},
                "edge_order": ["e2"],
            },
            "agent": {
                "type": "prompt_agent",
                "additional_prompt": "Jawab pertanyaan jam buka.",
                "edge_order": ["e3"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": START,
                "target": "greet",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "greet",
                "target": "agent",
                "forward_condition": {"type": "unconditional"},
            },
            "e3": {
                "source": "agent",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def branching_flow(order: list[str], sentences: dict[str, str]) -> dict:
    """greet has two outgoing llm edges, both of which the fake model accepts."""
    return {
        "version": 2,
        "nodes": {
            START: {"type": "start", "edge_order": ["e_start"]},
            "greet": {
                "type": "say",
                "message": {"mode": "literal", "text": "Halo"},
                "edge_order": order,
            },
            "end_a": {"type": "end", "outcome": "success"},
            "end_b": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": START,
                "target": "greet",
                "forward_condition": {"type": "unconditional"},
            },
            "e_a": {
                "source": "greet",
                "target": "end_a",
                "forward_condition": {"type": "llm", "sentence": sentences["e_a"]},
            },
            "e_b": {
                "source": "greet",
                "target": "end_b",
                "forward_condition": {"type": "llm", "sentence": sentences["e_b"]},
            },
        },
    }


def test_compiles_and_runs_a_four_node_flow():
    seen: list[str] = []

    def llm(messages, text):
        seen.append(text)
        if text == BASE_PROMPT + "\n\nJawab pertanyaan jam buka.":
            return "Kami buka 09.00-17.00."
        return True

    graph = compile_graph(four_node_flow(), llm=llm, checkpointer=None)
    final = graph.invoke(
        {"messages": [], "node_id": "", "variables": {"seed": 7}}
    )
    assert final["node_id"] == "end_node"
    assert final["messages"] == [
        {"role": "assistant", "content": "Halo"},
        {"role": "assistant", "content": "Kami buka 09.00-17.00."},
    ]
    # variables stays caller-owned and round-trips through the graph.
    assert final["variables"] == {"seed": 7}
    assert seen == [BASE_PROMPT + "\n\nJawab pertanyaan jam buka."]


def test_unknown_node_type_fails_with_the_type_name():
    flow = four_node_flow()
    flow["nodes"]["agent"]["type"] = "teleport"
    with pytest.raises(GraphError) as excinfo:
        compile_graph(flow, llm=lambda messages, text: True)
    assert "unknown node type 'teleport'" in str(excinfo.value)
    assert "teleport" in excinfo.value.errors[0]


def test_edge_order_is_respected_when_both_llm_conditions_are_true():
    sentences = {"e_a": "Pergi ke A?", "e_b": "Pergi ke B?"}
    calls: list[str] = []

    def llm(messages, text):
        calls.append(text)
        return True

    first = compile_graph(branching_flow(["e_a", "e_b"], sentences), llm=llm)
    assert first.invoke({"messages": [], "node_id": "", "variables": {}})["node_id"] == "end_a"
    assert calls == ["Pergi ke A?"]

    calls.clear()
    second = compile_graph(branching_flow(["e_b", "e_a"], sentences), llm=llm)
    assert second.invoke({"messages": [], "node_id": "", "variables": {}})["node_id"] == "end_b"
    assert calls == ["Pergi ke B?"]


def test_literal_say_does_not_call_the_model():
    def llm(messages, text):  # pragma: no cover - must never run
        raise AssertionError("literal say must not call the model")

    flow = four_node_flow()
    flow["nodes"]["greet"]["edge_order"] = ["e_greet_end"]
    flow["edges"]["e_greet_end"] = {
        "source": "greet",
        "target": "end_node",
        "forward_condition": {"type": "unconditional"},
    }
    del flow["edges"]["e2"]
    del flow["nodes"]["agent"]
    del flow["edges"]["e3"]

    final = compile_graph(flow, llm=llm).invoke(
        {"messages": [], "node_id": "", "variables": {}}
    )
    assert final["messages"] == [{"role": "assistant", "content": "Halo"}]


def test_false_llm_condition_finishes_instead_of_dead_ending():
    flow = four_node_flow()
    flow["edges"]["e2"]["forward_condition"] = {"type": "llm", "sentence": "Lanjut?"}
    final = compile_graph(flow, llm=lambda messages, text: False).invoke(
        {"messages": [], "node_id": "", "variables": {}}
    )
    # greet's only edge is llm e2; with a false condition the graph ends there
    # rather than hanging or raising inside the router.
    assert final["node_id"] == "greet"
    assert final["messages"] == [{"role": "assistant", "content": "Halo"}]


def test_prompt_agent_additional_prompt_is_turn_only():
    flow = four_node_flow()
    flow["nodes"]["agent"]["edge_order"] = ["e_agent_end"]
    flow["edges"]["e_agent_end"] = {
        "source": "agent",
        "target": "end_node",
        "forward_condition": {"type": "llm", "sentence": "Selesai?"},
    }
    del flow["edges"]["e3"]

    calls: list[tuple[list[dict], str]] = []

    def llm(messages, text):
        calls.append((messages, text))
        if text.startswith(BASE_PROMPT):
            return "Jawaban agen."
        return True

    final = compile_graph(flow, llm=llm).invoke(
        {"messages": [], "node_id": "", "variables": {}}
    )
    assert final["messages"] == [
        {"role": "assistant", "content": "Halo"},
        {"role": "assistant", "content": "Jawaban agen."},
    ]
    agent_messages, agent_prompt = calls[0]
    assert "Jawab pertanyaan jam buka." in agent_prompt
    assert agent_messages[0]["role"] == "system"
    assert "Jawab pertanyaan jam buka." in agent_messages[0]["content"]
    # The condition turn must not carry the extra instruction again.
    condition_messages, condition_sentence = calls[1]
    assert condition_sentence == "Selesai?"
    assert all(
        "Jawab pertanyaan jam buka." not in str(message.get("content", ""))
        for message in condition_messages
    )

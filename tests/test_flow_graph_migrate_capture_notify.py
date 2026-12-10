"""Run-2c1 end to end on a migrated step list: ask capture plus team notify."""
from __future__ import annotations

from typing import Any

import pytest

from src.flow.graph import compile_graph
from src.flow.graph.migrate import migrate_steps_document


def ask_with_notify() -> dict[str, Any]:
    return {
        "name": "ask and notify",
        "trigger": {"type": "request_new"},
        "steps": [
            {
                "id": "a1",
                "type": "ask",
                "text": "Mau reservasi?",
                "answer": "yesno",
                "yes": [{"id": "n1", "type": "notify", "text": "Ya: {nama}"}],
                "no": [{"id": "n2", "type": "notify", "text": "Tidak: {nama}"}],
            }
        ],
    }


def test_migration_adds_capture_to_ask_and_team_channel_to_notify():
    document = migrate_steps_document(ask_with_notify()).document
    assert document["nodes"]["a1"]["capture"] == [
        {"key": "answer_a1", "kind": "yesno", "ask": "Mau reservasi?"},
        {"key": "jawaban", "kind": "yesno", "ask": "Mau reservasi?"},
    ]
    assert document["nodes"]["n1"]["channel"] == "team"
    assert document["nodes"]["n2"]["channel"] == "team"


@pytest.mark.parametrize(
    ("answer", "node_id", "text"),
    [
        ("iya", "n1", "Ya: Budi"),
        ("entahlah", "n2", "Tidak: Budi"),
    ],
)
def test_the_captured_answer_picks_the_lane_and_notifies_the_team(
    answer: str, node_id: str, text: str
) -> None:
    document = migrate_steps_document(ask_with_notify()).document
    calls: list[dict[str, Any]] = []
    graph = compile_graph(
        document,
        llm=lambda messages, prompt: "",
        notifier=lambda payload: calls.append(payload),
    )

    final = graph.invoke(
        {
            "messages": [{"role": "user", "content": answer}],
            "node_id": "",
            "variables": {"nama": "Budi"},
        }
    )

    captured = "Ya" if answer == "iya" else None
    if captured is None:
        assert final["variables"].get("answer_a1") is None
        assert final["variables"].get("jawaban") is None
    else:
        assert final["variables"]["answer_a1"] == captured
        assert final["variables"]["jawaban"] == captured
    assert [
        message for message in final["messages"] if message["role"] == "assistant"
    ] == []
    assert calls == [{"text": text, "node_id": node_id, "conversation_id": ""}]
    assert final["node_id"] == "end_node"

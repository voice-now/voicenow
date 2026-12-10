"""Run-2c1 team notify: a say on the team channel reaches the injected notifier."""
from __future__ import annotations

from typing import Any

from src.flow.graph import START_NODE_ID, compile_graph


def assistant_messages(final: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        message
        for message in final.get("messages") or []
        if message.get("role") == "assistant"
    ]


def notify_flow(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": 2,
        "nodes": {
            START_NODE_ID: {"type": "start", "edge_order": ["e1"]},
            "notify": {**node, "edge_order": ["e2"]},
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": START_NODE_ID,
                "target": "notify",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "notify",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def run_notify(
    node: dict[str, Any],
    *,
    variables: dict[str, Any] | None = None,
    notifier: Any = None,
    conversation_id: str = "conv-1",
) -> dict[str, Any]:
    graph = compile_graph(
        notify_flow(node),
        llm=lambda messages, prompt: "",
        notifier=notifier,
    )
    return graph.invoke(
        {
            "messages": [{"role": "user", "content": "halo"}],
            "node_id": "",
            "variables": dict(variables or {}),
            "conversation_id": conversation_id,
        }
    )


def team_say() -> dict[str, Any]:
    return {
        "type": "say",
        "channel": "team",
        "message": {"mode": "literal", "text": "Booking baru: {nama}"},
    }


def test_team_channel_calls_the_notifier_once_and_emits_no_assistant_message():
    calls: list[dict[str, Any]] = []

    def notifier(payload: dict[str, Any]) -> None:
        calls.append(payload)

    final = run_notify(team_say(), variables={"nama": "Budi"}, notifier=notifier)

    assert calls == [
        {
            "text": "Booking baru: Budi",
            "node_id": "notify",
            "conversation_id": "conv-1",
        }
    ]
    assert assistant_messages(final) == []
    assert "warnings" not in final or final["warnings"] == []
    # The notify does not end the turn: the outgoing edge still runs.
    assert final["node_id"] == "end_node"


def test_a_raising_notifier_is_swallowed_with_a_warning():
    def notifier(payload: dict[str, Any]) -> None:
        raise RuntimeError("transport down")

    final = run_notify(team_say(), variables={"nama": "Budi"}, notifier=notifier)

    assert assistant_messages(final) == []
    assert final["node_id"] == "end_node"
    assert any(
        "team notify failed" in warning and "transport down" in warning
        for warning in final["warnings"]
    )


def test_a_team_notify_without_a_notifier_is_a_warning_not_a_message():
    final = run_notify(team_say(), variables={"nama": "Budi"})
    assert assistant_messages(final) == []
    assert any("no notifier" in warning for warning in final["warnings"])


def test_customer_channel_is_the_default_and_still_appends_a_message():
    calls: list[dict[str, Any]] = []

    def notifier(payload: dict[str, Any]) -> None:
        calls.append(payload)

    node = {"type": "say", "message": {"mode": "literal", "text": "Halo {nama}"}}
    final = run_notify(node, variables={"nama": "Budi"}, notifier=notifier)

    assert assistant_messages(final) == [{"role": "assistant", "content": "Halo Budi"}]
    assert calls == []


def test_explicit_customer_channel_matches_the_default():
    calls: list[dict[str, Any]] = []

    def notifier(payload: dict[str, Any]) -> None:
        calls.append(payload)

    node = {
        "type": "say",
        "channel": "customer",
        "message": {"mode": "literal", "text": "Halo {nama}"},
    }
    final = run_notify(node, variables={"nama": "Budi"}, notifier=notifier)

    assert assistant_messages(final) == [{"role": "assistant", "content": "Halo Budi"}]
    assert calls == []


def test_team_notify_uses_the_same_template_syntax_as_other_messages():
    calls: list[dict[str, Any]] = []

    def notifier(payload: dict[str, Any]) -> None:
        calls.append(payload)

    node = {
        "type": "say",
        "channel": "team",
        "message": {"mode": "literal", "text": "{nama} meminta {kebutuhan}"},
    }
    run_notify(
        node,
        variables={"nama": "Budi", "kebutuhan": "reservasi meja"},
        notifier=notifier,
    )

    assert calls[0]["text"] == "Budi meminta reservasi meja"

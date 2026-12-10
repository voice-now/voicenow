"""Run-2e: the graph's node prompt reaches the orchestrator's own model turn.

S1 - with no model bound, a ``prompt_agent`` node reports the exact prompt it
would have sent (``{"kind": "prompt"}``), writes it into graph state, and the
next normal turn clears it. A ``say`` or ``tool`` node never produces one.

S2 - the inbound WhatsApp and webchat turn stores that prompt on the turn; the
compose step appends it once, last, for that turn only. A turn without it is
byte-identical to before, and the knowledge and language sections survive.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from src.contracts.d24 import ChannelInboundEvent
from src.flow.graph import BASE_PROMPT, TURN_PROMPT_VARIABLE, checkpoints
from src.flow.graph.session import run_graph_turn, turn_reply
from src.flow.schema import default_flow_for_vertical
from src.orchestrator import whatsapp as orch
from src.providers.llm import LLMRequest, LLMResponse
from src.providers.registry import ProviderRegistry
from src.providers.stub import StubLLMProvider

TENANT = "11111111-1111-4111-8111-111111111111"
PEER = "628111222333"
NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
ADDITIONAL = "Jawab hanya jam buka: 09.00-17.00."
NODE_PROMPT = f"{BASE_PROMPT}\n\n{ADDITIONAL}"
ANSWER = "Kami buka 09.00-17.00."


# ------------------------------------------------------------- documents ---


def prompt_doc(additional: str = ADDITIONAL) -> dict[str, Any]:
    """start -> prompt_agent -> end, the message producer left to the host model."""
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e1"]},
            "agent": {
                "type": "prompt_agent",
                "additional_prompt": additional,
                "edge_order": ["e2"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": "start_node",
                "target": "agent",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "agent",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def say_doc(text: str = "Halo.") -> dict[str, Any]:
    """start -> say -> end: a deterministic message, no model turn."""
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e1"]},
            "greet": {
                "type": "say",
                "message": {"mode": "literal", "text": text},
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


def tool_doc() -> dict[str, Any]:
    """start -> tool -> end: a side effect, never a prompt."""
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e1"]},
            "lookup": {
                "type": "tool",
                "tool": "lookup",
                "arguments": {},
                "result_key": "result",
                "edge_order": ["e2"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": "start_node",
                "target": "lookup",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "lookup",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


# --------------------------------------------------------------- S1 graph ---


def test_a_prompt_agent_without_a_model_reports_the_exact_prompt():
    reply = turn_reply(
        prompt_doc(),
        [{"role": "user", "content": "halo"}],
        tenant_id=TENANT,
        conversation_id="conv-prompt",
    )
    assert reply == {"kind": "prompt", "prompt": NODE_PROMPT}


def test_the_reported_prompt_is_written_into_graph_state():
    state = run_graph_turn(
        prompt_doc(),
        [{"role": "user", "content": "halo"}],
        tenant_id=TENANT,
        conversation_id="conv-prompt",
    )
    assert state["variables"][TURN_PROMPT_VARIABLE] == NODE_PROMPT
    # No model was bound, so the graph invented no assistant message.
    assert state["messages"] == [{"role": "user", "content": "halo"}]


def test_an_injected_model_answers_and_no_prompt_is_reported():
    calls: list[str] = []

    def model(messages: list[dict[str, Any]], text: str) -> bool | str:
        calls.append(text)
        if text.startswith(BASE_PROMPT):
            return ANSWER
        return True

    reply = turn_reply(
        prompt_doc(),
        [{"role": "user", "content": "halo"}],
        tenant_id=TENANT,
        conversation_id="conv-model",
        llm=model,
    )
    assert reply == {"kind": "reply", "text": ANSWER}
    assert calls == [NODE_PROMPT]

    state = run_graph_turn(
        prompt_doc(),
        [{"role": "user", "content": "halo"}],
        tenant_id=TENANT,
        conversation_id="conv-model",
        llm=model,
    )
    assert TURN_PROMPT_VARIABLE not in state.get("variables", {})
    assert state["messages"][-1] == {"role": "assistant", "content": ANSWER}


def test_the_next_normal_turn_clears_the_previous_prompt():
    saver = InMemorySaver()
    kwargs = dict(tenant_id=TENANT, conversation_id="conv-clear", checkpointer=saver)
    first = run_graph_turn(
        prompt_doc(), [{"role": "user", "content": "halo"}], **kwargs
    )
    assert first["variables"][TURN_PROMPT_VARIABLE] == NODE_PROMPT

    second = run_graph_turn(
        say_doc("Halo lagi."),
        [{"role": "user", "content": "halo"}, {"role": "user", "content": "lagi"}],
        **kwargs,
    )
    assert TURN_PROMPT_VARIABLE not in second.get("variables", {})
    assert second["messages"][-1] == {"role": "assistant", "content": "Halo lagi."}


def test_a_caller_seeded_prompt_never_reaches_a_stateless_turn():
    """The engine clears the key even when a caller passes one in."""
    reply = turn_reply(
        say_doc("Halo."),
        [{"role": "user", "content": "halo"}],
        tenant_id=TENANT,
        conversation_id="conv-seeded",
        variables={TURN_PROMPT_VARIABLE: NODE_PROMPT},
    )
    assert reply == {"kind": "reply", "text": "Halo."}


def test_a_say_node_never_injects_a_prompt():
    state = run_graph_turn(
        say_doc("Halo."),
        [{"role": "user", "content": "halo"}],
        tenant_id=TENANT,
        conversation_id="conv-say",
    )
    assert TURN_PROMPT_VARIABLE not in state["variables"]
    assert turn_reply(
        say_doc("Halo."),
        [{"role": "user", "content": "halo"}],
        tenant_id=TENANT,
        conversation_id="conv-say",
    ) == {"kind": "reply", "text": "Halo."}


def test_a_tool_node_never_injects_a_prompt():
    tools = {"lookup": lambda **kwargs: {"ok": True}}
    state = run_graph_turn(
        tool_doc(),
        [{"role": "user", "content": "halo"}],
        tenant_id=TENANT,
        conversation_id="conv-tool",
        tools=tools,
    )
    assert TURN_PROMPT_VARIABLE not in state["variables"]
    assert state["variables"]["result"] == {"ok": True}
    assert turn_reply(
        tool_doc(),
        [{"role": "user", "content": "halo"}],
        tenant_id=TENANT,
        conversation_id="conv-tool",
        tools=tools,
    ) is None


# ------------------------------------------------------------- S2 compose ---


def _profile(config: dict[str, Any] | None = None) -> orch.TenantProfile:
    return orch.TenantProfile(
        tenant_id=TENANT,
        name="Warung Senja",
        vertical="restaurant",
        agent_config=config or {"language": "id"},
        voice_id="v-1",
    )


def test_the_composed_prompt_is_byte_identical_without_a_node_prompt():
    profile = _profile()
    without = orch.system_prompt(profile)
    assert orch.system_prompt(profile, node_prompt="") == without

    with_prompt = orch.system_prompt(profile, node_prompt=NODE_PROMPT)
    # The whole no-prompt prompt survives byte for byte, then the one suffix.
    assert with_prompt == without + "\n\n" + NODE_PROMPT
    assert with_prompt.startswith(without)
    assert with_prompt.index(NODE_PROMPT) == len(without) + 2
    assert with_prompt.count(NODE_PROMPT) == 1
    assert without.count(NODE_PROMPT) == 0
    # The node prompt never replaces the knowledge or language sections.
    assert "## SUMBER_INFORMASI_BISNIS" in with_prompt
    assert "## BAHASA" in with_prompt


# ------------------------------------------------------- S2 inbound turns ---


class RecordingLLM(StubLLMProvider):
    """Records each request and answers with fixed text."""

    name = "recording-llm"

    def __init__(self, text: str = ANSWER) -> None:
        super().__init__()
        self.text = text
        self.requests: list[LLMRequest] = []

    async def complete(self, req: LLMRequest) -> LLMResponse:
        self.requests.append(req)
        return LLMResponse(text=self.text)


def _event(text: str, *, channel: str) -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel=channel,  # type: ignore[arg-type]
        tenant_id=TENANT,
        event_id=f"{channel}-in",
        kind="message",
        sender=PEER,
        recipient="1234567890",
        occurred_at=NOW,
        text=text,
    )


class _Harness:
    """The orchestrator with every data source injected; no database."""

    def __init__(self, graph: dict[str, Any]) -> None:
        self.config = {
            "flow": default_flow_for_vertical("restaurant"),
            "flow_graph": graph,
            "language": "id",
        }

    async def executor(self, name, args):
        return {"ok": True, "results": []}

    def run(self, event: ChannelInboundEvent, llm: RecordingLLM):
        registry = ProviderRegistry(environ={})
        registry.bind("llm", llm)
        return asyncio.run(
            orch.reply(
                TENANT,
                event,
                registry=registry,
                profile_loader=lambda tenant: _profile(self.config),
                history_reader=lambda tenant, conversation: ([], 0),
                tool_executor=self.executor,
            )
        )


@pytest.fixture
def graph_store(tmp_path, monkeypatch):
    """A private checkpoint store so the turn resumes the same thread."""
    monkeypatch.setenv("FLOW_ENGINE", "langgraph")
    monkeypatch.setenv(checkpoints.STORE_ENV_VAR, str(tmp_path / "flow_checkpoints.sqlite"))
    yield tmp_path
    checkpoints.reset()


@pytest.mark.parametrize("channel", ["whatsapp", "webchat"])
def test_the_inbound_turn_appends_the_node_prompt_for_this_turn(
    channel, graph_store
):
    harness = _Harness(prompt_doc())
    llm = RecordingLLM()

    result = harness.run(_event("halo", channel=channel), llm)

    assert result.ok and result.text == ANSWER
    assert len(llm.requests) == 1
    system = llm.requests[0].messages[0]
    assert system.role == "system"
    assert system.content == orch.system_prompt(
        _profile(harness.config), node_prompt=NODE_PROMPT
    )
    assert system.content.count(ADDITIONAL) == 1
    assert system.content.endswith(NODE_PROMPT)


@pytest.mark.parametrize("channel", ["whatsapp", "webchat"])
def test_two_turns_in_a_row_do_not_accumulate_the_previous_prompt(
    channel, graph_store
):
    harness = _Harness(prompt_doc())
    llm = RecordingLLM()

    first = harness.run(_event("halo", channel=channel), llm)
    second = harness.run(_event("lagi", channel=channel), llm)

    assert first.ok and second.ok
    assert len(llm.requests) == 2
    for request in llm.requests:
        system = request.messages[0]
        assert system.role == "system"
        assert system.content.count(ADDITIONAL) == 1
        assert system.content.count(NODE_PROMPT) == 1
        assert system.content.endswith(NODE_PROMPT)

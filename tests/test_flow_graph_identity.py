"""Run-2c5: every graph turn carries the stored conversation's identity.

The engine contract is checked directly (missing identity, one thread key, a
checkpoint-backed resume), then one test per production entry point asserts the
value that actually reaches the engine: WhatsApp inbound, webchat inbound, the
timer tick resume and the Uji agen draft endpoint.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

from src.contracts.d24 import ChannelInboundEvent
from src.flow.graph import checkpoints, identity, timers
from src.flow.graph.session import _deterministic_llm, run_graph_turn, turn_reply
from src.flow.graph import compile_graph
from src.orchestrator import whatsapp as orch
from src.providers.registry import ProviderRegistry

TENANT = "11111111-1111-4111-8111-111111111111"
OTHER_TENANT = "22222222-2222-4222-8222-222222222222"
PEER = "628111222333"
CONVERSATION = "628111222333"
NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------- documents ---


def say_graph(text: str = "Halo {nama}") -> dict[str, Any]:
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


def wait_graph() -> dict[str, Any]:
    """start -> bump(n+1) -> wait -> after -> end, with a timeout lane.

    ``bump`` proves whether a later turn re-entered ``start``: if the second
    message restarted the flow, the counter would be 2 instead of 1.
    """
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e1"]},
            "bump": {
                "type": "update_state",
                "updates": [{"key": "n", "expr": {"add": [{"$var": "n"}, 1]}}],
                "edge_order": ["e1b"],
            },
            "pause": {
                "type": "wait",
                "on_timeout": {
                    "after": {"amount": 15, "unit": "minute"},
                    "target": "timeout",
                },
                "edge_order": ["e2"],
            },
            "after": {
                "type": "say",
                "message": {"mode": "literal", "text": "Lanjut."},
                "edge_order": ["e3"],
            },
            "timeout": {
                "type": "say",
                "message": {"mode": "literal", "text": "Kadaluarsa."},
                "edge_order": ["e4"],
            },
            "end_after": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": "start_node",
                "target": "bump",
                "forward_condition": {"type": "unconditional"},
            },
            "e1b": {
                "source": "bump",
                "target": "pause",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "pause",
                "target": "after",
                "forward_condition": {"type": "unconditional"},
            },
            "e3": {
                "source": "after",
                "target": "end_after",
                "forward_condition": {"type": "unconditional"},
            },
            "e4": {
                "source": "timeout",
                "target": "end_after",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def no_timer(request: dict[str, Any]) -> None:
    return None


# ------------------------------------------------------- engine contract ---


@pytest.mark.parametrize(
    ("field", "kwargs"),
    [
        ("tenant_id", {"tenant_id": None, "conversation_id": "c1"}),
        ("tenant_id", {"tenant_id": "", "conversation_id": "c1"}),
        ("tenant_id", {"tenant_id": "   ", "conversation_id": "c1"}),
        ("conversation_id", {"tenant_id": "t1", "conversation_id": None}),
        ("conversation_id", {"tenant_id": "t1", "conversation_id": ""}),
        ("conversation_id", {"tenant_id": "t1", "conversation_id": "  "}),
    ],
)
def test_a_turn_without_identity_fails_fast_naming_the_field(field, kwargs):
    with pytest.raises(ValueError) as excinfo:
        run_graph_turn(say_graph(), [{"role": "user", "content": "halo"}], **kwargs)
    assert field in str(excinfo.value)

    with pytest.raises(ValueError) as excinfo:
        turn_reply(say_graph(), [{"role": "user", "content": "halo"}], **kwargs)
    assert field in str(excinfo.value)


def test_identity_is_required_even_without_a_checkpointer():
    """A stateless turn still cannot run without the pair: there is no default thread."""
    with pytest.raises(ValueError) as excinfo:
        run_graph_turn(say_graph(), [{"role": "user", "content": "halo"}])
    assert "tenant_id" in str(excinfo.value)


def test_the_thread_id_is_composed_in_one_place():
    assert timers.thread_id is identity.thread_id
    assert identity.thread_id("t1", "c1") == "t1:c1"
    assert identity.thread_id(TENANT, CONVERSATION) != identity.thread_id(
        OTHER_TENANT, CONVERSATION
    )
    assert identity.thread_config("t1", "c1") == {
        "configurable": {"thread_id": "t1:c1"}
    }


def test_the_thread_key_is_defined_in_one_module_only():
    definers = [
        path
        for path in (ROOT / "src").rglob("*.py")
        if "def thread_id" in path.read_text(encoding="utf-8")
    ]
    assert definers == [ROOT / "src" / "flow" / "graph" / "identity.py"]


def test_the_turn_writes_the_validated_identity_into_the_graph_state():
    result = run_graph_turn(
        say_graph(),
        [{"role": "user", "content": "Halo"}],
        tenant_id=f" {TENANT} ",
        conversation_id=f" {CONVERSATION} ",
        variables={"nama": "Budi"},
    )
    assert result["tenant_id"] == TENANT
    assert result["conversation_id"] == CONVERSATION


# ---------------------------------------------- checkpointer isolation ---


def test_two_tenants_with_the_same_conversation_id_never_share_a_checkpoint():
    saver = InMemorySaver()
    first = run_graph_turn(
        say_graph(),
        [{"role": "user", "content": "halo dari A"}],
        tenant_id=TENANT,
        conversation_id=CONVERSATION,
        variables={"nama": "A"},
        checkpointer=saver,
    )
    second = run_graph_turn(
        say_graph(),
        [{"role": "user", "content": "halo dari B"}],
        tenant_id=OTHER_TENANT,
        conversation_id=CONVERSATION,
        variables={"nama": "B"},
        checkpointer=saver,
    )
    assert first["messages"][0]["content"] == "halo dari A"
    assert second["messages"][0]["content"] == "halo dari B"

    graph = compile_graph(
        say_graph(), llm=_deterministic_llm, checkpointer=saver
    )
    a = graph.get_state(identity.thread_config(TENANT, CONVERSATION)).values
    b = graph.get_state(identity.thread_config(OTHER_TENANT, CONVERSATION)).values
    assert a["messages"] == [{"role": "user", "content": "halo dari A"}, {
        "role": "assistant", "content": "Halo A"
    }]
    assert b["messages"] == [{"role": "user", "content": "halo dari B"}, {
        "role": "assistant", "content": "Halo B"
    }]
    assert a["tenant_id"] == TENANT and b["tenant_id"] == OTHER_TENANT
    # The store holds two threads, not one shared thread two tenants write to.
    assert set(saver.storage) == {
        identity.thread_id(TENANT, CONVERSATION),
        identity.thread_id(OTHER_TENANT, CONVERSATION),
    }


def test_the_checkpoint_saver_factory_is_tenant_agnostic_and_path_scoped(tmp_path):
    path = tmp_path / "flow_checkpoints.sqlite"
    checkpoints.reset(path)
    assert checkpoints.store_path(path) == path
    saver = checkpoints.checkpointer(path)
    assert isinstance(saver, SqliteSaver)
    assert checkpoints.checkpointer(path) is saver
    checkpoints.reset(path)


# ------------------------------------------------------- two-turn resume ---


def test_a_second_inbound_message_resumes_mid_flow():
    saver = InMemorySaver()
    kwargs = dict(
        tenant_id=TENANT,
        conversation_id=CONVERSATION,
        checkpointer=saver,
        timer=no_timer,
    )
    first = run_graph_turn(
        wait_graph(),
        [{"role": "user", "content": "halo"}],
        variables={"n": 0},
        **kwargs,
    )
    assert first["node_id"] == "pause"
    assert first["variables"]["n"] == 1
    assert first["__interrupt__"]

    second = run_graph_turn(
        wait_graph(),
        [
            {"role": "user", "content": "halo"},
            {"role": "user", "content": "halo lagi"},
        ],
        **kwargs,
    )
    assert not second.get("__interrupt__")
    assert second["node_id"] == "end_after"
    # ``bump`` ran once: the second message continued the paused turn instead
    # of starting a new run at ``start``.
    assert second["variables"]["n"] == 1
    assert [message["content"] for message in second["messages"]] == [
        "halo",
        "halo lagi",
        "Lanjut.",
    ]

    history = list(saver.list(identity.thread_config(TENANT, CONVERSATION)))
    visited = [
        (item.checkpoint.get("channel_values") or {}).get("node_id")
        for item in history
    ]
    assert visited.count("start_node") == 1
    assert visited.count("bump") == 1


def test_a_second_message_on_a_finished_thread_does_not_replay_history():
    saver = InMemorySaver()
    kwargs = dict(tenant_id=TENANT, conversation_id=CONVERSATION, checkpointer=saver)
    run_graph_turn(
        say_graph("Halo {nama}"),
        [{"role": "user", "content": "halo"}],
        variables={"nama": "Budi"},
        **kwargs,
    )
    second = run_graph_turn(
        say_graph("Halo {nama}"),
        [
            {"role": "user", "content": "halo"},
            {"role": "assistant", "content": "Halo Budi"},
            {"role": "user", "content": "halo lagi"},
        ],
        **kwargs,
    )
    assert [message["content"] for message in second["messages"]] == [
        "halo",
        "Halo Budi",
        "halo lagi",
        "Halo Budi",
    ]


def test_turn_reply_resumes_the_same_thread_and_returns_the_new_reply():
    saver = InMemorySaver()
    kwargs = dict(
        tenant_id=TENANT,
        conversation_id=CONVERSATION,
        checkpointer=saver,
        timer=no_timer,
    )
    run_graph_turn(
        wait_graph(), [{"role": "user", "content": "halo"}], variables={"n": 0}, **kwargs
    )
    reply = turn_reply(
        wait_graph(),
        [
            {"role": "user", "content": "halo"},
            {"role": "user", "content": "halo lagi"},
        ],
        **kwargs,
    )
    assert reply == {"kind": "reply", "text": "Lanjut."}


def test_turn_reply_ignores_a_previous_turns_assistant_message():
    """A checkpointed result repeats the conversation; only this turn's message counts."""
    flow = {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e1"]},
            "bump": {
                "type": "update_state",
                "updates": [{"key": "n", "expr": {"add": [{"$var": "n"}, 1]}}],
                "edge_order": ["e2", "e3"],
            },
            "once": {
                "type": "say",
                "message": {"mode": "literal", "text": "Sekali saja."},
                "edge_order": ["e4"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e1": {
                "source": "start_node",
                "target": "bump",
                "forward_condition": {"type": "unconditional"},
            },
            "e2": {
                "source": "bump",
                "target": "once",
                "forward_condition": {
                    "type": "expression",
                    "expr": {"eq": [{"$var": "n"}, 1]},
                },
            },
            "e3": {
                "source": "bump",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
            "e4": {
                "source": "once",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }
    saver = InMemorySaver()
    kwargs = dict(tenant_id=TENANT, conversation_id=CONVERSATION, checkpointer=saver)
    first = turn_reply(
        flow, [{"role": "user", "content": "halo"}], variables={"n": 0}, **kwargs
    )
    assert first == {"kind": "reply", "text": "Sekali saja."}

    second = turn_reply(
        flow,
        [
            {"role": "user", "content": "halo"},
            {"role": "assistant", "content": "Sekali saja."},
            {"role": "user", "content": "halo lagi"},
        ],
        **kwargs,
    )
    assert second is None


# ----------------------------------------------------------- entry points ---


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
        tenant_id=TENANT, name="Warung Senja", vertical="restaurant",
        agent_config=config, voice_id="v-1",
    )


class _Harness:
    """The orchestrator with every data source injected; no database."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.rows: list[dict[str, Any]] = []

    async def executor(self, name, args):
        return {"ok": True, "results": []}

    def run(self, event: ChannelInboundEvent):
        return asyncio.run(
            orch.reply(
                TENANT,
                event,
                registry=ProviderRegistry(environ={}),
                profile_loader=lambda tenant: _profile(self.config),
                history_reader=lambda tenant, conversation: (self.rows, 0),
                tool_executor=self.executor,
            )
        )


def _flow_config(graph: dict[str, Any]) -> dict[str, Any]:
    from src.flow.schema import default_flow_for_vertical

    return {"flow": default_flow_for_vertical("restaurant"), "flow_graph": graph}


def _capture_engine(monkeypatch) -> dict[str, Any]:
    """Patch the session entry so the test can read the identity it received."""
    import src.flow.graph.session as session

    captured: dict[str, Any] = {}

    def fake_turn_reply(document, turns, **kwargs):
        # Mirror the engine contract: a call site that invents no identity
        # cannot get past this point.
        identity.require_identity(
            tenant_id=kwargs.get("tenant_id"),
            conversation_id=kwargs.get("conversation_id"),
        )
        captured["document"] = document
        captured["turns"] = turns
        captured.update(kwargs)
        return {"kind": "reply", "text": "dari graph"}

    monkeypatch.setattr(session, "turn_reply", fake_turn_reply)
    monkeypatch.setattr(checkpoints, "checkpointer", lambda *a, **k: InMemorySaver())
    return captured


def test_the_whatsapp_inbound_path_passes_the_stored_conversation_identity(
    monkeypatch,
):
    monkeypatch.setenv("FLOW_ENGINE", "langgraph")
    captured = _capture_engine(monkeypatch)
    result = _Harness(_flow_config(say_graph())).run(_event("halo"))

    assert result.ok and result.text == "dari graph"
    # The tenant is the profile's stored tenant; the conversation is the
    # inbox_threads key the inbound message was recorded on.
    assert captured["tenant_id"] == TENANT
    assert captured["conversation_id"] == CONVERSATION
    assert captured["checkpointer"] is not None


def test_the_webchat_inbound_path_passes_the_site_scoped_conversation_identity(
    monkeypatch,
):
    monkeypatch.setenv("FLOW_ENGINE", "langgraph")
    captured = _capture_engine(monkeypatch)
    # The widget session id is generated by the browser; the adapter turns it
    # into a site-scoped conversation id, which is what the engine must see.
    session_conversation = "site-abc:session-1"
    result = _Harness(_flow_config(say_graph())).run(
        _event("halo", channel="webchat", sender=session_conversation)
    )

    assert result.ok and result.text == "dari graph"
    assert captured["tenant_id"] == TENANT
    assert captured["conversation_id"] == session_conversation


def test_a_profile_without_a_tenant_never_reaches_the_engine(monkeypatch):
    monkeypatch.setenv("FLOW_ENGINE", "langgraph")
    captured = _capture_engine(monkeypatch)
    config = _flow_config(say_graph())
    harness = _Harness(config)

    def empty_tenant(tenant: str) -> orch.TenantProfile:
        return orch.TenantProfile(tenant_id="", name="x", agent_config=config)

    result = asyncio.run(
        orch.reply(
            TENANT,
            _event("halo"),
            registry=ProviderRegistry(environ={}),
            profile_loader=empty_tenant,
            history_reader=lambda tenant, conversation: ([], 0),
            tool_executor=harness.executor,
        )
    )
    # The graph step fails soft into the model answer; no turn was invented.
    assert captured == {}
    assert result.ok is False or getattr(result, "text", "") != "dari graph"


class _TickSnapshot:
    def __init__(self, values: dict[str, Any]) -> None:
        self.values = values
        self.tasks: tuple = ()
        self.next: tuple = ()


class _TickGraph:
    """A fake graph that records the config and command the tick resumes with."""

    def __init__(self, values: dict[str, Any]) -> None:
        self.values = values
        self.calls: list[tuple[Any, dict[str, Any]]] = []

    def get_state(self, config: dict[str, Any]) -> _TickSnapshot:
        return _TickSnapshot(self.values)

    def invoke(self, command: Any, config: dict[str, Any], **kwargs: Any) -> dict:
        self.calls.append((command, config))
        return {"node_id": "after"}


def _schedule(conn: Any, tenant_id: str) -> None:
    timers.schedule(
        conn,
        tenant_id=tenant_id,
        conversation_id=CONVERSATION,
        node_id="ask",
        reason="prompt_agent",
        due_at=datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc),
        payload={"kind": timers.TIMEOUT_KIND, "entry": "__ask_timeout__", "target": "after"},
    )


def test_the_timer_tick_resume_passes_the_timer_rows_identity(tmp_path):
    conn = timers.connect(tmp_path / "flow_timers.sqlite")
    _schedule(conn, TENANT)
    seen: list[tuple[str, str]] = []
    graph = _TickGraph({"node_id": "ask"})

    def graph_for(tenant_id: str, conversation_id: str) -> _TickGraph:
        seen.append((tenant_id, conversation_id))
        return graph

    summary = timers.run_tick(conn, None, NOW, graph_for=graph_for)

    assert summary["fired"] == 1
    assert seen == [(TENANT, CONVERSATION)]
    command, config = graph.calls[0]
    assert config["configurable"]["thread_id"] == f"{TENANT}:{CONVERSATION}"
    # A checkpoint written before run 2c5 has no tenant in state; the timer row
    # supplies it so the resumed turn schedules a scoped timer.
    assert command.update == {
        "tenant_id": TENANT,
        "conversation_id": CONVERSATION,
    }


def test_the_timer_tick_does_not_repeat_an_update_on_a_scoped_checkpoint(tmp_path):
    conn = timers.connect(tmp_path / "flow_timers.sqlite")
    _schedule(conn, TENANT)
    graph = _TickGraph(
        {"node_id": "ask", "tenant_id": TENANT, "conversation_id": CONVERSATION}
    )

    timers.run_tick(conn, None, NOW, graph_for=lambda tenant, conv: graph)

    command, _config = graph.calls[0]
    # The channel is already written in this step on a retry; re-sending it
    # would raise InvalidUpdateError instead of running the lane again.
    assert command.update is None


# ------------------------------------------------------------------ Uji agen ---

ROW = {
    "id": TENANT,
    "name": "Warung Sari",
    "vertical": "restaurant",
    "status": "active",
    "agent_config": {"greeting": "Halo, Warung Sari."},
    "agent_config_draft": {"greeting": "Halo, Warung Sari."},
    "workflow_config": {},
    "config_published_at": None,
    "automation_enabled": True,
}


def test_the_uji_agen_draft_endpoint_passes_the_session_tenant_and_a_draft_thread(
    monkeypatch,
):
    import src.unified_server as us

    monkeypatch.setenv("SUPABASE_URL", "http://stub-supabase")
    monkeypatch.setattr(us, "_verify_jwt", lambda tok: {"sub": TENANT})
    monkeypatch.setenv("FLOW_ENGINE", "langgraph")
    captured = _capture_engine(monkeypatch)

    import src.unified_server_flow_routes as fr

    row = {
        **ROW,
        "agent_config_draft": {
            "greeting": "Halo, Warung Sari.",
            "flow_graph": say_graph(),
        },
    }
    monkeypatch.setattr(fr, "resolve_tenant_strict", lambda req: TENANT)
    monkeypatch.setattr(fr, "_tenant_row", lambda tid: dict(row))
    monkeypatch.setattr(fr, "_automations", lambda tid: [])

    from src.flow.schema import build_flow

    with TestClient(us.app) as client:
        response = client.post(
            "/api/agents/me/flow/uji",
            headers={"Authorization": "Bearer fake-token-for-tests"},
            json={"flow": build_flow("receptionist", "restaurant"), "utterances": ["halo"]},
        )

    assert response.status_code == 200, response.text
    assert response.json()["graph"] == {"kind": "reply", "text": "dari graph"}
    # The tenant is the verified session tenant; the conversation is that
    # tenant's draft rehearsal thread (no stored conversation exists for it).
    assert captured["tenant_id"] == TENANT
    assert captured["conversation_id"] == f"flow-draft:{TENANT}"
    assert captured.get("checkpointer") is None

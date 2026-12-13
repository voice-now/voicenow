"""Published Flow step lookup and its deterministic ask/link/capture/handoff answers.

Imported by ``src.orchestrator.whatsapp``; see the package docstring of
``src.orchestrator.parts.whatsapp``.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any


from src.orchestrator.parts.whatsapp.contracts import TenantProfile, VoiceAgentReply
from src.orchestrator.parts.whatsapp.settings import _CAPTURE_KEYS, log


def _flow_step(
    profile: TenantProfile, turns: list[dict[str, str]], *, conversation_id: str
) -> Any:
    """Published Flow step; ``None`` when the tenant has no Flow or it cannot be read.

    ``conversation_id`` is the stored Human Inbox conversation the inbound
    message was just recorded on (``inbox_threads`` key), computed by
    ``meta_runtime.conversation_for`` from the adapter's event - never a value
    a client can set. Together with ``profile.tenant_id`` (read from
    ``public.tenants``) it is the graph turn's identity (run 2c5); the engine
    refuses a turn without both.
    """
    from src.prompts.tenant_prompt import tenant_has_flow

    config = dict(profile.agent_config)
    if not tenant_has_flow(config):
        return None
    try:
        from src.flow.chat import ChatTurn, decide
        from src.flow.graph.flag import LANGGRAPH, flow_engine
        from src.flow.graph.checkpoints import checkpointer
        from src.flow.graph.locks import TurnBusy
        from src.flow.graph.session import stored_graph, turn_reply
        from src.flow.graph.timers import process_scheduler
        from src.flow.schema import flow_from_tenant

        # One selector for every conversation entry point. A tenant whose flow
        # is still version 1 has no graph document yet, so the legacy runtime
        # keeps handling it until scripts/migrate_flows_to_graph.py --apply has
        # run; that fallback is logged rather than silent.
        if flow_engine() == LANGGRAPH:
            graph = stored_graph(config)
            if graph is None:
                log.info(
                    "the graph engine is selected but no version-2 graph is stored; "
                    "using the legacy runtime until the flow is migrated"
                )
            else:
                try:
                    reply = turn_reply(
                        graph,
                        turns,
                        tenant_id=profile.tenant_id,
                        conversation_id=conversation_id,
                        # The conversation's thread: a second message resumes
                        # the checkpoint instead of starting a fresh one.
                        checkpointer=checkpointer(),
                        # The real durable scheduler, the same callable the
                        # timer tick binds: a wait or on_timeout node compiles
                        # and its timer survives this request.
                        timer=process_scheduler(),
                    )
                except TurnBusy as busy:
                    # The thread is still owned by another turn. Tell the
                    # customer instead of writing a second copy of the
                    # checkpoint; the warning was logged by the session.
                    return ChatTurn(
                        action="reply",
                        need={"id": "graph", "name": "busy"},
                        request=str(busy),
                        graph_reply=str(busy),
                    )
                if reply is None:
                    return None  # let the orchestrator's model answer
                if reply.get("kind") == "wait":
                    # The flow paused on purpose: no reply of its own, and no
                    # human handoff either.
                    return None
                if reply.get("kind") == "prompt":
                    # The graph has no model on this connection: carry the exact
                    # prompt it wanted so the orchestrator's own compose path
                    # can append it to this turn's instructions.
                    return ChatTurn(
                        action="prompt",
                        need={"id": "graph", "name": "prompt"},
                        node_prompt=str(reply.get("prompt") or ""),
                    )
                if reply.get("kind") == "handoff":
                    request = reply.get("handoff") or {}
                    reason = str(request.get("reason") or "handoff")
                    return ChatTurn(
                        action="graph_handoff",
                        need={"id": "graph", "name": reason},
                        graph_reply=reason,
                    )
                return ChatTurn(
                    action="reply",
                    need={"id": "graph", "name": "graph"},
                    request=str(reply.get("text") or ""),
                    graph_reply=str(reply.get("text") or ""),
                )

        flow, _migrated = flow_from_tenant(config, None, vertical=profile.vertical)
        offerings = config.get("offerings") if isinstance(config.get("offerings"), list) else None
        return decide(flow, turns, offerings, locale=profile.language)
    except Exception as exc:
        log.warning("chat flow unavailable (%s)", type(exc).__name__)
        return None


async def _apply_flow(
    step: Any, profile: TenantProfile, tool: Callable[..., Awaitable[dict]]
) -> VoiceAgentReply | None:
    """ask/link are answered deterministically; capture/handoff record then hand over to staff."""
    if getattr(step, "action", "") == "reply" and getattr(step, "graph_reply", ""):
        return VoiceAgentReply(True, text=step.graph_reply)
    if getattr(step, "action", "") == "graph_handoff" and getattr(step, "graph_reply", ""):
        text = (
            f"Saya teruskan ke tim ({step.graph_reply}). Mereka akan membalas di sini."
            if profile.indonesian
            else f"I've passed this to our team ({step.graph_reply}). They'll reply here."
        )
        return VoiceAgentReply(True, text=text, handoff_reason="workflow_handoff")
    if getattr(step, "action", "") == "prompt":
        # A node prompt is not an answer: the orchestrator's model writes the
        # reply with that prompt appended to this turn's instructions.
        return None
    if step is None or not step.need:
        return None
    name = str(step.need.get("name") or "request")
    indonesian = profile.indonesian
    if step.action == "ask" and step.question:
        return VoiceAgentReply(True, text=step.question)
    if step.action == "link":
        url = str(step.need.get("link") or "").strip()
        text = (
            f"Ini tautan untuk {name}: {url}"
            if indonesian
            else f"Here's the link for {name}: {url}"
        )
        return VoiceAgentReply(True, text=text)
    if step.action == "capture":
        slots = step.ticket_slots()
        result = await tool(
            "create_ticket",
            {k: slots[k] for k in _CAPTURE_KEYS if slots.get(k) not in (None, "")},
        )
        if not result.get("ok"):
            return VoiceAgentReply(False, reason="ticket_failed", detail=str(result.get("error") or "")[:200])
        text = (
            f"Terima kasih, permintaan {name} sudah saya catat dan teruskan ke tim. Mereka akan membalas di sini."
            if indonesian
            else f"Thanks, I've recorded your request ({name}) and passed it to our team. They'll reply here."
        )
        return VoiceAgentReply(True, text=text, handoff_reason="needs_staff_decision")
    if step.action == "handoff":
        text = (
            f"Saya teruskan soal {name} ke tim. Mereka akan membalas di sini."
            if indonesian
            else f"I've passed your request ({name}) to our team. They'll reply here."
        )
        return VoiceAgentReply(True, text=text, handoff_reason="workflow_handoff")
    return None  # answer/unmatched → LLM

"""Published Flow step lookup and its deterministic ask/link/capture/handoff answers.

Part of ``src/orchestrator/whatsapp.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any


from src.orchestrator.whatsapp import TenantProfile, VoiceAgentReply, _CAPTURE_KEYS, log


def _flow_step(profile: TenantProfile, turns: list[dict[str, str]]) -> Any:
    """Published Flow step; ``None`` when the tenant has no Flow or it cannot be read."""
    from src.prompts.tenant_prompt import tenant_has_flow

    config = dict(profile.agent_config)
    if not tenant_has_flow(config):
        return None
    try:
        from src.flow.chat import decide
        from src.flow.schema import flow_from_tenant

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

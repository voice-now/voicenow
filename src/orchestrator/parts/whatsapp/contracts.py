"""Orchestrator callables and reply types (tenant profile, voice reply).

Imported by ``src.orchestrator.whatsapp``; see the package docstring of
``src.orchestrator.parts.whatsapp``.
"""
from __future__ import annotations

import dataclasses
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from src.contracts.d24 import ChannelInboundEvent, MediaRef
from src.providers.base import AgentReply, AudioClip

ProfileLoader = Callable[[str], "TenantProfile"]
HistoryReader = Callable[[str, str], "tuple[Sequence[Mapping[str, Any]], int]"]
MediaFetcher = Callable[[str, MediaRef], Awaitable[AudioClip]]
ToolExecutor = Callable[[str, dict[str, Any]], Awaitable[Mapping[str, Any]]]
BookingHook = Callable[[str, str, ChannelInboundEvent], "AgentReply | None"]


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VoiceAgentReply(AgentReply):
    """``AgentReply`` plus an optional voice note and a handoff after the reply is sent.

    The inherited ``to_payload()`` intentionally never carries audio bytes.
    """

    audio: AudioClip | None = None
    handoff_reason: str | None = None


def as_voice_reply(reply: AgentReply, **extra: Any) -> VoiceAgentReply:
    base = {f.name: getattr(reply, f.name) for f in dataclasses.fields(AgentReply)}
    if isinstance(reply, VoiceAgentReply):
        base.update(audio=reply.audio, handoff_reason=reply.handoff_reason)
    base.update(extra)
    return VoiceAgentReply(**base)


@dataclass(frozen=True)
class TenantProfile:
    tenant_id: str
    name: str = ""
    vertical: str = ""
    agent_config: Mapping[str, Any] = field(default_factory=dict)
    voice_id: str = ""

    @property
    def language(self) -> str:
        # English-first default; an Indonesian deployment sets agent_config.language.
        return str(self.agent_config.get("language") or "en")

    @property
    def indonesian(self) -> bool:
        return self.language.strip().lower().startswith("id")

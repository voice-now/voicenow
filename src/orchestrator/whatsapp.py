"""Standalone WhatsApp chat & voice-note orchestrator (post-ElevenLabs parity).

One turn: (voice note → STT) → tenant profile → published Flow → LLM with
tenant-scoped tools (max :data:`MAX_TOOL_ROUNDS` rounds) → (optional TTS).
All vendor AI I/O goes through :mod:`src.providers.registry`; Graph traffic goes
through :mod:`src.channels.whatsapp_meta`.

Mode is read per call from ``AGENT_ORCHESTRATOR``:

* ``pipeline`` (default, and for unknown values): the deployment's default
  seam — in this repository that is the local turn pipeline.
* ``standalone``: this orchestrator is always used.
* ``auto``: this orchestrator is used only when an LLM provider is configured.

``elevenlabs`` is still accepted as an alias for ``pipeline`` so an existing
``.env`` keeps working; it is not the canonical value name any more.

Failures are always typed ``AgentReply(ok=False, reason=...)``; ``meta_runtime``
hands the conversation to the Human Inbox.

Split layout (``src/orchestrator/parts/whatsapp/``), loaded in this order by
``src/_source_parts.py``:

  settings   logger, budgets, mode aliases and the chat prompt rules
  contracts  injectable callables, ``VoiceAgentReply`` and ``TenantProfile``
  mode       ``AGENT_ORCHESTRATOR`` resolution and provider availability
  sources    the default DB/Graph/transport data sources
  turn       ticket key, history turns, tool specs/execution, system prompt
  flow_step  the published Flow lookup and its deterministic answers
  llm        the bounded tool-calling loop and the typed model answer
  voice      STT, fail-soft TTS and the reply upgrade
  stages     inbound guards, turn assembly and the ``reply`` entry point

This module is a monkeypatch seam: callers and tests swap ``load_profile`` and
the stage functions on this path. The parts are executed into this module's
namespace, not imported as submodules, so every call site keeps reading the
patched name, ``from src.orchestrator.whatsapp import ...`` and ``dir()`` stay
unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/whatsapp",
    (
        "settings",
        "contracts",
        "mode",
        "sources",
        "turn",
        "flow_step",
        "llm",
        "voice",
        "stages",
    ),
)

del load_parts

# Explicit self-imports keep the facade statically checkable: these names are
# executed into this namespace by ``load_parts`` above.
from src.orchestrator.whatsapp import (  # noqa: E402
    CHAT_RULES as CHAT_RULES,
    MAX_TOOL_ROUNDS as MAX_TOOL_ROUNDS,
    TEXT_BUDGET_S as TEXT_BUDGET_S,
    TOOL_NAMES as TOOL_NAMES,
    VOICE_BUDGET_S as VOICE_BUDGET_S,
    TenantProfile as TenantProfile,
    VoiceAgentReply as VoiceAgentReply,
    as_voice_reply as as_voice_reply,
    chat_call_id as chat_call_id,
    fetch_media as fetch_media,
    history_turns as history_turns,
    load_profile as load_profile,
    orchestrator_handles_audio as orchestrator_handles_audio,
    orchestrator_mode as orchestrator_mode,
    read_history as read_history,
    reply as reply,
    run_tool as run_tool,
    standalone_active as standalone_active,
    system_prompt as system_prompt,
    tool_specs as tool_specs,
)

__all__ = [
    "CHAT_RULES",
    "MAX_TOOL_ROUNDS",
    "TEXT_BUDGET_S",
    "TOOL_NAMES",
    "VOICE_BUDGET_S",
    "TenantProfile",
    "VoiceAgentReply",
    "as_voice_reply",
    "chat_call_id",
    "fetch_media",
    "history_turns",
    "load_profile",
    "orchestrator_handles_audio",
    "orchestrator_mode",
    "read_history",
    "reply",
    "run_tool",
    "standalone_active",
    "system_prompt",
    "tool_specs",
]

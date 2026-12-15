"""Standalone WhatsApp chat & voice-note orchestrator (post-ElevenLabs parity).

One turn: (voice note → STT) → tenant profile → published Flow → LLM with
tenant-scoped tools (max :data:`MAX_TOOL_ROUNDS` rounds) → (optional TTS).
All vendor AI I/O goes through :mod:`src.providers.registry`; Graph traffic goes
through :mod:`src.channels.whatsapp_meta`.

Mode is read per call from ``AGENT_ORCHESTRATOR`` (Decision 3A):

* ``auto`` (default, and when the variable is unset): this orchestrator is the
  unified default turn engine whenever an LLM provider is configured. When the
  tenant profile cannot be read (minimal/zero-DB install or a fresh tenant),
  the turn degrades cleanly to :func:`src.pipeline.turn.run_turn` — the neutral
  STT → LLM → TTS pipeline — instead of failing closed.
* ``standalone``: this orchestrator is used unconditionally, and an unreadable
  tenant profile is a typed ``profile_unavailable`` fail-closed handoff.
* ``pipeline`` (explicit): the local turn pipeline handles chat; this
  orchestrator is not selected automatically.

``elevenlabs`` is still accepted as an alias for ``pipeline`` so an existing
``.env`` keeps working; it is not the canonical value name any more.

Failures are always typed ``AgentReply(ok=False, reason=...)``; ``meta_runtime``
hands the conversation to the Human Inbox.

Split layout (``src/orchestrator/parts/whatsapp/``), imported in this order:

  settings   logger, budgets, mode aliases and the chat prompt rules
  contracts  injectable callables, ``VoiceAgentReply`` and ``TenantProfile``
  mode       ``AGENT_ORCHESTRATOR`` resolution and provider availability
  sources    the default DB/Graph/transport data sources
  turn       ticket key, history turns, tool specs/execution, system prompt
  flow_step  the published Flow lookup and its deterministic answers
  llm        the bounded tool-calling loop and the typed model answer
  voice      STT, fail-soft TTS and the reply upgrade
  stages     inbound guards, turn assembly and the ``reply`` entry point

This module is a monkeypatch seam: callers and tests swap ``load_profile``,
``read_history``, ``fetch_media``, ``run_tool``, the reply stages and
``TEXT_BUDGET_S`` on this path. The parts are ordinary modules; this module
imports them in order and re-exports every name. A call site that must honour a
patch made here reads the name from this module at call time
(``import src.orchestrator.whatsapp as _facade``), which keeps the seams working
while the code itself lives in a real module.
"""

from __future__ import annotations

import asyncio  # noqa: F401 - re-exported namespace
import copy  # noqa: F401 - re-exported namespace
import dataclasses  # noqa: F401 - re-exported namespace
import hashlib  # noqa: F401 - re-exported namespace
import json  # noqa: F401 - re-exported namespace
import logging  # noqa: F401 - re-exported namespace
import os  # noqa: F401 - re-exported namespace
import re  # noqa: F401 - re-exported namespace
from collections.abc import Awaitable, Callable, Mapping, Sequence  # noqa: F401
from dataclasses import dataclass, field  # noqa: F401 - re-exported namespace
from typing import Any, Final, Literal  # noqa: F401 - re-exported namespace

from src.contracts.d24 import ChannelInboundEvent, MediaRef  # noqa: F401
from src.providers.base import (  # noqa: F401 - re-exported namespace
    AgentReply,
    AudioClip,
    ProviderError,
    ProviderNotConfigured,
)
from src.providers.llm import (  # noqa: F401 - re-exported namespace
    LLMMessage,
    LLMRequest,
    LLMToolSpec,
)
from src.providers.registry import ProviderRegistry, get_registry  # noqa: F401
from src.providers.stt import STTRequest  # noqa: F401 - re-exported namespace
from src.providers.tts import TTSRequest, VoiceSpec  # noqa: F401 - re-exported namespace

# One responsibility per module; every name below is re-exported unchanged.
from src.orchestrator.parts.whatsapp.contracts import (  # noqa: F401
    BookingHook,
    HistoryReader,
    MediaFetcher,
    ProfileLoader,
    TenantProfile,
    ToolExecutor,
    VoiceAgentReply,
    as_voice_reply,
)
from src.orchestrator.parts.whatsapp.flow_step import _apply_flow, _flow_step  # noqa: F401
from src.orchestrator.parts.whatsapp.llm import (  # noqa: F401 - re-exported namespace
    _complete,
    _model_answer,
    _model_answer_reply,
)
from src.orchestrator.parts.whatsapp.mode import (  # noqa: F401 - re-exported namespace
    orchestrator_handles_audio,
    orchestrator_mode,
    standalone_active,
)
from src.orchestrator.parts.whatsapp.settings import (  # noqa: F401 - re-exported namespace
    CHAT_RULES,
    CHAT_RULES_ID,
    FLOW_TURNS,
    LLM_TURNS,
    LOCAL_TEXT_BUDGET_S,
    LOCAL_VOICE_BUDGET_S,
    MAX_REPLY_CHARS,
    MAX_TOOL_RESULT_CHARS,
    MAX_TOOL_ROUNDS,
    TEXT_BUDGET_S,
    TOOL_NAMES,
    VOICE_BUDGET_S,
    OrchestratorMode,
    _CAPTURE_KEYS,
    _DELIVERED,
    _MODE_ALIASES,
    _TENANT_UUID,
    _URL,
    log,
    turn_budget_s,
)
from src.orchestrator.parts.whatsapp.sources import (  # noqa: F401 - re-exported namespace
    booking_lookup,
    execute_tool,
    fetch_media,
    load_profile,
    read_history,
)
from src.orchestrator.parts.whatsapp.stages import (  # noqa: F401 - re-exported namespace
    _booking_offer,
    _conversation_turns,
    _inbound_message,
    _pipeline_fallback,
    _tenant_profile,
    _turn_tool,
    reply,
)
from src.orchestrator.parts.whatsapp.turn import (  # noqa: F401 - re-exported namespace
    _tool_params,
    chat_call_id,
    history_turns,
    run_tool,
    system_prompt,
    tool_specs,
)
from src.orchestrator.parts.whatsapp.voice import (  # noqa: F401 - re-exported namespace
    _finish,
    _speak,
    _transcribe,
)

__all__ = [
    "CHAT_RULES",
    "LOCAL_TEXT_BUDGET_S",
    "LOCAL_VOICE_BUDGET_S",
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
    "turn_budget_s",
]

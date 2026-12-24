"""Pipeline runtime stateless D-24: webhook → adapter → usage gate → ElevenLabs.

Tidak ada container per-tenant, tidak ada `tenant_bridge`, tidak ada Docker/SSH,
tidak ada QR/Playwright, dan tidak ada jalur Qwen. Satu proses control plane
memproses event masuk secara sinkron di request webhook:

1. :mod:`src.meta_events` memverifikasi payload lewat adapter kanal.
2. Adapter menormalkan event (`ChannelInboundEvent`).
3. Pesan **selalu** disimpan ke Human Inbox (Supabase) sebelum AI diputuskan.
4. :func:`src.channels.gate.preflight` menentukan AI boleh jalan atau tidak
   (usage habis → ``ai_paused_usage_limit``; ledger mati → fail-closed).
5. Balasan/panggilan diserahkan ke :mod:`src.meta_voice` (seam ElevenLabs).
6. Balasan chat mencatat 1 unit usage dengan id pesan masuk sebagai kunci idempotensi.

Fungsi `managed`/`writer` dipertahankan sebagai kompatibilitas baca untuk modul
lain (tiket/promise): sistem sekarang 100% official.

Split layout (``src/meta_runtime_parts/``), imported in this order:

  contracts  the EventOutcome payload and the module logger
  identity   conversation identity, usage-handoff reasons, read compat helpers
  inbox      inbound storage, handoff and chat access checks
  dispatch   channel binding, delivery window and reply dispatch
  calls      missed-call ticket and the usage-lease check for call events
  events     ``process_event`` and the audio/STT capability checks
  batch      ``process_events`` and the idle boot task

This module is a monkeypatch seam: tests and route code patch ``_binding``,
``get_adapter``, ``_chat_access_denial``, ``_stt_available`` and
``orchestrator_handles_audio`` on this path. The parts are ordinary modules; this
module imports them in order and re-exports every name. A call site that must
honour a patch made here reads the name from this module at call time
(``import src.meta_runtime as _facade``), which keeps the seams working while the
code itself lives in a real module.
"""

from __future__ import annotations

import asyncio  # noqa: F401 - re-exported namespace
import hashlib  # noqa: F401 - re-exported namespace
import json  # noqa: F401 - re-exported namespace
import logging  # noqa: F401 - re-exported namespace
import re  # noqa: F401 - re-exported namespace
from dataclasses import dataclass  # noqa: F401 - re-exported namespace
from datetime import datetime  # noqa: F401 - re-exported namespace
from typing import Any, Mapping  # noqa: F401 - re-exported namespace

from src import inbox_wa, meta_voice  # noqa: F401 - re-exported namespace
from src.channels import gate  # noqa: F401 - re-exported namespace
from src.channels.base import ChannelSendResult  # noqa: F401 - re-exported namespace
from src.channels.registry import get_adapter  # noqa: F401 - re-exported namespace
from src.contracts.d24 import (  # noqa: F401 - re-exported namespace
    PAUSED_USAGE_LIMIT,
    ChannelInboundEvent,
    MediaRef,
)
from src.orchestrator.whatsapp import orchestrator_handles_audio  # noqa: F401
from src.providers.base import AudioClip  # noqa: F401 - re-exported namespace

# One responsibility per module; every name below is re-exported unchanged.
from src.meta_runtime_parts.batch import process_events, run  # noqa: F401
from src.meta_runtime_parts.calls import _handoff_call, _process_call  # noqa: F401
from src.meta_runtime_parts.contracts import EventOutcome, log  # noqa: F401
from src.meta_runtime_parts.dispatch import (  # noqa: F401 - re-exported namespace
    _binding,
    _binding_issue,
    _dispatch_reply,
    _last_inbound,
)
from src.meta_runtime_parts.events import (  # noqa: F401 - re-exported namespace
    _audio_ref,
    _can_process_audio,
    _stt_available,
    process_event,
)
from src.meta_runtime_parts.identity import (  # noqa: F401 - re-exported namespace
    LEDGER_HANDOFF,
    USAGE_HANDOFF,
    _PEER,
    _peer,
    _worker,
    calling_unproven,
    conversation_for,
    conversation_for_event,
    managed,
    writer,
)
from src.meta_runtime_parts.inbox import (  # noqa: F401 - re-exported namespace
    _chat_access_denial,
    _handoff,
    _store_inbound,
)

__all__ = [
    "EventOutcome",
    "LEDGER_HANDOFF",
    "USAGE_HANDOFF",
    "calling_unproven",
    "conversation_for",
    "conversation_for_event",
    "managed",
    "process_event",
    "process_events",
    "run",
    "writer",
]

#!/usr/bin/env python3
"""Orchestrator fixture for slice 5c: WhatsApp reply stages and their payloads.

Run on two trees and compare byte for byte::

    python scripts/slice5c_orchestrator_fixture.py artifacts/slice5c_orch_base.json
    python scripts/slice5c_orchestrator_fixture.py artifacts/slice5c_orch_after.json
    cmp artifacts/slice5c_orch_base.json artifacts/slice5c_orch_after.json

The same file can be pointed at another checkout with ``SLICE5C_ROOT``::

    SLICE5C_ROOT=/path/to/base PYTHONPATH=/path/to/base \
        python /path/to/worktree/scripts/slice5c_orchestrator_fixture.py \
        artifacts/slice5c_orch_base.json

Three fixed turns cover the pipeline:

* an inbound text with history and a read tool call, then a final answer;
* an inbound voice note (STT -> answer -> TTS);
* a published-Flow handoff need answered deterministically.

Every stage function on ``src.orchestrator.whatsapp`` is wrapped for the turn,
so the fixture records the stage order, each stage's sanitised arguments and
result, every LLM request (messages, tool schemas, tool_choice) and the final
reply payload. Provider stubs do no network I/O. The wrappers are installed on
the module path itself, which is exactly the monkeypatch seam the split must
preserve: if a part read its own binding instead of the module namespace, the
recorded trace would differ.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import re
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(os.environ.get("SLICE5C_ROOT") or Path(__file__).resolve().parent.parent).resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

_ENV_CLEAR = (
    "AGENT_ORCHESTRATOR", "TENANT_ID", "TENANT_VERTICAL", "PUBLIC_BASE_URL",
    "APP_BASE_URL", "NEXT_PUBLIC_APP_URL", "TENANT_CALENDAR_ID", "TENANT_CALENDAR_TZ",
)
for _name in _ENV_CLEAR:
    os.environ.pop(_name, None)

from src.providers.stub import StubLLMProvider  # noqa: E402 - after ROOT is on sys.path

TENANT = "11111111-1111-1111-1111-111111111111"
PEER = "628111222333"
EVENT_AT = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)

# Only full ISO timestamps are clock-dependent (the greeting/time prompt blocks).
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?")
_STAGES = (
    "_inbound_message",
    "_tenant_profile",
    "_transcribe",
    "_booking_offer",
    "_conversation_turns",
    "_flow_step",
    "_apply_flow",
    "run_tool",
    "_model_answer",
    "_complete",
    "_model_answer_reply",
    "_speak",
    "_finish",
)


def _mask(value):
    return _ISO.sub("<timestamp>", value) if isinstance(value, str) else value


def _plain(value, key: str | None = None):
    """Deterministic, address-free rendering of one value."""
    from src.providers.base import AgentReply, AudioClip

    if isinstance(value, AudioClip):
        return {
            "audio": {
                "mime": value.mime,
                "bytes": len(value.data or b""),
                "sample_rate": value.sample_rate,
                "duration_s": value.duration_s,
            }
        }
    if isinstance(value, AgentReply):
        return {
            "reply": {
                "type": type(value).__name__,
                "ok": value.ok,
                "reason": value.reason,
                "detail": value.detail,
                "text": value.text,
                "booking_offer": value.booking_offer,
                "handoff_reason": getattr(value, "handoff_reason", None),
                "audio": _plain(value.audio) if isinstance(getattr(value, "audio", None), AudioClip) else None,
            }
        }
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            "dataclass": type(value).__name__,
            "fields": {
                field.name: _plain(getattr(value, field.name), field.name)
                for field in dataclasses.fields(value)
            },
        }
    if isinstance(value, Mapping):
        return {str(k): _plain(v, str(k)) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return _mask(value) if isinstance(value, str) else value
    if isinstance(value, datetime):
        return value.isoformat()
    if callable(value):
        return {"callable": getattr(value, "__qualname__", type(value).__name__)}
    return {"object": type(value).__name__}


def _llm_request(request) -> dict:
    return {
        "model": request.model,
        "temperature": request.temperature,
        "max_tokens": request.max_tokens,
        "tool_choice": request.tool_choice,
        "response_format": request.response_format,
        "timeout_s": request.timeout_s,
        "stop": list(request.stop),
        "messages": [
            {
                "role": message.role,
                "content": _mask(message.content),
                "name": message.name,
                "tool_call_id": message.tool_call_id,
                "tool_calls": [
                    {"id": call.id, "name": call.name, "arguments": _plain(call.arguments)}
                    for call in message.tool_calls
                ],
            }
            for message in request.messages
        ],
        "tools": [
            {"name": spec.name, "description": _mask(spec.description), "parameters": _plain(spec.parameters)}
            for spec in request.tools
        ],
    }


def _event(text: str | None, *, media=(), event_id: str = "wamid.IN"):
    from src.contracts.d24 import ChannelInboundEvent

    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id=event_id,
        kind="message",
        sender=PEER,
        recipient="1234567890",
        occurred_at=EVENT_AT,
        text=text,
        media=media,
    )


def _event_payload(event) -> dict:
    return {
        "channel": event.channel,
        "tenant_id": event.tenant_id,
        "event_id": event.event_id,
        "kind": event.kind,
        "sender": event.sender,
        "recipient": event.recipient,
        "text": event.text,
        "media": [
            {"kind": media.kind, "mime_type": media.mime_type, "provider_id": media.provider_id}
            for media in event.media
        ],
    }


class _Recorder:
    """Wrap every stage on the facade module and record order + payloads."""

    def __init__(self, orch) -> None:
        self.orch = orch
        self.calls: list[dict] = []
        self.saved: dict[str, object] = {}
        self.llm_requests: list[dict] = []

    def install(self) -> None:
        import inspect

        for name in _STAGES:
            original = getattr(self.orch, name)
            self.saved[name] = original
            if inspect.iscoroutinefunction(original):
                setattr(self.orch, name, self._async_wrap(name, original))
            else:
                setattr(self.orch, name, self._sync_wrap(name, original))

    def uninstall(self) -> None:
        for name, original in self.saved.items():
            setattr(self.orch, name, original)
        self.saved.clear()

    def _sync_wrap(self, name, original):
        def wrapper(*args, **kwargs):
            record = {"stage": name, "args": [_plain(arg) for arg in args], "kwargs": _plain(kwargs)}
            self.calls.append(record)
            try:
                result = original(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - the fixture records, never hides
                record["error"] = {"type": type(exc).__name__, "message": str(exc)}
                raise
            record["result"] = _plain(result)
            return result

        return wrapper

    def _async_wrap(self, name, original):
        async def wrapper(*args, **kwargs):
            record = {"stage": name, "args": [_plain(arg) for arg in args], "kwargs": _plain(kwargs)}
            self.calls.append(record)
            try:
                result = await original(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - the fixture records, never hides
                record["error"] = {"type": type(exc).__name__, "message": str(exc)}
                raise
            record["result"] = _plain(result)
            return result

        return wrapper


class ScriptedLLM(StubLLMProvider):
    """Scripted provider responses; records every request."""

    name = "scripted-llm"

    def __init__(self, *responses) -> None:
        super().__init__()
        self.responses = list(responses)
        self.requests = []

    async def complete(self, request):
        self.requests.append(request)
        return self.responses.pop(0)


def _registry(llm=None, stt=None, tts=None):
    from src.providers.registry import ProviderRegistry

    registry = ProviderRegistry(environ={})
    for kind, provider in (("llm", llm), ("stt", stt), ("tts", tts)):
        if provider is not None:
            registry.bind(kind, provider)
    return registry


HISTORY = [
    {"direction": "inbound", "body": "jam buka?", "provider_message_id": "wamid.OLD", "status": "received"},
    {"direction": "outbound", "body": "Kami buka 10-22.", "status": "delivered"},
    {"direction": "outbound", "body": "gagal terkirim", "status": "failed"},
    {"direction": "inbound", "body": "", "provider_message_id": "wamid.VOICE", "status": "received"},
    {"direction": "inbound", "body": "ada menu vegan?", "provider_message_id": "wamid.IN", "status": "received"},
]

HANDOFF_FLOW = {
    "version": 1,
    "template": "blank",
    "needs": [
        {
            "id": "n_1",
            "lib": "",
            "on": True,
            "name": "Minta staf",
            "when": ["staf", "orang"],
            "fields": [],
            "action": "handoff",
            "link": "",
            "automation": "",
        }
    ],
    "rules": {"afterHours": "capture", "silence": True, "spam": True, "faq": True, "unsure": "escalate"},
}


def _profile(config=None, *, vertical="restaurant"):
    from src.orchestrator import whatsapp as orch

    return orch.TenantProfile(
        tenant_id=TENANT, name="Warung Senja", vertical=vertical,
        agent_config=config or {}, voice_id="v-1",
    )


def _run_turn(orch, event, *, registry, llm=None, config=None, rows=(), generation=3, tool_result=None):
    recorder = _Recorder(orch)
    recorder.install()
    try:
        tool_calls = []

        async def executor(name, args):
            tool_calls.append({"name": name, "args": _plain(args)})
            return tool_result if tool_result is not None else {"ok": True, "results": []}

        async def fetch(tenant_id, media):
            from src.providers.base import AudioClip

            return AudioClip(data=b"OggS-voice", mime="audio/ogg; codecs=opus")

        def booking(tenant_id, conversation, event_obj):
            return None

        result = asyncio.run(
            orch.reply(
                TENANT,
                event,
                registry=registry,
                profile_loader=lambda tenant: _profile(config),
                history_reader=lambda tenant, conversation: (list(rows), generation),
                media_fetcher=fetch,
                tool_executor=executor,
                booking=booking,
            )
        )
    finally:
        recorder.uninstall()
    return {
        "event": _event_payload(event),
        "stage_order": [call["stage"] for call in recorder.calls],
        "stages": recorder.calls,
        "executor_calls": tool_calls,
        "llm_requests": [_llm_request(request) for request in (llm.requests if llm else [])],
        "reply": _plain(result),
    }


def collect() -> dict:
    from src.orchestrator import whatsapp as orch
    from src.providers.llm import LLMResponse, LLMToolCall
    from src.providers.stub import StubSTTProvider, StubTTSProvider

    # 1. Inbound text with history and a read tool call.
    text_llm = ScriptedLLM(
        LLMResponse(
            text="",
            tool_calls=[LLMToolCall(id="c0", name="search_business_info",
                                    arguments={"query": "menu vegan"})],
            finish_reason="tool_calls",
        ),
        LLMResponse(text="Ada, kami punya tempe bakar."),
    )
    text_registry = _registry(llm=text_llm)
    text_turn = _run_turn(
        orch, _event("ada menu vegan?"), registry=text_registry, llm=text_llm, rows=HISTORY,
        tool_result={"ok": True, "results": [{"title": "Menu vegan", "score": 0.91}]},
    )

    # 2. Inbound voice note: STT -> answer -> TTS.
    voice_llm = ScriptedLLM(LLMResponse(text="Kami buka sampai jam 10 malam."))
    voice_registry = _registry(
        llm=voice_llm,
        stt=StubSTTProvider("buka sampai jam berapa?"),
        tts=StubTTSProvider(),
    )
    from src.contracts.d24 import MediaRef

    voice_turn = _run_turn(
        orch,
        _event(None, media=(MediaRef(kind="audio", mime_type="audio/ogg; codecs=opus",
                                     provider_id="media-1"),)),
        registry=voice_registry,
        llm=voice_llm,
    )

    # 3. Published-Flow handoff: deterministic, no LLM configured.
    handoff_registry = _registry()
    handoff_turn = _run_turn(
        orch,
        _event("saya minta bicara dengan staf"),
        registry=handoff_registry,
        config={"language": "en", "flow": HANDOFF_FLOW},
    )

    return {
        "constants": {
            "MAX_TOOL_ROUNDS": orch.MAX_TOOL_ROUNDS,
            "TEXT_BUDGET_S": orch.TEXT_BUDGET_S,
            "VOICE_BUDGET_S": orch.VOICE_BUDGET_S,
            "TOOL_NAMES": _plain(orch.TOOL_NAMES),
            "CHAT_RULES": orch.CHAT_RULES,
            "CHAT_RULES_ID": orch.CHAT_RULES_ID,
        },
        "tool_specs": _plain(orch.tool_specs()),
        "chat_call_id": orch.chat_call_id(TENANT, PEER, 3),
        "history_turns": _plain(
            orch.history_turns(HISTORY, "ada menu vegan?", exclude_event_id="wamid.IN")
        ),
        "turns": {
            "text": text_turn,
            "voice": voice_turn,
            "handoff": handoff_turn,
        },
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {Path(__file__).name} <output.json>", file=sys.stderr)
        return 2
    payload = collect()
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    Path(argv[1]).write_text(text + "\n", encoding="utf-8")
    print(f"wrote {argv[1]} ({len(text)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

"""Calling events: the missed-call ticket and the usage lease check.

Imported by ``src.meta_runtime``; see the package docstring of
``src.meta_runtime_parts``.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re

import src.meta_runtime as _facade  # late-bound patch seam
from src.channels import gate
from src.contracts.d24 import ChannelInboundEvent

from src.meta_runtime_parts.contracts import EventOutcome, log

def _handoff_call(tenant_id: str, event: ChannelInboundEvent, call_id: str, reason: str) -> bool:
    """Catat panggilan terlewat tanpa membuat pesan atau membuka jendela kirim WA."""
    from src import storage

    slots = {"kebutuhan": "Panggilan WhatsApp terlewat"}
    if re.fullmatch(r"\+?[0-9]{8,15}", event.sender):
        slots["telepon"] = event.sender
    source = "meta-call:" + hashlib.sha256(call_id.encode()).hexdigest()
    try:
        storage.init_db()
        storage.insert_call_ticket_if_absent(
            tenant_id, source, "general", json.dumps(slots), escalation_reason=reason
        )
    except Exception as exc:
        log.warning("missed call ticket unavailable (%s)", type(exc).__name__)
        return False
    return True


async def _process_call(tenant_id: str, event: ChannelInboundEvent) -> EventOutcome:
    """Verifikasi nomor dan gate usage untuk event Calling yang belum punya media."""
    call_id = event.raw.get("call_id")
    if not isinstance(call_id, str) or not call_id:
        return EventOutcome(event.event_id, event.kind, "denied", "invalid_call")
    if event.kind == "call_ended":
        await asyncio.to_thread(gate.release_call, tenant_id, call_id)
        return EventOutcome(event.event_id, event.kind, "call_ended", "release_requested")

    binding = await asyncio.to_thread(_facade._binding, tenant_id, event.channel)
    binding_issue = _facade._binding_issue(binding, event.recipient)
    if binding_issue:
        return EventOutcome(event.event_id, event.kind, "denied", binding_issue)
    if binding.get("mode") != "standard":
        return EventOutcome(event.event_id, event.kind, "denied", "calling_requires_standard")

    # A session ID is insufficient to answer a call. Without media, take no voice lease.
    decision = await asyncio.to_thread(
        gate.preflight, tenant_id, call_id, channel=event.channel, reserve_call=False
    )
    reason = "calling_unproven" if decision.allow else decision.reason
    if not decision.allow and not decision.human_inbox_fallback:
        return EventOutcome(event.event_id, event.kind, "denied", reason, detail=decision.detail)
    if decision.allow:
        from src import meta_voice

        local = meta_voice.local_call_status()
        if local.get("registered"):
            if local.get("ready"):
                result = await meta_voice.run_local_call(tenant_id, event)
                if result.ok:
                    return EventOutcome(
                        event.event_id,
                        event.kind,
                        "local_call",
                        "completed",
                        detail=result.mode,
                    )
                reason = result.reason or "local_loopback_failed"
            else:
                reason = "local_loopback_unavailable"
    if not await asyncio.to_thread(_facade._handoff_call, tenant_id, event, call_id, reason):
        return EventOutcome(event.event_id, event.kind, "failed", "staff_ticket_unavailable")
    return EventOutcome(event.event_id, event.kind, "staff_ticket", reason, detail=decision.detail)

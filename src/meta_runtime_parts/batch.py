"""The batch entry point and the idle boot task.

Part of ``src/meta_runtime``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

from src.contracts.d24 import ChannelInboundEvent

from src.meta_runtime import (
    LEDGER_HANDOFF,
    USAGE_HANDOFF,
    EventOutcome,
    calling_unproven,
    conversation_for,
    log,
    managed,
    process_event,
    writer,
)

async def process_events(
    tenant_id: str, events: list[ChannelInboundEvent] | tuple[ChannelInboundEvent, ...]
) -> list[EventOutcome]:
    """Proses satu batch event untuk satu tenant, urut panggilan dulu lalu pesan."""
    ordered = sorted(events, key=lambda e: (0 if e.kind in ("call_started", "call_ended") else 1, e.occurred_at))
    outcomes: list[EventOutcome] = []
    for event in ordered:
        try:
            outcomes.append(await process_event(tenant_id, event))
        except Exception as exc:  # noqa: BLE001 — satu event gagal tidak memutus batch
            log.exception("channel event could not be processed")
            outcomes.append(
                EventOutcome(event.event_id, event.kind, "failed", "internal_error", detail=type(exc).__name__)
            )
    return outcomes


async def run() -> None:
    """Kompatibilitas boot: D-24 stateless tidak punya poller container.

    Webhook memproses event secara sinkron, jadi task ini sengaja menganggur.
    Coordinator boleh menghapus pemanggilannya dari lifespan.
    """
    import asyncio

    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:  # pragma: no cover - jalur shutdown
        raise


__all__ = [
    "EventOutcome",
    "LEDGER_HANDOFF",
    "USAGE_HANDOFF",
    "calling_unproven",
    "conversation_for",
    "managed",
    "process_event",
    "process_events",
    "run",
    "writer",
]

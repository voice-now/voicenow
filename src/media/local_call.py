"""Small shared types and explicit registry for a private local/loopback call transport.

These types do not open sockets, register an HTTP route or claim live Meta
readiness. The call-event seam must explicitly register a transport before it
can run one. There is no environment auto-discovery and no cross-mode fallback.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from src.contracts.d24 import ChannelInboundEvent
from src.providers.base import AudioClip

_local_call_transport: "LocalCallTransport | None" = None


@dataclass(frozen=True, slots=True)
class LocalCallResult:
    """One bounded local session result. Audio stays in memory only."""

    ok: bool
    mode: str
    reason: str = ""
    detail: str = ""
    audio: AudioClip | None = None
    text: str = ""
    transcript: str | None = None


@runtime_checkable
class LocalCallTransport(Protocol):
    """A private, explicitly registered local/loopback call transport."""

    mode: str
    ready: bool

    async def run(self, tenant_id: str, event: ChannelInboundEvent) -> LocalCallResult: ...


def register_local_call_transport(transport: LocalCallTransport | None) -> None:
    """Register a private loopback transport; never called from an HTTP route."""
    global _local_call_transport
    _local_call_transport = transport


def reset_local_call_transport() -> None:
    """Forget the private loopback transport (tests and explicit operator reset)."""
    global _local_call_transport
    _local_call_transport = None


def local_call_status() -> dict[str, object]:
    """Describe local loopback separately from live Meta readiness."""
    transport = _local_call_transport
    try:
        ready = bool(getattr(transport, "ready", False))
        mode = getattr(transport, "mode", None) if transport is not None else None
    except Exception:  # noqa: BLE001 — a broken private seam must not break status
        ready = False
        mode = None
    return {
        "registered": transport is not None,
        "ready": ready,
        "mode": mode,
    }


async def run_local_call(
    tenant_id: str, event: ChannelInboundEvent
) -> LocalCallResult:
    """Run the explicitly registered loopback transport once; no mode fallback."""
    transport = _local_call_transport
    try:
        mode = str(getattr(transport, "mode", "") or "") if transport is not None else ""
        ready = bool(getattr(transport, "ready", False))
    except Exception:  # noqa: BLE001 — broken private seam is a typed failure
        return LocalCallResult(False, "", "local_loopback_invalid")
    if transport is None or not ready:
        return LocalCallResult(False, str(mode or ""), "local_loopback_unavailable")
    try:
        result = await transport.run(tenant_id, event)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 — seam pihak ketiga tidak boleh memutus webhook
        return LocalCallResult(False, str(mode or ""), "local_loopback_failed")
    if not isinstance(result, LocalCallResult):
        return LocalCallResult(False, str(mode or ""), "local_loopback_invalid")
    if result.mode != mode:
        return LocalCallResult(False, str(mode or ""), "local_mode_mismatch")
    if result.ok and (result.audio is None or not result.audio.data):
        return LocalCallResult(False, str(mode or ""), "local_no_audio")
    return result


__all__ = [
    "LocalCallResult",
    "LocalCallTransport",
    "local_call_status",
    "register_local_call_transport",
    "reset_local_call_transport",
    "run_local_call",
]

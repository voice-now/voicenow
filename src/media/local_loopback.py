"""Private in-process loopback call transport.

Callers explicitly register one instance through ``src.meta_voice``. It is not
wired to HTTP, environment auto-discovery, Meta, SDP/WebRTC or a live provider.
The synthetic input is supplied by the fixture/operator; output audio is
returned in memory by the existing offline media harness.
"""

from __future__ import annotations

import asyncio

from src.contracts.d24 import ChannelInboundEvent
from src.media.local_call import LocalCallResult
from src.media.offline_session import (
    MODES,
    OfflineMediaError,
    OfflineMediaRequest,
    run_offline_media_session,
)
from src.providers.base import AudioClip
from src.providers.realtime import RealtimeVoiceProvider
from src.providers.registry import ProviderRegistry


class LoopbackCallTransport:
    """One explicit mode, one synthetic input, one in-memory result."""

    def __init__(
        self,
        *,
        mode: str,
        input_audio: AudioClip,
        registry: ProviderRegistry | None = None,
        realtime_provider: RealtimeVoiceProvider | None = None,
        timeout_s: float = 5.0,
        max_frame_bytes: int = 4_096,
        max_buffer_bytes: int = 1_000_000,
    ) -> None:
        self.mode = mode
        self.input_audio = input_audio
        self.registry = registry
        self.realtime_provider = realtime_provider
        self.timeout_s = timeout_s
        self.max_frame_bytes = max_frame_bytes
        self.max_buffer_bytes = max_buffer_bytes

    @property
    def ready(self) -> bool:
        if self.mode == "realtime":
            return self.realtime_provider is not None
        if self.mode == "cascade":
            return self.registry is not None
        return False

    async def run(
        self, tenant_id: str, event: ChannelInboundEvent
    ) -> LocalCallResult:
        if tenant_id != event.tenant_id:
            return LocalCallResult(False, self.mode, "tenant_mismatch")
        if self.mode not in MODES:
            return LocalCallResult(False, self.mode, "mode_unknown")
        if not self.ready:
            return LocalCallResult(False, self.mode, "local_loopback_unavailable")
        request = OfflineMediaRequest(
            mode=self.mode,
            tenant_id=tenant_id,
            session_id=f"{event.channel}:{event.event_id}",
            input_audio=self.input_audio,
            timeout_s=self.timeout_s,
            max_frame_bytes=self.max_frame_bytes,
            max_buffer_bytes=self.max_buffer_bytes,
        )
        try:
            result = await run_offline_media_session(
                request,
                registry=self.registry,
                realtime_provider=self.realtime_provider,
            )
        except asyncio.CancelledError:
            raise
        except OfflineMediaError as exc:
            return LocalCallResult(False, self.mode, exc.code, exc.detail)
        except Exception:
            return LocalCallResult(False, self.mode, "local_loopback_failed")
        return LocalCallResult(
            True,
            result.mode,
            "ok",
            audio=result.audio,
            text=result.text,
            transcript=result.transcript,
        )


__all__ = ["LoopbackCallTransport"]

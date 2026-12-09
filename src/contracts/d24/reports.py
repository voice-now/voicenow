"""Post-call report shape normalized from the voice provider webhook."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping

from .channel import ChannelKind

# ---------------------------------------------------------------------------
# Laporan pasca-panggilan (webhook ElevenLabs → usage_events)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PostCallReport:
    """Ringkasan pasca-panggilan dari ElevenLabs (tanpa audio/transkrip)."""

    tenant_id: str
    conversation_id: str
    duration_seconds: int
    answered: bool = True
    channel: ChannelKind = "whatsapp"
    data_collection: Mapping[str, Any] = field(
        default_factory=lambda: MappingProxyType({})
    )

    def usage_units(self) -> int:
        """Usage units to record: ``ceil(seconds / 3)`` with a floor of one."""
        if not self.answered:
            return 0
        seconds = max(0, int(self.duration_seconds))
        return max(1, math.ceil(seconds / 3)) if seconds else 0

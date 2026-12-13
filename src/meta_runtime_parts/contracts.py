"""The event outcome contract and the logger.

Imported by ``src.meta_runtime``; see the package docstring of
``src.meta_runtime_parts``.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any


log = logging.getLogger(__name__)

@dataclass(frozen=True, slots=True)
class EventOutcome:
    """Hasil pemrosesan satu event (dikembalikan ke webhook/route, bukan exception)."""

    event_id: str
    kind: str
    action: str
    reason: str = "ok"
    units_charged: int = 0
    provider_message_id: str | None = None
    detail: str = ""
    # True when the same message can simply be sent again (slow/unreachable
    # provider). The web chat route exposes it so the UI can offer a retry
    # instead of a dead conversation.
    retryable: bool = False

    def to_payload(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "kind": self.kind,
            "action": self.action,
            "reason": self.reason,
            "units_charged": self.units_charged,
            "provider_message_id": self.provider_message_id,
            "detail": self.detail,
            "retryable": self.retryable,
        }

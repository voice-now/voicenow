"""Tenant usage snapshot used by the pre-flight gate and the meter UI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .channel import _PAUSED_LIMIT

# ---------------------------------------------------------------------------
# Status usage (dipakai pre-flight gate & UI)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UsageState:
    """Snapshot usage tenant untuk pre-flight gate dan meter UI.

    ``ai_paused`` True ketika sisa pemakaian ``<= 0``: AI berhenti, pesan masuk
    tetap disimpan ke Human Inbox (``human_inbox_fallback``).
    """

    tenant_id: str
    balance: int
    limit_units: int
    used_units: int
    concurrency_active: int = 0
    concurrency_cap: int = 2

    @property
    def ai_paused(self) -> bool:
        return self.balance <= 0

    @property
    def pause_reason(self) -> str | None:
        return _PAUSED_LIMIT if self.ai_paused else None

    @property
    def used_percent(self) -> int:
        if self.limit_units <= 0:
            return 100 if self.balance <= 0 else 0
        pct = round(self.used_units * 100 / self.limit_units)
        return max(0, min(100, int(pct)))

    def alerts_due(self, thresholds: tuple[int, ...] = (80, 100)) -> tuple[int, ...]:
        """Ambang yang sudah terlampaui (dipakai untuk dedup notifikasi owner)."""
        pct = self.used_percent
        return tuple(t for t in thresholds if pct >= t)

    @property
    def concurrency_available(self) -> bool:
        return self.concurrency_active < self.concurrency_cap

    def to_payload(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "balance": self.balance,
            "limit_units": self.limit_units,
            "used_units": self.used_units,
            "used_percent": self.used_percent,
            "ai_paused": self.ai_paused,
            "pause_reason": self.pause_reason,
            "concurrency_active": self.concurrency_active,
            "concurrency_cap": self.concurrency_cap,
            "concurrency_available": self.concurrency_available,
        }

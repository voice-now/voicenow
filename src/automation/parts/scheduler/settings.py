"""Scheduler state, clock, trigger payload, idempotency and the operator switch.

Imported by ``src.automation.scheduler``; see the package docstring of
``src.automation.parts.scheduler``.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from src.automation import guards


ReportFn = Callable[[dict[str, Any]], dict[str, Any] | None]

_SEEN: dict[str, float] = {}
_SEEN_MAX = 2048


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _default_report() -> ReportFn:
    """D-24: bridge container dihapus — laporan efek dicatat sebagai log host."""

    def report(payload: dict[str, Any]) -> dict[str, Any] | None:
        print(f"[automation] report {str(payload.get('key') or '')}", file=__import__("sys").stderr)
        return None

    return report


@dataclass
class TriggerInput:
    """Data kejadian yang memicu otomasi (variabel template + identitas)."""

    trigger_type: str
    tenant_id: str
    trigger_ref: str = ""
    variables: dict[str, Any] = field(default_factory=dict)
    request_id: str = ""
    recipient: str = ""
    recipient_verified: bool = True
    need_id: str = ""
    automation_id: str = ""
    outcome: str = ""
    request_when: datetime | None = None
    hours_open: bool | None = None


def _due_of(resume: dict[str, Any] | None) -> str:
    """Kapan eksekusi harus dilanjutkan. `wait` memakai due_at, `defer` memakai at."""
    if not isinstance(resume, dict):
        return ""
    return str(resume.get("due_at") or resume.get("at") or "")


def _seen_key(item_id: str, trigger_ref: str) -> str:
    return f"{item_id}:{trigger_ref}"


def _already_ran(key: str) -> bool:
    if key in _SEEN:
        return True
    if len(_SEEN) >= _SEEN_MAX:
        for old in list(_SEEN)[: _SEEN_MAX // 4]:
            _SEEN.pop(old, None)
    return False


def _mark_ran(key: str) -> None:
    _SEEN[key] = _now().timestamp()


def reset_seen() -> None:
    _SEEN.clear()



def enabled() -> bool:
    """Saklar operator: otomasi hanya berjalan bila tidak dimatikan lewat env."""
    return guards.global_enabled() and os.environ.get("AUTOMATION_SCHEDULER", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )

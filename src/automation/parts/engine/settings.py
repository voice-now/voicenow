"""Engine limits and the ask timeout policy.

Part of ``src/automation/engine.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any


MAX_RUN_DEPTH = 3
DEFAULT_ASK_TIMEOUT = timedelta(hours=6)


def _ask_timeout(step: dict[str, Any]) -> timedelta:
    try:
        amount = float(step.get("timeout") or 0)
    except (TypeError, ValueError):
        return DEFAULT_ASK_TIMEOUT
    unit = str(step.get("timeoutUnit") or "jam")
    delta = {"menit": timedelta(minutes=amount), "jam": timedelta(hours=amount),
             "hari": timedelta(days=amount)}.get(unit)
    return delta if delta is not None and delta > timedelta(0) else DEFAULT_ASK_TIMEOUT

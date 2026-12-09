"""Module entry points: the interactive dry run and ``__all__``.

Part of ``src/automation/engine.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from src.automation.version import walk

from src.automation.engine import (
    MAX_RUN_DEPTH,
    AutomationEngine,
    Context,
    DryRunTransport,
    RunResult,
    StepResult,
    Transport,
)


def dry_run(
    version: dict[str, Any],
    *,
    now: datetime,
    context: Context | None = None,
    answers: dict[str, str] | None = None,
    automations: list[dict[str, Any]] | None = None,
) -> tuple[RunResult, DryRunTransport]:
    """Uji interaktif: tidak pernah mengirim apa pun."""
    transport = DryRunTransport()
    engine = AutomationEngine(
        transport, now=now, dry_run=True, answers=answers, automations=automations
    )
    return engine.run(version, context), transport


__all__ = [
    "AutomationEngine", "Context", "DryRunTransport", "MAX_RUN_DEPTH",
    "RunResult", "StepResult", "Transport", "dry_run", "walk",
]
_ = Callable  # dipertahankan agar tipe Transport mudah diganti di test

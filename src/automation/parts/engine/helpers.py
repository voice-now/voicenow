"""Module entry points: the interactive dry run.

Imported by ``src.automation.engine``; see the package docstring of
``src.automation.parts.engine``.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from src.automation.parts.engine.core import AutomationEngine
from src.automation.parts.engine.models import Context, DryRunTransport, RunResult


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


_ = Callable  # dipertahankan agar tipe Transport mudah diganti di test

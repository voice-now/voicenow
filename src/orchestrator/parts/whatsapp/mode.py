"""Orchestrator mode: which deployment seam handles chat and voice notes.

Part of ``src/orchestrator/whatsapp.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

import os

from src.providers.registry import ProviderRegistry, get_registry

from src.orchestrator.whatsapp import OrchestratorMode, _MODE_ALIASES

# ---------------------------------------------------------------------------
# Mode
# ---------------------------------------------------------------------------


def orchestrator_mode() -> OrchestratorMode:
    value = os.environ.get("AGENT_ORCHESTRATOR", "pipeline").strip().lower()
    value = _MODE_ALIASES.get(value, value)
    return value if value in ("standalone", "auto") else "pipeline"  # type: ignore[return-value]


def standalone_active(registry: ProviderRegistry | None = None) -> bool:
    """True when chat replies use this orchestrator (see the module docstring)."""
    mode = orchestrator_mode()
    if mode == "auto":
        return (registry or get_registry()).available("llm")
    return mode == "standalone"


def orchestrator_handles_audio(registry: ProviderRegistry | None = None) -> bool:
    """Inbound voice notes may be processed by AI: standalone mode is active and STT is available."""
    reg = registry or get_registry()
    return standalone_active(reg) and reg.available("stt")

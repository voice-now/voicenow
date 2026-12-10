"""The ``FLOW_ENGINE`` feature flag (run 1).

``legacy`` stays the default so nothing changes for existing deployments; the
LangGraph adapter is opt-in. Only run-1 entry points (the graph package and the
resume proof) read this flag - no route, runtime module, or channel adapter
does, and none may switch on it in run 1.
"""
from __future__ import annotations

import os
from typing import Mapping

ENV_VAR = "FLOW_ENGINE"
LEGACY = "legacy"
LANGGRAPH = "langgraph"
ENGINES: tuple[str, ...] = (LEGACY, LANGGRAPH)


def flow_engine(env: Mapping[str, str] | None = None) -> str:
    """Return the selected engine, ``legacy`` when unset or empty.

    Raises :class:`ValueError` for an unknown value instead of guessing: a
    typo must not silently keep the old engine while an operator expects the
    new one.
    """
    source = os.environ if env is None else env
    raw = source.get(ENV_VAR, "")
    value = raw.strip().lower() if isinstance(raw, str) else ""
    if not value:
        return LEGACY
    if value not in ENGINES:
        raise ValueError(
            f"{ENV_VAR} must be one of {', '.join(ENGINES)}; got {raw!r}"
        )
    return value


def langgraph_enabled(env: Mapping[str, str] | None = None) -> bool:
    """True only when ``FLOW_ENGINE=langgraph`` is selected."""
    return flow_engine(env) == LANGGRAPH

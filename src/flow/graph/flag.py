"""The one ``FLOW_ENGINE`` selector (run 2b).

``langgraph`` is the default. ``legacy`` stays accepted and keeps the step-list
runtime in place; the legacy code and its tests are not removed in this run.
This module is the only place in ``src`` that reads the environment variable -
entry points call :func:`flow_engine` instead of reading ``os.environ``.
"""
from __future__ import annotations

import os
from typing import Mapping

ENV_VAR = "FLOW_ENGINE"
LEGACY = "legacy"
LANGGRAPH = "langgraph"
ENGINES: tuple[str, ...] = (LEGACY, LANGGRAPH)


def flow_engine(env: Mapping[str, str] | None = None) -> str:
    """Return the selected engine, ``langgraph`` when unset or empty.

    Raises :class:`ValueError` for an unknown value instead of guessing: a
    typo must not silently keep the old engine while an operator expects the
    new one.
    """
    source = os.environ if env is None else env
    raw = source.get(ENV_VAR, "")
    value = raw.strip().lower() if isinstance(raw, str) else ""
    if not value:
        return LANGGRAPH
    if value not in ENGINES:
        raise ValueError(
            f"{ENV_VAR} must be one of {', '.join(ENGINES)}; got {raw!r}"
        )
    return value


def langgraph_enabled(env: Mapping[str, str] | None = None) -> bool:
    """True unless ``FLOW_ENGINE=legacy`` is selected."""
    return flow_engine(env) == LANGGRAPH

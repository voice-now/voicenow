"""The one ``FLOW_ENGINE`` selector.

``legacy`` is the default until the graph engine closes the remaining parity
gaps recorded on item 40. Run 2c1 closed answer capture and team notify; ask
timeouts and wait scheduling still need a timer. The graph engine is complete
enough to select explicitly with ``FLOW_ENGINE=langgraph``; it is not the
default yet because switching the default while those behaviours differ would
change what customers see.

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
    """True only when ``FLOW_ENGINE=langgraph`` is selected explicitly."""
    return flow_engine(env) == LANGGRAPH

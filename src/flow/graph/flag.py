"""The one ``FLOW_ENGINE`` selector.

``langgraph`` is the default. The graph engine covers the seven node types, the
migration of stored flows, durable timers, handoff with resume, tenant-scoped
identity and checkpoints, and the cross-process turn guard; its own parity run
against the step-list runtime reports one intentional difference, the
``answer_<node id>`` variable name. ``FLOW_ENGINE=legacy`` keeps the step-list
runtime for a tenant that needs it, and a tenant whose stored flow is still
version 1 has no graph document, so :func:`src.flow.graph.session.engine_for`
leaves that conversation on the legacy runtime until the migration runs.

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

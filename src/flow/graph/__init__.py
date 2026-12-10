"""LangGraph flow adapter (run 1, behind ``FLOW_ENGINE``).

One responsibility per module:

  validate  the semantic validator for the version-2 graph document
  compile   the compiler from that document to a LangGraph ``StateGraph``
  flag      the ``FLOW_ENGINE`` feature flag (``legacy`` is the default)

The legacy runtime in ``src.flow.runtime``/``chat``/``ask_gate``/``render``/
``trace`` is untouched and remains the only engine any existing entry point
uses. The schema lives at ``shared/agent-flow.graph.schema.json``.
"""
from __future__ import annotations

from .compile import BASE_PROMPT, FlowState, LlmCallable, compile_graph
from .flag import ENV_VAR, ENGINES, LANGGRAPH, LEGACY, flow_engine, langgraph_enabled
from .validate import (
    DEFERRED_CONDITIONS,
    NODE_TYPES,
    RUN1_CONDITIONS,
    START_NODE_ID,
    GraphError,
    validate_graph,
)

__all__ = [
    "BASE_PROMPT",
    "DEFERRED_CONDITIONS",
    "ENGINES",
    "ENV_VAR",
    "FlowState",
    "GraphError",
    "LANGGRAPH",
    "LEGACY",
    "LlmCallable",
    "NODE_TYPES",
    "RUN1_CONDITIONS",
    "START_NODE_ID",
    "compile_graph",
    "flow_engine",
    "langgraph_enabled",
    "validate_graph",
]

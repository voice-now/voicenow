"""LangGraph flow adapter (run 2a, behind ``FLOW_ENGINE``).

One responsibility per module:

  validate  the semantic validator for the version-2 graph document
  compile   the compiler from that document to a LangGraph ``StateGraph``
  flag      the ``FLOW_ENGINE`` feature flag (``legacy`` is the default)
  expr      the closed, deterministic expression evaluator
  tools     the injected tool registry and its timeout wrapper

The legacy runtime in ``src.flow.runtime``/``chat``/``ask_gate``/``render``/
``trace`` is untouched and remains the only engine any existing entry point
uses. The schema lives at ``shared/agent-flow.graph.schema.json``.
"""
from __future__ import annotations

from .compile import BASE_PROMPT, FlowState, LlmCallable, compile_graph
from .expr import ExpressionError, evaluate, validate_expression
from .flag import ENV_VAR, ENGINES, LANGGRAPH, LEGACY, flow_engine, langgraph_enabled
from .tools import ToolRegistryError, ToolSpec
from .validate import (
    CONDITIONS,
    DEFERRED_CONDITIONS,
    MAX_UPDATE_STATE_ASSIGNMENTS,
    NODE_TYPES,
    RUN1_CONDITIONS,
    START_NODE_ID,
    GraphError,
    validate_graph,
)

__all__ = [
    "BASE_PROMPT",
    "CONDITIONS",
    "DEFERRED_CONDITIONS",
    "ENGINES",
    "ENV_VAR",
    "ExpressionError",
    "FlowState",
    "GraphError",
    "LANGGRAPH",
    "LEGACY",
    "LlmCallable",
    "MAX_UPDATE_STATE_ASSIGNMENTS",
    "NODE_TYPES",
    "RUN1_CONDITIONS",
    "START_NODE_ID",
    "ToolRegistryError",
    "ToolSpec",
    "compile_graph",
    "evaluate",
    "flow_engine",
    "langgraph_enabled",
    "validate_graph",
    "validate_expression",
]

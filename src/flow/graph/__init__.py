"""LangGraph flow adapter (run 2b plus 2c1 capture/notify, selected by ``FLOW_ENGINE``).

One responsibility per module:

  validate  the semantic validator for the version-2 graph document
  compile   the compiler from that document to a LangGraph ``StateGraph``,
            including answer capture and the team notify channel
  flag      the ``FLOW_ENGINE`` selector (``langgraph`` is the default)
  handoff   the human handoff resume contract around ``interrupt()``
  expr      the closed, deterministic expression evaluator
  tools     the injected tool registry and its timeout wrapper

The legacy runtime in ``src.flow.runtime``/``chat``/``ask_gate``/``render``/
``trace`` is untouched and remains the only engine any existing entry point
uses. The schema lives at ``shared/agent-flow.graph.schema.json``.
"""
from __future__ import annotations

from .compile import BASE_PROMPT, FlowState, LlmCallable, NotifierCallable, compile_graph
from .expr import ExpressionError, evaluate, validate_expression
from .flag import ENV_VAR, ENGINES, LANGGRAPH, LEGACY, flow_engine, langgraph_enabled
from .handoff import (
    HandoffDecisionError,
    HandoffError,
    normalize_resume,
    pending_handoff,
    resume_handoff,
)
from .tools import ToolRegistryError, ToolSpec
from .validate import (
    CAPTURE_KINDS,
    CAPTURE_NODE_TYPES,
    CONDITIONS,
    DEFERRED_CONDITIONS,
    HANDOFF_DECISIONS,
    MAX_UPDATE_STATE_ASSIGNMENTS,
    NODE_TYPES,
    RUN1_CONDITIONS,
    SAY_CHANNEL_CUSTOMER,
    SAY_CHANNEL_TEAM,
    SAY_CHANNELS,
    START_NODE_ID,
    GraphError,
    validate_graph,
)

__all__ = [
    "BASE_PROMPT",
    "CAPTURE_KINDS",
    "CAPTURE_NODE_TYPES",
    "CONDITIONS",
    "DEFERRED_CONDITIONS",
    "ENGINES",
    "ENV_VAR",
    "ExpressionError",
    "FlowState",
    "GraphError",
    "HANDOFF_DECISIONS",
    "HandoffDecisionError",
    "HandoffError",
    "LANGGRAPH",
    "LEGACY",
    "LlmCallable",
    "MAX_UPDATE_STATE_ASSIGNMENTS",
    "NODE_TYPES",
    "NotifierCallable",
    "RUN1_CONDITIONS",
    "SAY_CHANNELS",
    "SAY_CHANNEL_CUSTOMER",
    "SAY_CHANNEL_TEAM",
    "START_NODE_ID",
    "ToolRegistryError",
    "ToolSpec",
    "compile_graph",
    "evaluate",
    "flow_engine",
    "langgraph_enabled",
    "normalize_resume",
    "pending_handoff",
    "resume_handoff",
    "validate_graph",
    "validate_expression",
]

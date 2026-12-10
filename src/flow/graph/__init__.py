"""LangGraph flow adapter (run 2b, 2c1 capture/notify, 2c2 timers, 2c3 seams).

One responsibility per module:

  validate  the semantic validator for the version-2 graph document
  compile   the compiler from that document to a LangGraph ``StateGraph``,
            including answer capture, the team notify channel, ``wait`` and
            the ``on_timeout`` timer seam
  flag      the ``FLOW_ENGINE`` selector (``langgraph`` is the default)
  handoff   the human handoff resume contract around ``interrupt()``
  timers    the durable timer table, its atomic claim, the resume and one tick
  binding   the conversation -> stored flow document lookup the tick resolves
  identity  the required (tenant, conversation) pair and the one thread_id
  locks     the cross-process turn guard keyed on that thread id (run 2c6)
  checkpoints  the process-wide checkpoint store the entry points share
  close     finalize a paused handoff when the Human Inbox closes a thread
  expr      the closed, deterministic expression evaluator
  tools     the injected tool registry and its timeout wrapper

The legacy runtime in ``src.flow.runtime``/``chat``/``ask_gate``/``render``/
``trace`` is untouched and remains the only engine any existing entry point
uses. The schema lives at ``shared/agent-flow.graph.schema.json``.
"""
from __future__ import annotations

from .compile import (
    BASE_PROMPT,
    FlowState,
    LlmCallable,
    NO_MODEL_REPLY,
    NotifierCallable,
    TURN_PROMPT_VARIABLE,
    TimerCallable,
    compile_graph,
)
from .error_paths import graph_error_paths
from .expr import ExpressionError, evaluate, validate_expression
from .flag import ENV_VAR, ENGINES, LANGGRAPH, LEGACY, flow_engine, langgraph_enabled
from .handoff import (
    HandoffDecisionError,
    HandoffError,
    normalize_resume,
    pending_handoff,
    resume_handoff,
)
from .identity import require_identity, thread_config, thread_id
from .locks import BUSY_MESSAGE, DEFAULT_TTL_SECONDS, DEFAULT_WAIT_SECONDS, TurnBusy
from .timers import (
    MAX_ATTEMPTS,
    STORE_ENV_VAR,
    TIMED_OUT_VARIABLE,
    TIMEOUT_KIND,
    WAIT_KIND,
    TimerError,
    TimerStale,
    answered_timer_ids,
    cancel_ids,
    cancel_conversation,
    fire,
    process_scheduler,
    run_tick,
    scheduler,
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
    TIMEOUT_NODE_TYPES,
    TIMEOUT_UNITS,
    GraphError,
    validate_graph,
)

__all__ = [
    "BASE_PROMPT",
    "BUSY_MESSAGE",
    "CAPTURE_KINDS",
    "CAPTURE_NODE_TYPES",
    "CONDITIONS",
    "DEFAULT_TTL_SECONDS",
    "DEFAULT_WAIT_SECONDS",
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
    "MAX_ATTEMPTS",
    "MAX_UPDATE_STATE_ASSIGNMENTS",
    "NODE_TYPES",
    "NotifierCallable",
    "NO_MODEL_REPLY",
    "RUN1_CONDITIONS",
    "SAY_CHANNELS",
    "SAY_CHANNEL_CUSTOMER",
    "SAY_CHANNEL_TEAM",
    "START_NODE_ID",
    "STORE_ENV_VAR",
    "TIMED_OUT_VARIABLE",
    "TIMEOUT_KIND",
    "TIMEOUT_NODE_TYPES",
    "TIMEOUT_UNITS",
    "TimerCallable",
    "TimerError",
    "TimerStale",
    "TurnBusy",
    "ToolRegistryError",
    "ToolSpec",
    "TURN_PROMPT_VARIABLE",
    "WAIT_KIND",
    "answered_timer_ids",
    "cancel_ids",
    "cancel_conversation",
    "compile_graph",
    "evaluate",
    "fire",
    "flow_engine",
    "graph_error_paths",
    "langgraph_enabled",
    "normalize_resume",
    "pending_handoff",
    "process_scheduler",
    "require_identity",
    "resume_handoff",
    "run_tick",
    "scheduler",
    "thread_config",
    "thread_id",
    "validate_graph",
    "validate_expression",
]

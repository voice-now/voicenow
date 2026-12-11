"""Tool schema (OpenAI-compatible) + dispatch dict. Single source of truth.

The former ``src/tools.py`` module is split by responsibility; this package
keeps its surface stable:

* :mod:`src.tools.base` — effect classes, timeouts, known names, ``ToolError``.
* :mod:`src.tools.schema` — tool definitions and per-vertical/tenant filters.
* :mod:`src.tools.validation` — ``validate_tool_call`` + required slots.
* :mod:`src.tools.knowledge` — ``search_business_info`` KB retrieval.
* :mod:`src.tools.browser` — caller-screen tools (navigate/fill/preview).
* :mod:`src.tools.automation` — the post-ticket automation trigger.
* :mod:`src.tools.execution` — the timeout envelope + the dispatch table.

``from src.tools import X`` keeps working for every name the module exposed.
"""
from __future__ import annotations

from src.tools.base import (
    EXTERNAL_TOOLS,
    MUTATING_TOOLS,
    READ_ONLY_TOOLS,
    TENANT_TOOL_NAMES,
    TOOL_TIMEOUT_DEFAULT_S,
    TOOL_TIMEOUTS,
    WRITE_TOOLS,
    ToolError,
    ToolFn,
)
from src.tools.browser import (
    CALC_ORDERS_RANGE,
    CALC_VALUE_RANGE,
    CALC_VALUE_STEP,
    NAVIGATE_TARGETS,
    VALID_USE_CASE_SLUGS,
    fill_calculator,
    navigate_browser,
    preview_ticket,
)
from src.tools.execution import (
    TOOL_DISPATCH,
    run_with_timeout,
)
from src.tools.knowledge import warm_kb_lookup_cache
from src.tools.schema import (
    TOOL_DESC_EN,
    TOOL_PARAM_DESC_EN,
    TOOLS_SCHEMA,
    TOOLS_SCHEMA_EN,
    WORKFLOW_TOOL_MAP,
    localize_tools_schema,
    tools_for_workflow,
    tools_schema_for_names,
    tools_schema_for_tenant,
    tools_schema_for_vertical,
)
from src.tools.validation import required_for_tool, validate_tool_call

# Private helpers and tables that used to live at module level. They are
# re-exported so the old surface (`from src.tools import _fast_path`, the
# `_KB_LOOKUP_CACHE` reset in tests/conftest.py, ...) keeps working unchanged;
# the explicit aliases mark them as re-exports rather than dead imports.
from src.tools.automation import (
    _automation_variables as _automation_variables,
    _fire_automation as _fire_automation,
)
from src.tools.base import (
    _KNOWN_TOOLS as _KNOWN_TOOLS,
    _VALID_VERTICALS as _VALID_VERTICALS,
)
from src.tools.browser import (
    _NAVIGATE_BLOCK as _NAVIGATE_BLOCK,
    _NAVIGATE_FRAG_ALLOW as _NAVIGATE_FRAG_ALLOW,
    _NAVIGATE_PATH_ALLOW as _NAVIGATE_PATH_ALLOW,
    _PREVIEW_TEXT_FIELDS as _PREVIEW_TEXT_FIELDS,
    _USE_CASE_SLUG_SYNONYMS as _USE_CASE_SLUG_SYNONYMS,
    _canonical_use_case_slug as _canonical_use_case_slug,
    _normalize_navigate_url as _normalize_navigate_url,
)
from src.tools.execution import (
    _TIMEOUT_PAYLOAD as _TIMEOUT_PAYLOAD,
    _TOOL_POOL as _TOOL_POOL,
    _check_availability as _check_availability,
    _create_ticket as _create_ticket,
    _escalate as _escalate,
    _find_tickets as _find_tickets,
    _profile as _profile,
    _update_ticket as _update_ticket,
    _wrap_with_timeout as _wrap_with_timeout,
)
from src.tools.knowledge import (
    _KB_LOOKUP_CACHE as _KB_LOOKUP_CACHE,
    _KB_LOOKUP_TTL_S as _KB_LOOKUP_TTL_S,
    _apply_budget as _apply_budget,
    _count_tokens as _count_tokens,
    _fast_path as _fast_path,
    _hybrid_search as _hybrid_search,
    _kb_lookup_cached as _kb_lookup_cached,
    _search_business_info as _search_business_info,
    _search_business_info_kb as _search_business_info_kb,
)
from src.tools.schema import (
    _PARAM_DESC_EN as _PARAM_DESC_EN,
    _SLOT_ARGS as _SLOT_ARGS,
    _SLOT_ARGS_EN as _SLOT_ARGS_EN,
    _VERTICAL_ARG as _VERTICAL_ARG,
    _VERTICAL_ARG_EN as _VERTICAL_ARG_EN,
    _base_tools_schema as _base_tools_schema,
    _schema as _schema,
)
from src.tools.validation import (
    _SLOT_TOOL_REQUIRED_UNIVERSAL as _SLOT_TOOL_REQUIRED_UNIVERSAL,
    _TOOL_REQUIRED as _TOOL_REQUIRED,
)

__all__ = [
    "CALC_ORDERS_RANGE",
    "CALC_VALUE_RANGE",
    "CALC_VALUE_STEP",
    "EXTERNAL_TOOLS",
    "MUTATING_TOOLS",
    "NAVIGATE_TARGETS",
    "READ_ONLY_TOOLS",
    "TENANT_TOOL_NAMES",
    "TOOL_DESC_EN",
    "TOOL_DISPATCH",
    "TOOL_PARAM_DESC_EN",
    "TOOL_TIMEOUTS",
    "TOOL_TIMEOUT_DEFAULT_S",
    "TOOLS_SCHEMA",
    "TOOLS_SCHEMA_EN",
    "ToolError",
    "ToolFn",
    "VALID_USE_CASE_SLUGS",
    "WORKFLOW_TOOL_MAP",
    "WRITE_TOOLS",
    "fill_calculator",
    "localize_tools_schema",
    "navigate_browser",
    "preview_ticket",
    "required_for_tool",
    "run_with_timeout",
    "tools_for_workflow",
    "tools_schema_for_names",
    "tools_schema_for_tenant",
    "tools_schema_for_vertical",
    "validate_tool_call",
    "warm_kb_lookup_cache",
]

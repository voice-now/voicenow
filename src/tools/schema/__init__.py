"""Tool definitions (OpenAI-compatible) and the per-vertical/tenant filters.

Data-only source of truth: ``TOOLS_SCHEMA`` is the Indonesian schema and the
``*_EN`` mirrors carry the English copy. Every filter returns a NEW list, so the
global schema is never mutated by a per-tenant call.

Split layout (one responsibility per module, all re-exported unchanged below):

  definitions  the slot argument table and the Indonesian ``TOOLS_SCHEMA``
  english      the English description mirrors and ``localize_tools_schema``
  filters      workflow / vertical / tenant filters over those definitions

``src.tools.schema`` is not a monkeypatch seam, so it is a real package rather
than an exec-loaded facade; every name that used to live on the single module
stays importable from this path.
"""
from __future__ import annotations

# Re-exported imports: ``src.tools.schema.X`` was importable before the split.
from src.tools.base import TENANT_TOOL_NAMES, _KNOWN_TOOLS  # noqa: F401
from src.tools.browser import NAVIGATE_TARGETS  # noqa: F401
from src.tools.validation import required_for_tool  # noqa: F401

# One responsibility per module; every name below is re-exported unchanged.
from .definitions import (  # noqa: F401
    TOOLS_SCHEMA,
    _SLOT_ARGS,
    _VERTICAL_ARG,
    _schema,
)
from .english import (  # noqa: F401
    TOOL_DESC_EN,
    TOOL_PARAM_DESC_EN,
    TOOLS_SCHEMA_EN,
    _PARAM_DESC_EN,
    _SLOT_ARGS_EN,
    _VERTICAL_ARG_EN,
    _base_tools_schema,
    localize_tools_schema,
)
from .filters import (  # noqa: F401
    WORKFLOW_TOOL_MAP,
    _CHECK_AVAILABILITY_DESC_HEAD,
    _CHECK_AVAILABILITY_DESC_TAIL,
    _check_availability_entry,
    tools_for_workflow,
    tools_schema_for_names,
    tools_schema_for_tenant,
    tools_schema_for_vertical,
)

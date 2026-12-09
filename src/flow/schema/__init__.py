"""Agent flow (D-19) — validator, normalizer, and legacy-shape migration.

Single source of shape: ``shared/agent-flow.schema.json``. This module reads that
file directly (no build step) with a small validator for the JSON Schema subset
in use. The TypeScript types in ``web/lib/flow/schema.ts`` are kept equal by
``web/tests/flow-schema-parity.test.mjs``.

No network and no I/O beyond reading the schema files; safe to call from the
voice pipeline.

Split layout (one responsibility per module, all re-exported unchanged below):

  catalog    the shared schema documents and the flow catalog constants
  validate   the JSON-Schema-subset validator and its error messages
  normalize  normalisation, need templates, the flow builder and its checks
  migrate    the legacy-shape migration and the published-flow lookup

``src.flow.schema`` is not a monkeypatch seam, so it is a real package rather
than an exec-loaded facade; every name that used to live on the single module
stays importable from this path.
"""
from __future__ import annotations

# Re-exported imports: ``src.flow.schema.X`` was importable before the split.
import json  # noqa: F401
from pathlib import Path  # noqa: F401
from typing import Any  # noqa: F401

# One responsibility per module; every name below is re-exported unchanged.
from .catalog import (  # noqa: F401
    ACTIONS,
    AUTOMATION_SCHEMA,
    CATALOG,
    DEFAULT_RULES,
    FIELD_TYPES,
    FLOW_SCHEMA,
    FLOW_VERSION,
    LOCKED_RULES,
    STEP_TYPES,
    TEMPLATES,
    TRIGGER_TYPES,
    _ROOT,
    _SHARED,
    _load,
)
from .migrate import (  # noqa: F401
    LEGACY_UNMAPPED,
    _INTENT_RESERVATION_LIBS,
    _LEGACY_TEMPLATE,
    _legacy_collect,
    _legacy_unsure,
    default_flow_for_vertical,
    flow_from_tenant,
    legacy_unmapped,
    migrate_legacy,
)
from .normalize import (  # noqa: F401
    _need_id,
    automation_lib,
    build_flow,
    coerce_flow,
    link_automations,
    need_from_library,
    normalize_field,
    normalize_flow,
    normalize_need,
    normalize_rules,
    template_automations,
    template_entry,
    template_libs,
)
from .validate import (  # noqa: F401
    SchemaError,
    _resolve,
    _type_ok,
    _validate,
    validate_automation,
    validate_document,
    validate_flow,
)

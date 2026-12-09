"""Shared schema documents and the flow catalog constants.

Part of :mod:`src.flow.schema`; see its package docstring.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# ``src/flow/schema/catalog.py`` sits one directory deeper than the old
# ``src/flow/schema.py``; the repository root is still three parents up.
_ROOT = Path(__file__).resolve().parents[3]
_SHARED = _ROOT / "shared"


def _load(name: str) -> dict[str, Any]:
    with open(_SHARED / name, encoding="utf-8") as fh:
        return json.load(fh)


FLOW_SCHEMA: dict[str, Any] = _load("agent-flow.schema.json")
AUTOMATION_SCHEMA: dict[str, Any] = _load("automation.schema.json")
CATALOG: dict[str, Any] = _load("flow-catalog.json")

DEFAULT_RULES: dict[str, Any] = dict(CATALOG["defaultRules"])
LOCKED_RULES: tuple[str, ...] = tuple(
    r["id"] for r in CATALOG["rules"] if r["kind"] == "locked"
)
FIELD_TYPES: tuple[str, ...] = tuple(f["id"] for f in CATALOG["fieldTypes"])
ACTIONS: tuple[str, ...] = tuple(a["id"] for a in CATALOG["actions"])
TEMPLATES: tuple[str, ...] = tuple(t["id"] for t in CATALOG["agentTemplates"])
TRIGGER_TYPES: tuple[str, ...] = tuple(CATALOG["triggers"].keys())
STEP_TYPES: tuple[str, ...] = tuple(CATALOG["stepTypes"].keys())
FLOW_VERSION = 1

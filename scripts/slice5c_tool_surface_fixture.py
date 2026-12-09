#!/usr/bin/env python3
"""Tool-surface fixture for slice 5c: MCP registry and ``src/tools/schema``.

Run on two trees and compare byte for byte::

    python scripts/slice5c_tool_surface_fixture.py artifacts/slice5c_tools_base.json
    python scripts/slice5c_tool_surface_fixture.py artifacts/slice5c_tools_after.json
    cmp artifacts/slice5c_tools_base.json artifacts/slice5c_tools_after.json

The same file can be pointed at another checkout with ``SLICE5C_ROOT``::

    SLICE5C_ROOT=/path/to/base PYTHONPATH=/path/to/base \
        python /path/to/worktree/scripts/slice5c_tool_surface_fixture.py \
        artifacts/slice5c_tools_base.json

Covered, all deterministic and offline:

* every tool the MCP server registers: registration order, name, description,
  input/output JSON-Schema and the scope table;
* every definition in ``src/tools/schema``: the Indonesian ``TOOLS_SCHEMA``, the
  English ``TOOLS_SCHEMA_EN``, the description mirrors and the workflow map;
* every filter: explicit names, workflow intents, each vertical profile, the
  pinned/unpinned tenant accessor and both locales.

A changed tool name, description, schema key, default or ordering differs in the
JSON. No network, no database: the MCP tools are only listed, never called.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("SLICE5C_ROOT") or Path(__file__).resolve().parent.parent).resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

# A pinned vertical in the environment would change ``tools_schema_for_tenant``.
for _name in ("TENANT_VERTICAL", "TENANT_ID", "PUBLIC_BASE_URL", "APP_BASE_URL"):
    os.environ.pop(_name, None)


def _dump(value):
    """Stable JSON text: sorted keys, no ASCII lost, tuples as lists."""
    return json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str))


def _mcp_tools() -> list[dict]:
    from src import mcp_tools

    tools = asyncio.run(mcp_tools.mcp.list_tools())
    rows = []
    for tool in tools:
        payload = tool.model_dump() if hasattr(tool, "model_dump") else dict(tool)
        rows.append(
            {
                "name": payload.get("name"),
                "description": payload.get("description"),
                "input_schema": _dump(payload.get("input_schema")),
                "output_schema": _dump(payload.get("output_schema")),
            }
        )
    return rows


def _tools_schema() -> dict:
    from src import tools
    from src.tools import schema as s

    verticals = sorted(tools._VALID_VERTICALS)
    names = ["check_availability", "find_tickets", "create_ticket",
             "update_ticket", "escalate", "search_business_info",
             "navigate_browser", "fill_calculator", "preview_ticket"]
    intents = [
        None,
        {},
        {"intents": {}},
        {"intents": {"faq": False}},
        {"intents": {"reservation": False}},
        {"intents": {"escalation": False}},
        {"intents": {"faq": False, "reservation": False, "escalation": False}},
        {"intents": {"faq": True, "reservation": True, "escalation": True}},
    ]
    pinned = []
    from src.booking import vertical_var

    for locale in ("en", "id"):
        for vertical in ("clinic", "retail"):
            token = vertical_var.set(vertical)
            try:
                pinned.append(
                    {
                        "vertical": vertical,
                        "locale": locale,
                        "schema": _dump(s.tools_schema_for_tenant(locale)),
                    }
                )
            finally:
                vertical_var.reset(token)

    return {
        "definitions": {
            "TOOLS_SCHEMA": _dump(s.TOOLS_SCHEMA),
            "TOOLS_SCHEMA_EN": _dump(s.TOOLS_SCHEMA_EN),
            "TOOL_DESC_EN": _dump(s.TOOL_DESC_EN),
            "TOOL_PARAM_DESC_EN": _dump(s.TOOL_PARAM_DESC_EN),
            "WORKFLOW_TOOL_MAP": _dump(s.WORKFLOW_TOOL_MAP),
            "_SLOT_ARGS": _dump(s._SLOT_ARGS),
            "_SLOT_ARGS_EN": _dump(s._SLOT_ARGS_EN),
            "_VERTICAL_ARG": _dump(s._VERTICAL_ARG),
            "_VERTICAL_ARG_EN": _dump(s._VERTICAL_ARG_EN),
            "_PARAM_DESC_EN": _dump(s._PARAM_DESC_EN),
            "_CHECK_AVAILABILITY_DESC_HEAD": s._CHECK_AVAILABILITY_DESC_HEAD,
            "_CHECK_AVAILABILITY_DESC_TAIL": s._CHECK_AVAILABILITY_DESC_TAIL,
        },
        "by_names": [
            {"names": names_arg, "locale": locale,
             "schema": _dump(s.tools_schema_for_names(names_arg, locale))}
            for names_arg in (None, [], names, ["create_ticket", "unknown"], ["escalate"])
            for locale in ("en", "id")
        ],
        "by_workflow": [
            {"config": config, "locale": locale,
             "schema": _dump(s.tools_for_workflow(config, locale))}
            for config in intents
            for locale in ("en", "id")
        ],
        "by_vertical": [
            {"vertical": vertical, "locale": locale,
             "schema": _dump(s.tools_schema_for_vertical(vertical, locale))}
            for vertical in verticals
            for locale in ("en", "id")
        ],
        "tenant_unpinned": [
            {"locale": locale, "schema": _dump(s.tools_schema_for_tenant(locale))}
            for locale in ("en", "id")
        ],
        "tenant_pinned": pinned,
        "localized": [
            {"locale": locale, "schema": _dump(s.localize_tools_schema(s.TOOLS_SCHEMA, locale))}
            for locale in ("en", "id", "xx")
        ],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {Path(__file__).name} <output.json>", file=sys.stderr)
        return 2
    from src import mcp_tools

    payload = {
        "mcp_tools": _mcp_tools(),
        "mcp_scopes": _dump(mcp_tools.TOOL_SCOPES),
        "tools_schema": _tools_schema(),
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    Path(argv[1]).write_text(text + "\n", encoding="utf-8")
    print(f"wrote {argv[1]} ({len(text)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

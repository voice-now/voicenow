"""Agent tools — the HTTP tools the agent may call during a conversation.

Contract (prefix `/api`, so the same JWT middleware and tenant resolution as
the flow routes apply):

  GET    /api/agents/me/tools              → {"tools": [...]}
  POST   /api/agents/me/tools              → 201 with the created tool
  PATCH  /api/agents/me/tools/{tool_id}    → the updated tool
  DELETE /api/agents/me/tools/{tool_id}    → {"deleted": true, "id": ...}

Storage is ``agent_config.tools`` — a JSON array on the tenant row, so a tool is
live as soon as it is saved and no migration is needed. Every tool is
``{id, name, description, method, url, headers, enabled, created_at,
updated_at}``: the server assigns the uuid and both timestamps, and ``name`` is
a slug that must be unique inside the tenant.

Every refusal names the field that caused it, in the same
``{"field", "message"}`` shape the flow editor maps onto its form, so the page
never has to guess which input to mark.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from src.tenant_scope import TenantResolutionError, resolve_tenant_strict
from src.unified_server_flow_routes import _patch_tenant, _tenant_row

router = APIRouter(prefix="/api", tags=["tools"])

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
_URL_RE = re.compile(r"^https?://[^\s]+$", re.IGNORECASE)
_METHODS = ("GET", "POST")
_DESCRIPTION_MAX = 280
_FIELDS = ("name", "description", "method", "url", "headers", "enabled")


# ------------------------------------------------------------- transport --


def _tid(request: Request) -> str:
    """Tenant for this request, with the same 403/503 split the flow uses."""
    try:
        return resolve_tenant_strict(request)
    except TenantResolutionError as exc:
        if exc.kind == "infra":
            raise HTTPException(status_code=503, detail="tenant store unreachable — reload the page")
        raise HTTPException(status_code=403, detail="no tenant")


def _fail(field: str, message: str) -> None:
    raise HTTPException(status_code=422, detail={"field": field, "message": message})


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# --------------------------------------------------------------- storage --


def _config(row: dict[str, Any]) -> dict[str, Any]:
    value = row.get("agent_config")
    return value if isinstance(value, dict) else {}


def _stored_tools(row: dict[str, Any]) -> list[dict[str, Any]]:
    tools = _config(row).get("tools")
    if not isinstance(tools, list):
        return []
    return [tool for tool in tools if isinstance(tool, dict)]


def _write_tools(tenant_id: str, row: dict[str, Any], tools: list[dict[str, Any]]) -> None:
    if not _patch_tenant(tenant_id, {"agent_config": {**_config(row), "tools": tools}}):
        raise HTTPException(status_code=502, detail="could not save the tools")


# ------------------------------------------------------------- validation --


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str):
        _fail(field, "must be text")
    return value


def _clean_tool(candidate: dict[str, Any]) -> dict[str, Any]:
    """Validate one complete tool payload; return the normalized fields.

    Callers merge a PATCH body into the stored tool first, so both verbs run
    the exact same rules and a partial edit cannot slip past one of them.
    """
    name = _text(candidate.get("name"), "name")
    if not _NAME_RE.match(name):
        _fail("name", "use 2-41 lowercase letters, digits or underscores, starting with a letter")

    description = _text(candidate.get("description"), "description")
    if not description.strip() or len(description) > _DESCRIPTION_MAX:
        _fail("description", "use 1-280 characters")

    method = _text(candidate.get("method"), "method")
    if method not in _METHODS:
        _fail("method", "must be GET or POST")

    url = _text(candidate.get("url"), "url")
    if not _URL_RE.match(url):
        _fail("url", "must start with http:// or https://")

    headers = candidate.get("headers")
    if headers is None:
        headers = {}
    if not isinstance(headers, dict):
        _fail("headers", "must be an object of header names and text values")
    clean_headers: dict[str, str] = {}
    for key, value in headers.items():
        if not isinstance(key, str) or not key.strip() or not isinstance(value, str):
            _fail("headers", "must be an object of header names and text values")
        clean_headers[key] = value

    enabled = candidate.get("enabled")
    if enabled is None:
        enabled = True
    if not isinstance(enabled, bool):
        _fail("enabled", "must be true or false")

    return {
        "name": name,
        "description": description,
        "method": method,
        "url": url,
        "headers": clean_headers,
        "enabled": enabled,
    }


def _public(tool: dict[str, Any]) -> dict[str, Any]:
    """The stored tool in contract order; unknown keys never leave the server."""
    return {
        "id": tool["id"],
        "name": tool["name"],
        "description": tool["description"],
        "method": tool["method"],
        "url": tool["url"],
        "headers": dict(tool.get("headers") or {}),
        "enabled": bool(tool.get("enabled", True)),
        "created_at": tool.get("created_at", ""),
        "updated_at": tool.get("updated_at", ""),
    }


class ToolWrite(BaseModel):
    """A create body; a PATCH body is the same model with only some keys set."""

    model_config = ConfigDict(extra="forbid")
    name: Any = None
    description: Any = None
    method: Any = None
    url: Any = None
    headers: Any = None
    enabled: Any = None


def _duplicate(tools: list[dict[str, Any]], name: str, *, keep_id: str = "") -> bool:
    return any(tool.get("name") == name and tool.get("id") != keep_id for tool in tools)


# ------------------------------------------------------------- endpoints --


@router.get("/agents/me/tools")
def list_tools(request: Request) -> dict[str, Any]:
    row = _tenant_row(_tid(request))
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")
    return {"tools": [_public(tool) for tool in _stored_tools(row)]}


@router.post("/agents/me/tools", status_code=201)
def create_tool(request: Request, body: ToolWrite) -> dict[str, Any]:
    tenant_id = _tid(request)
    row = _tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")

    fields = _clean_tool(body.model_dump())
    tools = _stored_tools(row)
    if _duplicate(tools, fields["name"]):
        raise HTTPException(
            status_code=409,
            detail={"field": "name", "message": "another tool already uses this name"},
        )

    stamp = _now()
    tool = {"id": str(uuid4()), **fields, "created_at": stamp, "updated_at": stamp}
    _write_tools(tenant_id, row, [*tools, tool])
    return _public(tool)


@router.patch("/agents/me/tools/{tool_id}")
def update_tool(request: Request, tool_id: str, body: ToolWrite) -> dict[str, Any]:
    tenant_id = _tid(request)
    row = _tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")

    sent = body.model_dump(exclude_unset=True)
    if not sent:
        _fail("body", "send at least one field to update")
    unknown = sorted(set(sent) - set(_FIELDS))
    if unknown:  # extra="forbid" already refuses these; kept for a plain message
        _fail(unknown[0], "is not a tool field")

    tools = _stored_tools(row)
    index = next((i for i, tool in enumerate(tools) if tool.get("id") == tool_id), None)
    if index is None:
        raise HTTPException(status_code=404, detail="tool not found")

    merged = {**tools[index], **sent}
    fields = _clean_tool(merged)
    if _duplicate(tools, fields["name"], keep_id=tool_id):
        raise HTTPException(
            status_code=409,
            detail={"field": "name", "message": "another tool already uses this name"},
        )

    updated = {**tools[index], **fields, "updated_at": _now()}
    tools[index] = updated
    _write_tools(tenant_id, row, tools)
    return _public(updated)


@router.delete("/agents/me/tools/{tool_id}")
def delete_tool(request: Request, tool_id: str) -> dict[str, Any]:
    tenant_id = _tid(request)
    row = _tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")

    tools = _stored_tools(row)
    remaining = [tool for tool in tools if tool.get("id") != tool_id]
    if len(remaining) == len(tools):
        raise HTTPException(status_code=404, detail="tool not found")
    _write_tools(tenant_id, row, remaining)
    return {"deleted": True, "id": tool_id}

"""MCP tool modules, composed by :mod:`src.mcp_tools`.

Each module owns one part of the v0 tool surface and adds its tools to the
shared ``mcp`` server from :mod:`src.mcp_tools_parts.context` at import time.
The facade module imports them in registration order and re-exports every name,
so ``src.mcp_tools`` stays the single public namespace (including its
monkeypatch seams).
"""

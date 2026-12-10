"""Injected tool registry for ``tool`` nodes.

A registry is a mapping of tool name to :class:`ToolSpec` (a callable plus a
timeout in seconds). For convenience the normalizer also accepts a bare
callable (default timeout), a ``(callable, timeout)`` pair, or a mapping with
``callable``/``func`` and ``timeout`` keys.

Every call runs on a daemon worker thread so a slow tool cannot hang the graph:
the graph waits at most ``timeout`` seconds, then records a timeout result and
carries on. The abandoned thread is a daemon, so it cannot keep the process
alive after the turn.

Tool exceptions are captured and turned into the same structured error result
as a timeout. No exception from a tool is allowed to escape into LangGraph.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Callable, Mapping

#: Timeout used when a registry entry is a bare callable.
DEFAULT_TIMEOUT = 5.0

#: One-line error messages are truncated to this many characters.
MAX_MESSAGE_CHARS = 300


class ToolRegistryError(ValueError):
    """The injected registry entry is not a callable plus a timeout."""


@dataclass(frozen=True)
class ToolSpec:
    """One registry entry: the callable and its per-call timeout."""

    callable: Callable[..., Any]
    timeout: float = DEFAULT_TIMEOUT

    def __post_init__(self) -> None:
        if not callable(self.callable):
            raise ToolRegistryError("tool entry 'callable' must be callable")
        if (
            isinstance(self.timeout, bool)
            or not isinstance(self.timeout, (int, float))
            or self.timeout <= 0
        ):
            raise ToolRegistryError("tool entry 'timeout' must be a positive number")


def normalize_registry(
    tools: Mapping[str, Any] | None,
) -> dict[str, ToolSpec]:
    """Turn every accepted registry shape into :class:`ToolSpec`.

    An empty mapping means "no tools"; ``None`` is treated the same way.
    """
    if tools is None:
        return {}
    if not isinstance(tools, Mapping):
        raise ToolRegistryError("tools must be a mapping of name to registry entry")
    registry: dict[str, ToolSpec] = {}
    for name, entry in tools.items():
        if not isinstance(name, str) or not name:
            raise ToolRegistryError("tool names must be non-empty strings")
        registry[name] = _normalize_entry(name, entry)
    return registry


def _normalize_entry(name: str, entry: Any) -> ToolSpec:
    if isinstance(entry, ToolSpec):
        return entry
    if isinstance(entry, Mapping):
        func = entry.get("callable", entry.get("func"))
        timeout = entry.get("timeout", DEFAULT_TIMEOUT)
        return _build(name, func, timeout)
    if isinstance(entry, (tuple, list)) and len(entry) == 2:
        return _build(name, entry[0], entry[1])
    if callable(entry):
        return _build(name, entry, DEFAULT_TIMEOUT)
    raise ToolRegistryError(
        f"tool {name!r}: registry entry must be a ToolSpec, a callable, "
        "a (callable, timeout) pair, or an object with 'callable' and 'timeout'"
    )


def _build(name: str, func: Any, timeout: Any) -> ToolSpec:
    if not callable(func):
        raise ToolRegistryError(f"tool {name!r}: entry callable is not callable")
    try:
        return ToolSpec(callable=func, timeout=timeout)
    except ToolRegistryError as exc:
        raise ToolRegistryError(f"tool {name!r}: {exc}") from exc


def call_tool(
    name: str, spec: ToolSpec, arguments: dict[str, Any]
) -> tuple[Any, dict[str, str] | None]:
    """Call ``spec`` with keyword ``arguments``.

    Returns ``(value, None)`` on success and ``(None, error)`` on failure,
    where ``error`` is the ``{"error", "message"}`` pair written into state.
    """
    outcome: dict[str, Any] = {}

    def worker() -> None:
        try:
            outcome["value"] = spec.callable(**arguments)
        except BaseException as exc:  # noqa: BLE001 - tool errors must not escape
            outcome["error"] = exc

    thread = threading.Thread(
        target=worker, name=f"flow-tool-{name}", daemon=True
    )
    thread.start()
    thread.join(spec.timeout)
    if thread.is_alive():
        return None, {
            "error": "TimeoutError",
            "message": (
                f"The tool {name!r} timed out after {spec.timeout:g} seconds."
            ),
        }
    error = outcome.get("error")
    if isinstance(error, BaseException):
        detail = _clean(str(error)).rstrip(".")
        message = f"The tool {name!r} failed with {type(error).__name__}"
        if detail:
            message = f"{message}: {detail}"
        return None, {
            "error": type(error).__name__,
            "message": message + ".",
        }
    return outcome.get("value"), None


def _clean(text: str) -> str:
    """One plain line, no traceback formatting, bounded length."""
    line = " ".join(text.split())
    if len(line) > MAX_MESSAGE_CHARS:
        line = line[: MAX_MESSAGE_CHARS - 1] + "…"
    return line


__all__ = [
    "DEFAULT_TIMEOUT",
    "MAX_MESSAGE_CHARS",
    "ToolRegistryError",
    "ToolSpec",
    "call_tool",
    "normalize_registry",
]

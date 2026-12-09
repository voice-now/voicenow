"""Map Meta's ``{"error": {...}}`` envelope to an actionable problem.

One responsibility per module; see :mod:`src.meta_graph_setup`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .config import redact_secrets
from .constants import (
    INVALID_TOKEN_FORMAT_MESSAGE,
    MAX_ERROR_MESSAGE_CHARS,
    PARAMETER_CODES,
    PERMISSION_CODES,
    RATE_LIMIT_CODES,
    TOKEN_CODES,
    WEBHOOK_PERMISSION,
    _NEXT_STEP_INVALID_TOKEN,
    _NEXT_STEP_NETWORK,
    _NEXT_STEP_PARAMETER,
    _NEXT_STEP_PERMISSION,
    _NEXT_STEP_RATE_LIMIT,
    _NEXT_STEP_TOKEN,
    _NEXT_STEP_UNEXPECTED,
    _TOKEN_FORMAT_MARKERS,
)

@dataclass(frozen=True, slots=True)
class GraphProblem:
    """One mapped Meta Graph failure, ready to show next to the failing step."""

    kind: str
    message: str
    next_step: str
    graph_code: int | None = None
    http_status: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "message": self.message,
            "next_step": self.next_step,
            "graph_code": self.graph_code,
            "http_status": self.http_status,
        }


class GraphError(RuntimeError):
    """A Graph API response Meta rejected, carrying the mapped problem."""

    def __init__(self, problem: GraphProblem) -> None:
        super().__init__(problem.kind)
        self.problem = problem


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _clean(text: Any, *, limit: int = MAX_ERROR_MESSAGE_CHARS) -> str:
    value = " ".join(str(text or "").split())
    return value[:limit]


def _provider_problem(detail: str = "") -> GraphProblem:
    return GraphProblem(
        kind="provider_unavailable",
        message="Meta Graph API could not be reached."
        + (f" {_clean(detail)}" if detail else ""),
        next_step=_NEXT_STEP_NETWORK,
    )


def _invalid_token_problem(
    *,
    graph_code: int | None = None,
    http_status: int | None = None,
) -> GraphProblem:
    return GraphProblem(
        kind="invalid_token_format",
        message=INVALID_TOKEN_FORMAT_MESSAGE,
        next_step=_NEXT_STEP_INVALID_TOKEN,
        graph_code=graph_code,
        http_status=http_status,
    )


def problem_for_payload(
    payload: Any,
    *,
    http_status: int | None = None,
    permission: str = WEBHOOK_PERMISSION,
    redact: Callable[[str], str] = redact_secrets,
) -> GraphProblem:
    """Map Meta's ``{"error": {...}}`` envelope to an actionable problem."""
    error = payload.get("error") if isinstance(payload, dict) else None
    error = error if isinstance(error, dict) else {}
    code = _as_int(error.get("code"))
    graph_message = redact(_clean(error.get("message")))
    if code in TOKEN_CODES:
        # 190 is both "expired" and "not a token at all"; only the second one is
        # fixable by pasting a different value instead of regenerating a token.
        if any(marker in graph_message.lower() for marker in _TOKEN_FORMAT_MARKERS):
            return _invalid_token_problem(graph_code=code, http_status=http_status)
        return GraphProblem(
            kind="token_expired",
            # Item contract: say what happened and what replaces the token.
            message="Your access token expired or is invalid: generate a new system-user token.",
            next_step=_NEXT_STEP_TOKEN,
            graph_code=code,
            http_status=http_status,
        )
    if code in PARAMETER_CODES:
        return GraphProblem(
            kind="invalid_parameter",
            message="Meta rejected a parameter: "
            + (graph_message or f"no Graph message (HTTP {http_status})."),
            next_step=_NEXT_STEP_PARAMETER,
            graph_code=code,
            http_status=http_status,
        )
    if code in PERMISSION_CODES:
        return GraphProblem(
            kind="missing_permission",
            message=f"The access token is missing the {permission} permission.",
            next_step=_NEXT_STEP_PERMISSION.format(permission=permission),
            graph_code=code,
            http_status=http_status,
        )
    if code in RATE_LIMIT_CODES:
        return GraphProblem(
            kind="rate_limited",
            message=(
                "Meta is rate limiting this app"
                + (f": {graph_message}" if graph_message else ".")
            ),
            next_step=_NEXT_STEP_RATE_LIMIT,
            graph_code=code,
            http_status=http_status,
        )
    return GraphProblem(
        kind="graph_error",
        message=(
            (f"Meta Graph API rejected the request: {graph_message}" if graph_message else "")
            or f"Meta Graph API rejected the request (HTTP {http_status})."
        ),
        next_step=_NEXT_STEP_UNEXPECTED,
        graph_code=code,
        http_status=http_status,
    )


def _unexpected(payload_status: int | None) -> GraphProblem:
    return GraphProblem(
        kind="unexpected_response",
        message=f"Meta Graph API returned an unexpected payload (HTTP {payload_status}).",
        next_step=_NEXT_STEP_UNEXPECTED,
        http_status=payload_status,
    )

"""One failure, one plain sentence.

Every step raises :class:`ServiceError` carrying the message and the next
action the UI and the CLI print. Graph and transport failures are mapped here so
no call site repeats the mapping and no raw Graph error escapes.
"""

from __future__ import annotations

from typing import Any

from src.meta_graph_setup import GraphError, GraphProblem, MetaGraphClient
from src.providers.base import ProviderUnavailable


class ServiceError(RuntimeError):
    """A step the wizard refuses, with the plain sentence the UI shows."""

    def __init__(self, problem: GraphProblem, *, status_code: int = 422) -> None:
        super().__init__(problem.message)
        self.problem = problem
        self.status_code = status_code

    def public(self) -> dict[str, Any]:
        return {
            "detail": self.problem.message,
            "next_step": self.problem.next_step,
            **self.problem.as_dict(),
        }


def problem(
    kind: str,
    message: str,
    next_step: str,
    *,
    code: int | None = None,
    status: int = 422,
) -> ServiceError:
    return ServiceError(
        GraphProblem(kind=kind, message=message, next_step=next_step, graph_code=code),
        status_code=status,
    )


def map_error(exc: Exception, client: MetaGraphClient | None = None) -> ServiceError:
    """Turn a Graph or transport failure into one actionable sentence."""
    if isinstance(exc, ServiceError):
        return exc
    if isinstance(exc, GraphError):
        status = 502 if exc.problem.kind == "provider_unavailable" else 422
        if exc.problem.kind == "missing_permission":
            status = 403
        return ServiceError(exc.problem, status_code=status)
    if isinstance(exc, ProviderUnavailable):
        if client is not None and client.ipv4_retry_used:
            # Both address families failed: this is the host's network, not a
            # slow Graph API, so the sentence must say which one to fix.
            return problem(
                "network_unreachable",
                "Meta Graph API was unreachable over IPv6, and the IPv4 retry failed too.",
                (
                    "Fix this host's route to graph.facebook.com: check the egress firewall, "
                    "a proxy, and whether an IPv6-only network needs an IPv4 fallback."
                ),
                status=502,
            )
        return problem(
            "provider_unavailable",
            "Meta Graph API could not be reached.",
            (
                "Check that this server can reach graph.facebook.com over HTTPS, then try again. "
                "If the rest of the install is online, Meta may be having an outage."
            ),
            status=502,
        )
    return problem(
        "unexpected_error",
        "The step could not be completed.",
        "Try again once. If it keeps failing, check the API log for the Graph error code.",
        status=502,
    )




__all__ = ["ServiceError", "map_error", "problem"]

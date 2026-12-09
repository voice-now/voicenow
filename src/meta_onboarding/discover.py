"""Find the WhatsApp Business Account a saved token can reach (D6).

Four paths, tried in the order the spec fixes, and the path that worked is kept
so support can see why discovery succeeded:

1. ``GET /me/businesses`` then ``owned_whatsapp_business_accounts`` and
   ``client_whatsapp_business_accounts`` for each business.
2. ``GET /me/assigned_whatsapp_business_accounts``.
3. Matching the Phone Number ID through ``GET /{waba_id}/phone_numbers`` for
   every candidate.
4. Nothing found: one manual WABA ID field, with a link to WhatsApp Manager.

A failed edge never stops the later paths. Only a token that Meta rejects
outright, or an unreachable Graph API, ends discovery early, because every
later call would fail the same way.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.meta_graph_setup import (
    GraphError,
    GraphProblem,
    MetaGraphClient,
    WEBHOOK_PERMISSION,
)
from src.providers.base import ProviderUnavailable

# Discovery paths, in the order they are tried. The string is stored with the
# state so a support ticket says which one found the account.
PATH_BUSINESSES = "me_businesses"
PATH_ASSIGNED = "me_assigned"
PATH_PHONE_MATCH = "phone_match"
PATH_MANUAL = "manual"
ORDER = (PATH_BUSINESSES, PATH_ASSIGNED, PATH_PHONE_MATCH)

BLOCKING_KINDS = frozenset({"token_expired", "invalid_token_format", "provider_unavailable"})
PHONE_FIELDS = "display_phone_number,verified_name,quality_rating,status"


@dataclass(frozen=True)
class Candidate:
    waba_id: str
    name: str
    path: str

    def public(self) -> dict[str, str]:
        from src.meta_onboarding.state import mask_id

        return {"waba_id": self.waba_id, "masked_id": mask_id(self.waba_id), "name": self.name, "path": self.path}


@dataclass
class Discovery:
    candidates: list[Candidate] = field(default_factory=list)
    path_used: str | None = None
    manual_required: bool = False
    matched_waba_id: str | None = None
    problems: list[GraphProblem] = field(default_factory=list)

    def public(self) -> dict[str, Any]:
        return {
            "candidates": [candidate.public() for candidate in self.candidates],
            "path": self.path_used,
            "manual_required": self.manual_required,
            "matched_waba_id": self.matched_waba_id,
            "problems": [problem.as_dict() for problem in self.problems],
        }


class DiscoveryBlocked(RuntimeError):
    """Discovery cannot continue until the token or the network is fixed."""

    def __init__(self, problem: GraphProblem) -> None:
        super().__init__(problem.kind)
        self.problem = problem


def _data(payload: Any) -> list[dict[str, Any]]:
    rows = payload.get("data") if isinstance(payload, dict) else None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _collect(
    client: MetaGraphClient,
    path: str,
    payload: Any,
    seen: dict[str, Candidate],
    problems: list[GraphProblem],
) -> None:
    for row in _data(payload):
        waba_id = str(row.get("id") or "").strip()
        if not waba_id or waba_id in seen:
            continue
        seen[waba_id] = Candidate(
            waba_id=waba_id,
            name=str(row.get("name") or "").strip(),
            path=path,
        )


def _read(
    client: MetaGraphClient,
    path: str,
    *,
    params: dict[str, str] | None = None,
) -> Any | None:
    try:
        return client.request("GET", path, params=params, permission=WEBHOOK_PERMISSION)
    except GraphError as exc:
        if exc.problem.kind in BLOCKING_KINDS:
            raise DiscoveryBlocked(exc.problem) from exc
        return exc.problem
    except ProviderUnavailable as exc:
        from src.meta_graph_setup import GraphProblem as Problem

        raise DiscoveryBlocked(
            Problem(
                kind="provider_unavailable",
                message="Meta Graph API could not be reached.",
                next_step="Check that this server can reach graph.facebook.com, then try again.",
            )
        ) from exc


def _businesses(client: MetaGraphClient, seen: dict[str, Candidate], problems: list[GraphProblem]) -> bool:
    """Path 1: every business, then its owned and client WABAs."""
    found = False
    result = _read(client, "me/businesses", params={"fields": "id,name", "limit": "50"})
    if isinstance(result, GraphProblem):
        problems.append(result)
        return False
    businesses = _data(result)
    for business in businesses:
        business_id = str(business.get("id") or "").strip()
        if not business_id:
            continue
        for edge in ("owned_whatsapp_business_accounts", "client_whatsapp_business_accounts"):
            edge_result = _read(
                client,
                f"{business_id}/{edge}",
                params={"fields": "id,name", "limit": "50"},
            )
            if isinstance(edge_result, GraphProblem):
                problems.append(edge_result)
                continue
            before = len(seen)
            _collect(client, PATH_BUSINESSES, edge_result, seen, problems)
            found = found or len(seen) > before
    return found


def _assigned(client: MetaGraphClient, seen: dict[str, Candidate], problems: list[GraphProblem]) -> bool:
    """Path 2: accounts assigned to the token holder."""
    result = _read(
        client,
        "me/assigned_whatsapp_business_accounts",
        params={"fields": "id,name", "limit": "50"},
    )
    if isinstance(result, GraphProblem):
        problems.append(result)
        return False
    before = len(seen)
    _collect(client, PATH_ASSIGNED, result, seen, problems)
    return len(seen) > before


def _phone_match(
    client: MetaGraphClient,
    seen: dict[str, Candidate],
    phone_number_id: str,
    problems: list[GraphProblem],
) -> str | None:
    """Path 3: which candidate WABA actually lists this Phone Number ID."""
    for candidate in list(seen.values()):
        result = _read(
            client,
            f"{candidate.waba_id}/phone_numbers",
            params={"fields": "id," + PHONE_FIELDS, "limit": "50"},
        )
        if isinstance(result, GraphProblem):
            problems.append(result)
            continue
        if any(str(row.get("id") or "") == phone_number_id for row in _data(result)):
            return candidate.waba_id
    return None


def discover(
    client: MetaGraphClient,
    *,
    phone_number_id: str | None = None,
) -> Discovery:
    """Run the four paths and return candidates plus the path that found them."""
    seen: dict[str, Candidate] = {}
    problems: list[GraphProblem] = []
    path_used: str | None = None

    if _businesses(client, seen, problems):
        path_used = PATH_BUSINESSES
    if not seen and _assigned(client, seen, problems):
        path_used = PATH_ASSIGNED

    matched: str | None = None
    phone = str(phone_number_id or "").strip()
    if phone and seen:
        matched = _phone_match(client, seen, phone, problems)
        if matched:
            path_used = PATH_PHONE_MATCH

    candidates = sorted(seen.values(), key=lambda item: item.waba_id)
    if not candidates:
        return Discovery(
            candidates=[],
            path_used=PATH_MANUAL,
            manual_required=True,
            matched_waba_id=None,
            problems=problems,
        )
    return Discovery(
        candidates=candidates,
        path_used=path_used,
        manual_required=False,
        matched_waba_id=matched,
        problems=problems,
    )


__all__ = [
    "Candidate",
    "Discovery",
    "DiscoveryBlocked",
    "ORDER",
    "PATH_ASSIGNED",
    "PATH_BUSINESSES",
    "PATH_MANUAL",
    "PATH_PHONE_MATCH",
    "PHONE_FIELDS",
    "discover",
]

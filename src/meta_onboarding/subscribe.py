"""Subscribe this Meta app to a WhatsApp Business Account (D6 support).

Meta only delivers webhook events to an app listed under the WABA's
``subscribed_apps`` edge. The ``POST`` is idempotent at Meta: repeating it adds
nothing. Both calls are read back, so the wizard reports what Meta says instead
of assuming the write worked.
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


@dataclass(frozen=True)
class LinkedApp:
    app_id: str
    name: str

    def public(self) -> dict[str, str]:
        return {"app_id": self.app_id, "name": self.name}


@dataclass
class LinkResult:
    linked: bool = False
    apps: list[LinkedApp] = field(default_factory=list)
    problem: GraphProblem | None = None
    # Meta accepted the POST but the read-back did not list the app yet.
    pending: bool = False

    def public(self) -> dict[str, Any]:
        return {
            "linked": self.linked,
            "pending": self.pending,
            "apps": [app.public() for app in self.apps],
            "problem": self.problem.as_dict() if self.problem else None,
        }


def parse_subscribed(payload: Any) -> list[LinkedApp]:
    """Normalise both documented ``subscribed_apps`` payload shapes."""
    rows = payload.get("data") if isinstance(payload, dict) else None
    apps: list[LinkedApp] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        nested = row.get("whatsapp_business_api_data")
        source = nested if isinstance(nested, dict) else row
        app_id = str(source.get("id") or "").strip()
        if app_id:
            apps.append(LinkedApp(app_id=app_id, name=str(source.get("name") or "").strip()))
    return apps


def read(client: MetaGraphClient, waba_id: str) -> tuple[list[LinkedApp], GraphProblem | None]:
    """Read the subscription back. Returns the apps and any mapped failure."""
    try:
        payload = client.request(
            "GET",
            f"{waba_id}/subscribed_apps",
            permission=WEBHOOK_PERMISSION,
        )
    except GraphError as exc:
        return [], exc.problem
    except ProviderUnavailable:
        return [], GraphProblem(
            kind="provider_unavailable",
            message="Meta Graph API could not be reached.",
            next_step="Check that this server can reach graph.facebook.com, then try again.",
        )
    return parse_subscribed(payload), None


def link(client: MetaGraphClient, waba_id: str, app_id: str) -> LinkResult:
    """Subscribe the app, then read the edge back (idempotent).

    A second call with the same ids changes nothing at Meta and returns the
    same result, so a retried request never creates a second subscription.
    """
    target = str(app_id or "").strip()
    try:
        client.request(
            "POST",
            f"{waba_id}/subscribed_apps",
            permission=WEBHOOK_PERMISSION,
        )
    except GraphError as exc:
        return LinkResult(problem=exc.problem)
    except ProviderUnavailable:
        return LinkResult(
            problem=GraphProblem(
                kind="provider_unavailable",
                message="Meta Graph API could not be reached.",
                next_step="Check that this server can reach graph.facebook.com, then try again.",
            )
        )

    apps, problem = read(client, waba_id)
    if problem is not None:
        return LinkResult(apps=apps, problem=problem)
    listed = any(app.app_id == target for app in apps) if target else bool(apps)
    if listed:
        return LinkResult(linked=True, apps=apps)
    if apps:
        problem = GraphProblem(
            kind="wrong_app",
            message=f"Meta lists app {apps[0].app_id} as subscribed, not {target}.",
            next_step=(
                "Save the App ID whose access token you are using, then link again. "
                "Another Meta app cannot receive this account's events."
            ),
        )
        return LinkResult(apps=apps, problem=problem)
    return LinkResult(apps=[], pending=True)


__all__ = ["LinkResult", "LinkedApp", "link", "parse_subscribed", "read"]

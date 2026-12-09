"""Register this install's webhook on the Meta app (D5, step 7 of the manual).

``POST /{app-id}/subscriptions`` tells Meta where to deliver
``whatsapp_business_account`` events and which shared string proves the
handshake. The payload is fixed by the spec and by Meta's app-level Webhooks
documentation:

``object=whatsapp_business_account``, ``callback_url``, ``verify_token``,
``fields=messages``.

Registration only runs after the callback answers our own handshake, because a
callback Meta cannot reach would leave the app subscribed to a dead URL.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from typing import Any

from src.meta_graph_setup import GraphError, GraphProblem, MetaGraphClient
from src.providers.base import ProviderUnavailable

WEBHOOK_OBJECT = "whatsapp_business_account"
WEBHOOK_FIELDS = "messages"
VERIFY_TOKEN_PREFIX = "vn-verify-"
VERIFY_TOKEN_BYTES = 16


def new_verify_token() -> str:
    """Our own handshake string. Shared with Meta on purpose, not a credential."""
    return f"{VERIFY_TOKEN_PREFIX}{secrets.token_hex(VERIFY_TOKEN_BYTES)}"


def callback_url(public_base_url: str) -> str:
    return f"{str(public_base_url or '').rstrip('/')}/api/meta/webhook"


def subscription_params(app_id: str, *, callback: str, verify_token: str) -> dict[str, str]:
    """The exact form Meta expects. Pure, so a test can assert every field."""
    return {
        "object": WEBHOOK_OBJECT,
        "callback_url": callback,
        "verify_token": verify_token,
        "fields": WEBHOOK_FIELDS,
    }


@dataclass
class WebhookResult:
    registered: bool = False
    callback_url: str = ""
    fields: list[str] = field(default_factory=list)
    problem: GraphProblem | None = None
    # Meta accepted the POST but the read-back has not caught up yet.
    pending: bool = False

    def public(self) -> dict[str, Any]:
        return {
            "registered": self.registered,
            "pending": self.pending,
            "callback_url": self.callback_url,
            "fields": list(self.fields),
            "problem": self.problem.as_dict() if self.problem else None,
        }


def _provider_problem() -> GraphProblem:
    return GraphProblem(
        kind="provider_unavailable",
        message="Meta Graph API could not be reached.",
        next_step="Check that this server can reach graph.facebook.com, then try again.",
    )


def _entries(payload: Any) -> list[dict[str, Any]]:
    rows = payload.get("data") if isinstance(payload, dict) else None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def registered_fields(payload: Any) -> tuple[str, list[str]]:
    """Return (callback_url, fields) for the WhatsApp object, if Meta lists it."""
    for entry in _entries(payload):
        if str(entry.get("object") or "") != WEBHOOK_OBJECT:
            continue
        fields = entry.get("fields")
        names = [str(item) for item in fields] if isinstance(fields, list) else []
        return str(entry.get("callback_url") or ""), names
    return "", []


def read(client: MetaGraphClient, app_id: str) -> tuple[str, list[str], GraphProblem | None]:
    try:
        payload = client.request("GET", f"{app_id}/subscriptions")
    except GraphError as exc:
        return "", [], exc.problem
    except ProviderUnavailable:
        return "", [], _provider_problem()
    callback, fields = registered_fields(payload)
    return callback, fields, None


def register(
    client: MetaGraphClient,
    app_id: str,
    *,
    callback: str,
    verify_token: str,
) -> WebhookResult:
    """Write the subscription, then read it back. Safe to run twice."""
    params = subscription_params(app_id, callback=callback, verify_token=verify_token)
    try:
        client.request("POST", f"{app_id}/subscriptions", params=params)
    except GraphError as exc:
        return WebhookResult(callback_url=callback, problem=exc.problem)
    except ProviderUnavailable:
        return WebhookResult(callback_url=callback, problem=_provider_problem())

    stored_callback, fields, problem = read(client, app_id)
    if problem is not None:
        return WebhookResult(callback_url=callback, problem=problem)
    if stored_callback == callback and WEBHOOK_FIELDS in fields:
        return WebhookResult(registered=True, callback_url=callback, fields=fields)
    if stored_callback or fields:
        message = (
            f"Meta lists {stored_callback or 'another callback'} with fields "
            f"{', '.join(fields) or 'none'}, not {callback} with {WEBHOOK_FIELDS}."
        )
        return WebhookResult(
            callback_url=callback,
            fields=fields,
            problem=GraphProblem(
                kind="webhook_mismatch",
                message=message,
                next_step="Register the webhook again, or remove the other subscription in Meta and retry.",
            ),
        )
    return WebhookResult(callback_url=callback, fields=[], pending=True)


__all__ = [
    "VERIFY_TOKEN_PREFIX",
    "WEBHOOK_FIELDS",
    "WEBHOOK_OBJECT",
    "WebhookResult",
    "callback_url",
    "new_verify_token",
    "read",
    "register",
    "registered_fields",
    "subscription_params",
]

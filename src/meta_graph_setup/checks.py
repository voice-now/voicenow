"""The setup checks: subscription, phone numbers and the bound number.

One responsibility per module; see :mod:`src.meta_graph_setup`.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from src.providers.base import ProviderUnavailable

from .client import MetaGraphClient
from .constants import WEBHOOK_PERMISSION, _ID_PATTERN, _NEXT_STEP_PARAMETER
from .problems import (
    GraphError,
    GraphProblem,
    _as_int,
    _provider_problem,
    _unexpected,
)

def _graph_id(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not _ID_PATTERN.fullmatch(text):
        raise ValueError(f"invalid {field}")
    return text


def _step(
    state: str,
    ok: bool,
    *,
    detail: str = "",
    next_step: str | None = None,
    error: GraphProblem | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "state": state,
        "ok": ok,
        "detail": detail,
        "next_step": next_step,
        "error": error.as_dict() if error else None,
        **extra,
    }


def _failed(problem: GraphProblem, **extra: Any) -> dict[str, Any]:
    return _step(
        "failed",
        False,
        detail=problem.message,
        next_step=problem.next_step,
        error=problem,
        **extra,
    )


def _skipped(blocker: GraphProblem, **extra: Any) -> dict[str, Any]:
    return _step(
        "skipped",
        False,
        detail=f"Not checked: {blocker.message}",
        next_step=blocker.next_step,
        error=blocker,
        **extra,
    )


def _blocking(step: dict[str, Any]) -> GraphProblem | None:
    """A failure that makes every later Graph call pointless."""
    error = step.get("error")
    if isinstance(error, dict) and error.get("kind") in (
        "token_expired",
        "invalid_token_format",
        "provider_unavailable",
    ):
        return GraphProblem(
            kind=str(error["kind"]),
            message=str(error.get("message") or ""),
            next_step=str(error.get("next_step") or ""),
            graph_code=_as_int(error.get("graph_code")),
            http_status=_as_int(error.get("http_status")),
        )
    return None


def _subscribed_apps(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Normalize both documented ``subscribed_apps`` payload shapes."""
    data = payload.get("data")
    apps: list[dict[str, str]] = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        nested = item.get("whatsapp_business_api_data")
        source = nested if isinstance(nested, dict) else item
        app_id = str(source.get("id") or "").strip()
        if not app_id:
            continue
        apps.append({"id": app_id, "name": str(source.get("name") or "").strip()})
    return apps


def _check_subscription(
    client: MetaGraphClient,
    waba_id: str,
    app_id: str | None,
    *,
    subscribe: bool,
) -> dict[str, Any]:
    try:
        if subscribe:
            client.request(
                "POST", f"{waba_id}/subscribed_apps", permission=WEBHOOK_PERMISSION
            )
        payload = client.request(
            "GET", f"{waba_id}/subscribed_apps", permission=WEBHOOK_PERMISSION
        )
    except GraphError as exc:
        return _failed(exc.problem, subscribed=None, apps=[])
    except ProviderUnavailable as exc:
        return _failed(_provider_problem(str(exc)), subscribed=None, apps=[])

    apps = _subscribed_apps(payload)
    app_ids = [item["id"] for item in apps]
    listed = bool(app_id and app_id in app_ids) if app_id else bool(apps)
    if listed:
        return _step(
            "ok",
            True,
            detail=f"Meta lists app {app_id or app_ids[0]} as subscribed to this WABA.",
            subscribed=True,
            apps=apps,
        )
    if apps:
        return _step(
            "attention",
            False,
            detail=(
                "Meta lists another app as subscribed to this WABA, not "
                f"{(app_id or 'this app')}."
            ),
            next_step=(
                "Save the App ID whose System User token you are using, then re-check. "
                "A different Meta app cannot receive this WABA's events."
            ),
            subscribed=False,
            apps=apps,
        )
    if subscribe:
        return _step(
            "attention",
            False,
            detail="Meta accepted the subscribe call but still lists no subscribed app.",
            next_step="Wait a few seconds and re-check; if it stays empty, confirm the System User still has whatsapp_business_management.",
            subscribed=False,
            apps=[],
        )
    return _step(
        "attention",
        False,
        detail="No app is subscribed to this WABA, so Meta sends no events.",
        next_step="Run Verify connection to subscribe this app, then re-check.",
        subscribed=False,
        apps=[],
    )


def _check_numbers(
    client: MetaGraphClient,
    waba_id: str,
    phone_number_id: str,
    blocker: GraphProblem | None,
) -> dict[str, Any]:
    if blocker is not None:
        return _skipped(blocker, items=[], bound_phone_listed=None)
    try:
        payload = client.request(
            "GET",
            f"{waba_id}/phone_numbers",
            params={
                "fields": "display_phone_number,verified_name,quality_rating,status",
            },
            permission=WEBHOOK_PERMISSION,
        )
    except GraphError as exc:
        return _failed(exc.problem, items=[], bound_phone_listed=None)
    except ProviderUnavailable as exc:
        return _failed(_provider_problem(str(exc)), items=[], bound_phone_listed=None)

    data = payload.get("data")
    if not isinstance(data, list):
        problem = _unexpected(200)
        return _failed(problem, items=[], bound_phone_listed=None)
    items = [
        {
            "id": str(item.get("id") or ""),
            "display_phone_number": item.get("display_phone_number"),
            "verified_name": item.get("verified_name"),
            "quality_rating": item.get("quality_rating"),
            "status": item.get("status"),
        }
        for item in data
        if isinstance(item, dict)
    ]
    listed = any(item["id"] == phone_number_id for item in items)
    if not items:
        return _step(
            "attention",
            False,
            detail="Meta returned no phone numbers for this WABA.",
            next_step=(
                "Add the number to this WhatsApp Business Account in Meta WhatsApp "
                "Manager, then re-check."
            ),
            items=[],
            bound_phone_listed=False,
        )
    if not listed:
        return _step(
            "attention",
            False,
            detail=f"Phone Number ID {phone_number_id} is not part of this WABA.",
            next_step=_NEXT_STEP_PARAMETER,
            items=items,
            bound_phone_listed=False,
        )
    return _step(
        "ok",
        True,
        detail=f"Meta returned {len(items)} phone number(s) for this WABA.",
        items=items,
        bound_phone_listed=True,
    )


def _check_phone(
    client: MetaGraphClient,
    phone_number_id: str,
    numbers: dict[str, Any],
    blocker: GraphProblem | None,
) -> dict[str, Any]:
    extra: dict[str, Any] = {
        "display_phone_number": None,
        "verified_name": None,
        "quality_rating": None,
        "status": None,
        "code_verification_status": None,
        "listed": None,
    }
    if blocker is not None:
        return _skipped(blocker, **extra)
    try:
        payload = client.request(
            "GET",
            phone_number_id,
            params={
                "fields": (
                    "display_phone_number,verified_name,quality_rating,"
                    "code_verification_status"
                )
            },
            permission=WEBHOOK_PERMISSION,
        )
    except GraphError as exc:
        return _failed(exc.problem, **extra)
    except ProviderUnavailable as exc:
        return _failed(_provider_problem(str(exc)), **extra)

    display = payload.get("display_phone_number")
    if not display:
        return _failed(_unexpected(200), **extra)
    listed_item = next(
        (
            item
            for item in numbers.get("items") or []
            if item.get("id") == phone_number_id
        ),
        None,
    )
    detail = {
        "display_phone_number": display,
        "verified_name": payload.get("verified_name"),
        "quality_rating": payload.get("quality_rating"),
        "status": listed_item.get("status") if listed_item else None,
        "code_verification_status": payload.get("code_verification_status"),
        "listed": listed_item is not None,
    }
    status = detail["status"]
    quality = detail["quality_rating"] or "unknown"
    if status is not None and status != "CONNECTED":
        return _step(
            "attention",
            False,
            detail=f"Number {display} is not usable yet (status {status}, quality {quality}).",
            next_step=(
                "Finish the number's verification in Meta WhatsApp Manager; it must show "
                "CONNECTED before messages can flow."
            ),
            **detail,
        )
    return _step(
        "ok",
        True,
        detail=(
            f"Number {display} is usable"
            f" ({'status ' + status if status else 'status not reported'}, quality {quality})."
        ),
        **detail,
    )


def _checked_at(now: datetime | None) -> str:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _network_step(client: MetaGraphClient) -> dict[str, Any]:
    """Report the resolver path so the panel can say "IPv4 retry used"."""
    if client.ipv4_retry_used and client.ipv4_failure:
        problem = _provider_problem(client.ipv4_failure)
        return _step(
            "failed",
            False,
            detail=(
                "Meta Graph API was unreachable over IPv6, and the forced IPv4 retry "
                "failed too."
            ),
            next_step=problem.next_step,
            error=problem,
            ipv4_retry=True,
        )
    if client.ipv4_retry_used:
        return _step(
            "ok",
            True,
            detail=(
                "IPv4 retry used: graph.facebook.com was unreachable over IPv6, so the "
                "retried request and the rest of this check used IPv4."
            ),
            ipv4_retry=True,
        )
    return _step(
        "ok",
        True,
        detail="No IPv4 fallback was needed.",
        ipv4_retry=False,
    )

"""Live Graph verification for manual Meta-social channels (Messenger & Instagram DM).

Checks the asset, token ownership, required permissions and webhook
subscription. The Page access token is only sent in the Authorization header
by :class:`src.meta_graph_setup.MetaGraphClient`; every returned detail passes
through :func:`src.provider_errors.sanitize_provider_error` with the token as an
exact secret so it can never appear in a report or error.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

import httpx

from src.channels.meta_social import (
    REQUIRED_PERMISSIONS,
    REQUIRED_SUBSCRIBED_FIELDS,
    SOCIAL_CHANNELS,
)
from src.meta_graph_setup import (
    GraphError,
    GraphProblem,
    MetaGraphClient,
)
from src.providers.base import ProviderUnavailable
from src.provider_errors import sanitize_provider_error

_ASSET_RE = re.compile(r"[0-9]{1,32}")


def _clean(value: Any, secrets: tuple[str, ...]) -> str:
    return sanitize_provider_error(value, secrets=secrets) or ""


def _checked_at(now: datetime | None) -> str:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _step(
    state: str,
    ok: bool,
    *,
    detail: str = "",
    next_step: str | None = None,
    error: dict[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "state": state,
        "ok": ok,
        "detail": detail,
        "next_step": next_step,
        "error": error,
        **extra,
    }


def _problem_dict(problem: GraphProblem, secrets: tuple[str, ...]) -> dict[str, Any]:
    return {
        "kind": problem.kind,
        "message": _clean(problem.message, secrets),
        "next_step": _clean(problem.next_step, secrets),
        "graph_code": problem.graph_code,
        "http_status": problem.http_status,
    }


def _failed(problem: GraphProblem, secrets: tuple[str, ...], **extra: Any) -> dict[str, Any]:
    return _step(
        "failed",
        False,
        detail=_clean(problem.message, secrets),
        next_step=_clean(problem.next_step, secrets),
        error=_problem_dict(problem, secrets),
        **extra,
    )


def _skipped(problem: GraphProblem, secrets: tuple[str, ...], **extra: Any) -> dict[str, Any]:
    return _step(
        "skipped",
        False,
        detail=_clean(f"Not checked: {problem.message}", secrets),
        next_step=_clean(problem.next_step, secrets),
        error=_problem_dict(problem, secrets),
        **extra,
    )


def _provider_problem() -> GraphProblem:
    return GraphProblem(
        kind="provider_unavailable",
        message="Meta Graph API could not be reached.",
        next_step="Check that this server can reach graph.facebook.com over HTTPS, then try again.",
    )


def _blocking(step: dict[str, Any]) -> GraphProblem | None:
    error = step.get("error")
    if not isinstance(error, dict):
        return None
    kind = str(error.get("kind") or "")
    return GraphProblem(
        kind=kind or "verification_blocked",
        message=str(error.get("message") or ""),
        next_step=str(error.get("next_step") or ""),
        graph_code=error.get("graph_code"),
        http_status=error.get("http_status"),
    )


def _check_asset(
    client: MetaGraphClient,
    asset_id: str,
    kind: str,
    secrets: tuple[str, ...],
    *,
    page_id: str | None = None,
) -> dict[str, Any]:
    if kind == "instagram":
        return _check_instagram_asset(client, asset_id, page_id or "", secrets)
    label = "Page"
    try:
        payload = client.request(
            "GET",
            asset_id,
            params={"fields": "id,name"},
            permission="pages_show_list",
        )
        me = client.request(
            "GET",
            "me",
            params={"fields": "id,name"},
            permission="pages_show_list",
        )
    except GraphError as exc:
        return _failed(exc.problem, secrets, asset_id=asset_id, name=None, token_asset_id=None)
    except ProviderUnavailable:
        return _failed(_provider_problem(), secrets, asset_id=asset_id, name=None, token_asset_id=None)

    returned_id = str(payload.get("id") or "").strip()
    token_id = str(me.get("id") or "").strip()
    raw_name = str(payload.get("name") or me.get("name") or "").strip()
    name = (_clean(raw_name, secrets) or None) if raw_name else None
    if returned_id != asset_id:
        problem = GraphProblem(
            kind="invalid_parameter",
            message=f"Meta returned {label} {returned_id or 'without an id'}, not {asset_id}.",
            next_step="Compare the Page ID with Meta Business Suite and save the corrected value.",
        )
        return _failed(problem, secrets, asset_id=asset_id, name=name, token_asset_id=token_id)
    if token_id != asset_id:
        problem = GraphProblem(
            kind="wrong_asset",
            message=(
                f"The access token belongs to asset {token_id or 'unknown'}, not {label} {asset_id}. "
                "Use a Page access token for this Page."
            ),
            next_step=(
                "Generate a Page access token for this Page with pages_show_list, "
                "pages_manage_metadata and pages_messaging, then save it again."
            ),
        )
        return _step(
            "attention",
            False,
            detail=_clean(problem.message, secrets),
            next_step=_clean(problem.next_step, secrets),
            error=_problem_dict(problem, secrets),
            asset_id=asset_id,
            name=name,
            token_asset_id=token_id,
        )
    return _step(
        "ok",
        True,
        detail=_clean(f"Meta confirmed {label} {asset_id}" + (f" ({name})." if name else "."), secrets),
        asset_id=asset_id,
        name=name,
        token_asset_id=token_id,
    )


def _instagram_problem(
    kind: str,
    message: str,
    next_step: str,
) -> GraphProblem:
    return GraphProblem(kind=kind, message=message, next_step=next_step)


def _check_instagram_asset(
    client: MetaGraphClient,
    ig_id: str,
    page_id: str,
    secrets: tuple[str, ...],
) -> dict[str, Any]:
    extra: dict[str, Any] = {
        "asset_id": ig_id,
        "page_id": page_id,
        "name": None,
        "username": None,
        "linked_ig_id": None,
        "token_asset_id": None,
    }
    try:
        page = client.request(
            "GET",
            page_id,
            params={"fields": "instagram_business_account{id,username}"},
            permission="instagram_basic",
        )
        me = client.request(
            "GET",
            "me",
            params={"fields": "id,name"},
            permission="pages_show_list",
        )
    except GraphError as exc:
        return _failed(exc.problem, secrets, **extra)
    except ProviderUnavailable:
        return _failed(_provider_problem(), secrets, **extra)

    returned_id = str(page.get("id") or "").strip()
    token_id = str(me.get("id") or "").strip()
    extra["token_asset_id"] = token_id
    if returned_id != page_id:
        problem = GraphProblem(
            kind="invalid_parameter",
            message=f"Meta returned Page {returned_id or 'without an id'}, not {page_id}.",
            next_step=(
                "Compare the linked Page ID with Meta Business Suite and save the corrected value."
            ),
        )
        return _failed(problem, secrets, **extra)
    if token_id != page_id:
        problem = GraphProblem(
            kind="wrong_asset",
            message=(
                f"The access token belongs to asset {token_id or 'unknown'}, not Page {page_id}. "
                "Use a Page access token for the Facebook Page linked to this Instagram account."
            ),
            next_step=(
                "Generate a Page access token for this Page with instagram_basic, "
                "instagram_manage_messages, pages_show_list and pages_manage_metadata, "
                "then save it again."
            ),
        )
        return _step(
            "attention",
            False,
            detail=_clean(problem.message, secrets),
            next_step=_clean(problem.next_step, secrets),
            error=_problem_dict(problem, secrets),
            **extra,
        )
    linked = page.get("instagram_business_account")
    linked_id = (
        str(linked.get("id") or "").strip() if isinstance(linked, Mapping) else ""
    )
    if not linked_id:
        problem = _instagram_problem(
            "instagram_not_linked",
            (
                f"The Facebook Page {page_id} has no linked Instagram Professional account. "
                "Only a linked Professional (Business or Creator) account can receive Instagram DMs."
            ),
            (
                "Convert the Instagram account to a Professional account, link it to this "
                "Facebook Page in Meta Business Suite, then save and verify again."
            ),
        )
        return _step(
            "attention",
            False,
            detail=_clean(problem.message, secrets),
            next_step=_clean(problem.next_step, secrets),
            error=_problem_dict(problem, secrets),
            **extra,
        )
    username = _clean(linked.get("username"), secrets) or None
    extra["linked_ig_id"] = linked_id
    extra["username"] = username
    if linked_id != ig_id:
        problem = _instagram_problem(
            "instagram_mismatch",
            f"The Facebook Page {page_id} is linked to Instagram account {linked_id}, not {ig_id}.",
            (
                "Enter the Instagram Professional Account ID linked to this Page or link the "
                "correct account in Meta Business Suite, then save and verify again."
            ),
        )
        return _step(
            "attention",
            False,
            detail=_clean(problem.message, secrets),
            next_step=_clean(problem.next_step, secrets),
            error=_problem_dict(problem, secrets),
            **extra,
        )
    extra["name"] = username
    label = f"@{username}" if username else f"Instagram account {ig_id}"
    detail = _clean(
        f"Meta confirmed {label} ({ig_id}) is linked to Page {page_id}.",
        secrets,
    )
    return _step("ok", True, detail=detail, **extra)


def _check_permissions(
    client: MetaGraphClient,
    kind: str,
    secrets: tuple[str, ...],
    blocker: GraphProblem | None,
) -> dict[str, Any]:
    required = list(REQUIRED_PERMISSIONS[kind])
    if blocker is not None:
        return _skipped(blocker, secrets, required=required, granted=[], missing=required)
    try:
        payload = client.request(
            "GET",
            "me/permissions",
            permission=required[0] if required else "pages_show_list",
        )
    except GraphError as exc:
        return _failed(exc.problem, secrets, required=required, granted=[], missing=required)
    except ProviderUnavailable:
        return _failed(_provider_problem(), secrets, required=required, granted=[], missing=required)
    data = payload.get("data")
    rows = [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []
    granted = [
        str(row.get("permission") or "").strip()
        for row in rows
        if str(row.get("status") or "").lower() == "granted"
        and str(row.get("permission") or "").strip()
    ]
    missing = [name for name in required if name not in granted]
    if missing:
        problem = GraphProblem(
            kind="missing_permission",
            message="The access token is missing required permissions: " + ", ".join(missing) + ".",
            next_step=(
                "Grant " + ", ".join(missing) + " to the app/Page token in Meta, generate a new "
                "Page access token, then save and verify again."
            ),
        )
        return _step(
            "attention",
            False,
            detail=_clean(problem.message, secrets),
            next_step=_clean(problem.next_step, secrets),
            error=_problem_dict(problem, secrets),
            required=required,
            granted=granted,
            missing=missing,
        )
    return _step(
        "ok",
        True,
        detail=_clean(f"All required permissions are granted: {', '.join(required)}.", secrets),
        required=required,
        granted=granted,
        missing=[],
    )


def _parse_apps(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data")
    rows = [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []
    apps: list[dict[str, Any]] = []
    for row in rows:
        app_id = str(row.get("id") or "").strip()
        raw_fields = row.get("subscribed_fields")
        fields = (
            [str(item).strip() for item in raw_fields if isinstance(item, str) and item.strip()]
            if isinstance(raw_fields, list)
            else []
        )
        apps.append(
            {
                "id": app_id,
                "name": str(row.get("name") or "").strip(),
                "subscribed_fields": fields,
            }
        )
    return apps


def _read_apps(client: MetaGraphClient, asset_id: str) -> dict[str, Any]:
    try:
        return client.request(
            "GET",
            f"{asset_id}/subscribed_apps",
            params={"fields": "id,name,subscribed_fields"},
            permission="pages_manage_metadata",
        )
    except GraphError as exc:
        if exc.problem.kind != "invalid_parameter":
            raise
        return client.request(
            "GET",
            f"{asset_id}/subscribed_apps",
            permission="pages_manage_metadata",
        )


def _check_subscription(
    client: MetaGraphClient,
    kind: str,
    asset_id: str,
    app_id: str | None,
    *,
    subscribe: bool,
    secrets: tuple[str, ...],
    blocker: GraphProblem | None,
    page_id: str | None = None,
) -> dict[str, Any]:
    required = list(REQUIRED_SUBSCRIBED_FIELDS) if kind == "messenger" else ["messages"]
    target = page_id if kind == "instagram" and page_id else asset_id
    channel_label = "Instagram DM" if kind == "instagram" else "Messenger"
    required_text = ", ".join(required)
    if blocker is not None:
        return _skipped(
            blocker, secrets, apps=[], subscribed_fields=[], required_fields=required, fields_reported=False
        )
    try:
        if subscribe:
            client.request(
                "POST",
                f"{target}/subscribed_apps",
                params={"subscribed_fields": ",".join(required)},
                permission="pages_manage_metadata",
            )
        payload = _read_apps(client, target)
    except GraphError as exc:
        return _failed(
            exc.problem,
            secrets,
            apps=[],
            subscribed_fields=[],
            required_fields=required,
            fields_reported=False,
        )
    except ProviderUnavailable:
        return _failed(
            _provider_problem(),
            secrets,
            apps=[],
            subscribed_fields=[],
            required_fields=required,
            fields_reported=False,
        )
    apps = _parse_apps(payload)
    fields = sorted({name for app in apps for name in app["subscribed_fields"]})
    fields_reported = bool(fields)
    base_extra = {
        "apps": apps,
        "subscribed_fields": fields,
        "required_fields": required,
        "fields_reported": fields_reported,
    }
    if not apps:
        problem = GraphProblem(
            kind="subscription_missing",
            message=(
                f"Meta lists no app subscribed to this Page, so no {channel_label} events "
                "are delivered."
            ),
            next_step=(
                f"Subscribe the Page to the app with {required_text}, "
                "then run Verify connection again."
            ),
        )
        return _step(
            "attention",
            False,
            detail=_clean(problem.message, secrets),
            next_step=_clean(problem.next_step, secrets),
            error=_problem_dict(problem, secrets),
            **base_extra,
        )
    if app_id and app_id not in {app["id"] for app in apps}:
        problem = GraphProblem(
            kind="subscription_mismatch",
            message=(
                f"Meta lists app {apps[0]['id'] or apps[0]['name'] or 'unknown'} as subscribed, "
                f"not App ID {app_id}."
            ),
            next_step=(
                "Save the App ID that owns this Page access token, or subscribe this app "
                "in Meta App Dashboard, then verify again."
            ),
        )
        return _step(
            "attention",
            False,
            detail=_clean(problem.message, secrets),
            next_step=_clean(problem.next_step, secrets),
            error=_problem_dict(problem, secrets),
            **base_extra,
        )
    if fields_reported:
        missing = [name for name in required if name not in fields]
        if missing:
            problem = GraphProblem(
                kind="subscription_missing_fields",
                message="The Page subscription is missing required webhook fields: " + ", ".join(missing) + ".",
                next_step=f"Subscribe {required_text} for the Page, then verify again.",
            )
            return _step(
                "attention",
                False,
                detail=_clean(problem.message, secrets),
                next_step=_clean(problem.next_step, secrets),
                error=_problem_dict(problem, secrets),
                **base_extra,
            )
    if not fields_reported and not subscribe:
        problem = GraphProblem(
            kind="subscription_unconfirmed",
            message=(
                f"Meta lists {len(apps)} subscribed app(s) but did not report subscribed fields; "
                f"run Verify connection to subscribe {required_text}."
            ),
            next_step="Press Verify connection.",
        )
        return _step(
            "attention",
            False,
            detail=_clean(problem.message, secrets),
            next_step=_clean(problem.next_step, secrets),
            error=_problem_dict(problem, secrets),
            **base_extra,
        )
    detail = (
        f"Page subscribed for {', '.join(fields)}."
        if fields_reported
        else (
            "Meta accepted the Page subscription for "
            f"{', '.join(required)} and lists {len(apps)} subscribed app(s)."
        )
    )
    return _step("ok", True, detail=_clean(detail, secrets), **base_extra)


def verify_social_setup(
    channel: str,
    asset_id: str,
    token: str,
    *,
    page_id: str | None = None,
    app_id: str | None = None,
    verify_token: str | None = None,
    subscribe: bool = True,
    version: str | None = None,
    base_url: str | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run the live Graph checks and return one secret-free report."""
    kind = str(channel or "").strip().lower()
    if kind not in SOCIAL_CHANNELS:
        raise ValueError("invalid social channel")
    asset = str(asset_id or "").strip()
    if not _ASSET_RE.fullmatch(asset):
        raise ValueError("invalid asset_id")
    linked_page = None
    if kind == "instagram":
        linked_page = str(page_id or "").strip()
        if not _ASSET_RE.fullmatch(linked_page):
            raise ValueError("invalid page_id")
    client = MetaGraphClient(
        token,
        version=version,
        base_url=base_url,
        transport=transport,
        sleep=sleep,
    )
    secrets = tuple(
        dict.fromkeys(
            item.strip()
            for item in (token, verify_token)
            if isinstance(item, str) and item.strip()
        )
    )
    asset_step = _check_asset(
        client, asset, kind, secrets, page_id=linked_page
    )
    blocker = _blocking(asset_step)
    permissions = _check_permissions(client, kind, secrets, blocker)
    if blocker is None and permissions.get("state") == "failed":
        perm_error = permissions.get("error")
        if isinstance(perm_error, dict) and perm_error.get("kind") in (
            "token_expired",
            "invalid_token_format",
            "provider_unavailable",
        ):
            blocker = GraphProblem(
                kind=str(perm_error.get("kind")),
                message=str(perm_error.get("message") or ""),
                next_step=str(perm_error.get("next_step") or ""),
            )
    subscription = _check_subscription(
        client,
        kind,
        asset,
        app_id,
        subscribe=subscribe,
        secrets=secrets,
        blocker=blocker,
        page_id=linked_page,
    )
    steps = {"asset": asset_step, "permissions": permissions, "subscription": subscription}
    return {
        "ok": all(step["ok"] for step in steps.values()),
        "checked_at": _checked_at(now),
        "graph_version": client.version,
        "channel": kind,
        "asset_id": asset,
        "page_id": linked_page if kind == "instagram" else asset,
        "required_permissions": list(REQUIRED_PERMISSIONS[kind]),
        "required_subscribed_fields": list(
            REQUIRED_SUBSCRIBED_FIELDS if kind == "messenger" else ["messages"]
        ),
        **steps,
    }


__all__ = ["verify_social_setup"]

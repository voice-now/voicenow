"""Live Graph verification for manual Meta-social channels (Messenger & Instagram DM).

Checks the asset, token ownership, required permissions and webhook
subscription. The Page access token is only sent in the Authorization header
by :class:`src.meta_graph_setup.MetaGraphClient`; the ``debug_token`` fallback
uses Meta's documented ``input_token`` query parameter with the app-only
``app_id|app_secret`` Authorization header and never logs, stores or returns
that URL. Every returned detail passes through
:func:`src.provider_errors.sanitize_provider_error` with the token, app secret
and per-tenant verify token as exact secrets so they can never appear in a
report or error.
"""

from __future__ import annotations

import logging
import os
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
    GRAPH_TIMEOUT,
    GraphError,
    GraphProblem,
    MetaGraphClient,
    graph_base_url,
    problem_for_payload,
)
from src.providers.base import ProviderUnavailable
from src.provider_errors import sanitize_provider_error


def _silence_http_client_logs() -> None:
    """Keep ``debug_token`` query strings out of INFO-level HTTP logs.

    httpx logs full request URLs at INFO; ``debug_token`` carries the Page
    token as ``input_token`` and the app secret in the Authorization header.
    Uvicorn runs at INFO, so raise both HTTP client loggers to WARNING.
    """

    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


_silence_http_client_logs()

_ASSET_RE = re.compile(r"[0-9]{1,32}")
_PAGE_NODE_MODE = "page_node"
_FALLBACK_MODE = "fallback_granular_and_subscription"
_PAGES_READ_ENGAGEMENT = "pages_read_engagement"
_IG_SCOPED_PERMISSIONS = frozenset({"instagram_basic", "instagram_manage_messages"})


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


def _attention(problem: GraphProblem, secrets: tuple[str, ...], **extra: Any) -> dict[str, Any]:
    return _step(
        "attention",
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


def _is_pages_read_engagement(problem: GraphProblem) -> bool:
    """True only for Meta's HTTP 400 / code 100 pages_read_engagement refusal."""
    return (
        problem.graph_code == 100
        and problem.http_status == 400
        and _PAGES_READ_ENGAGEMENT in (problem.message or "").lower()
    )


def _is_page_token_permissions_unsupported(problem: GraphProblem) -> bool:
    """True for Meta's Page-token ``/me/permissions`` nonexisting-field error."""
    message = (problem.message or "").lower()
    return (
        problem.graph_code == 100
        and problem.http_status == 400
        and "nonexisting field" in message
        and "permissions" in message
    )


def _page_token_next_step(kind: str) -> str:
    if kind == "instagram":
        return (
            "Generate a new Page access token for the Facebook Page linked to this Instagram "
            "account in Meta App Dashboard → Messenger API Settings → Generate access tokens, "
            "then save it again in the wizard."
        )
    return (
        "Generate a new Page access token for this Page in Meta App Dashboard → Messenger API "
        "Settings → Generate access tokens, then save it again in the wizard."
    )


def _page_asset_next_step() -> str:
    return (
        "Check that the Page ID is the classic Graph Page ID (not the New Pages 615… profile "
        "ID) and generate a Page access token for this Page, then save and verify again."
    )


def _instagram_asset_next_step() -> str:
    return (
        "Check that the Instagram Professional Account ID is the Graph "
        "instagram_business_account.id (not the Meta Business Suite asset ID), link it to this "
        "Page, then save and verify again."
    )


def _parameter_next_step(kind: str) -> str:
    if kind == "instagram":
        return (
            "Check the linked Page ID (classic Graph Page ID, not the New Pages 615… profile "
            "ID) and the Instagram Professional Account ID (Graph instagram_business_account.id), "
            "then save and verify again."
        )
    return (
        "Check that the Page ID is the classic Graph Page ID (not the New Pages 615… profile "
        "ID) and matches this Page access token, then save and verify again."
    )


def _permission_next_step(kind: str) -> str:
    if kind == "instagram":
        return (
            "Grant the required Instagram and Page permissions to the Meta app, generate a new "
            "Page access token for this Page, then save and verify again."
        )
    return (
        "Grant the required Page permissions to the Meta app, generate a new Page access token "
        "for this Page, then save and verify again."
    )


def _debug_next_step() -> str:
    return (
        "Check META_APP_ID and META_APP_SECRET for the Meta app that issued this Page access "
        "token, run docker compose up -d to reload .env, then verify again."
    )


def _pages_read_engagement_problem(kind: str, page_id: str | None = None) -> GraphProblem:
    page_ref = f"Page {page_id}" if page_id else "the Facebook Page"
    if kind == "instagram":
        message = (
            f"Meta requires 'pages_read_engagement' to read {page_ref}. Instagram DM ownership "
            "cannot be proven without it, and the debug_token fallback needs META_APP_ID and "
            "META_APP_SECRET."
        )
    else:
        message = (
            f"Meta requires 'pages_read_engagement' to read {page_ref}. Messenger ownership "
            "cannot be proven without it, and the debug_token fallback needs META_APP_ID and "
            "META_APP_SECRET."
        )
    next_step = (
        "Grant pages_read_engagement to the app and regenerate the Page access token, or set "
        "META_APP_ID and META_APP_SECRET for the debug_token granular_scopes check, then verify "
        "again."
    )
    return GraphProblem(
        kind="pages_read_engagement_required",
        message=message,
        next_step=next_step,
        graph_code=100,
        http_status=400,
    )


_INVALID_SOCIAL_TOKEN_MESSAGE = (
    "Not a Meta Page access token. A Page access token starts with `EA` (such as `EAA` or "
    "`EAG`), is over 100 characters, and uses only letters, digits, `_` or `-`."
)


def _social_problem(problem: GraphProblem, kind: str) -> GraphProblem:
    """Replace WhatsApp-oriented Graph copy with channel-specific guidance."""
    if problem.graph_code == 100 and _PAGES_READ_ENGAGEMENT in (problem.message or "").lower():
        return _pages_read_engagement_problem(kind)
    if problem.kind == "invalid_token_format":
        return GraphProblem(
            kind="invalid_token_format",
            message=_INVALID_SOCIAL_TOKEN_MESSAGE,
            next_step=_page_token_next_step(kind),
            graph_code=problem.graph_code,
            http_status=problem.http_status,
        )
    if problem.kind == "token_expired":
        return GraphProblem(
            kind="token_expired",
            message="Your Page access token is invalid or expired.",
            next_step=_page_token_next_step(kind),
            graph_code=problem.graph_code,
            http_status=problem.http_status,
        )
    if problem.kind == "invalid_parameter":
        return GraphProblem(
            kind="invalid_parameter",
            message=problem.message,
            next_step=_parameter_next_step(kind),
            graph_code=problem.graph_code,
            http_status=problem.http_status,
        )
    if problem.kind == "missing_permission":
        return GraphProblem(
            kind="missing_permission",
            message=problem.message,
            next_step=_permission_next_step(kind),
            graph_code=problem.graph_code,
            http_status=problem.http_status,
        )
    return problem


def _debug_token_request(
    token: str,
    *,
    app_id: str,
    app_secret: str,
    base_url: str | None,
    version: str,
    transport: httpx.BaseTransport | None,
    secrets: tuple[str, ...],
) -> dict[str, Any]:
    base = (base_url or graph_base_url()).rstrip("/")
    _silence_http_client_logs()
    url = f"{base}/{version}/debug_token"
    headers = {
        "Authorization": f"Bearer {app_id}|{app_secret}",
        "Accept": "application/json",
    }
    try:
        with httpx.Client(timeout=GRAPH_TIMEOUT, transport=transport) as http:
            response = http.get(url, params={"input_token": token}, headers=headers)
    except httpx.HTTPError as exc:
        raise ProviderUnavailable("Meta Graph API unreachable") from exc
    status = response.status_code
    try:
        payload = response.json() if response.content else None
    except ValueError:
        payload = None
    if status >= 500:
        raise GraphError(
            GraphProblem(
                kind="provider_unavailable",
                message="Meta Graph API could not be reached.",
                next_step=(
                    "Check that this server can reach graph.facebook.com over HTTPS, then try again."
                ),
                http_status=status,
            )
        )
    if status >= 400:
        def redact(text: str) -> str:
            return _clean(text, (*secrets, app_secret, token))

        raise GraphError(
            problem_for_payload(
                payload,
                http_status=status,
                permission="pages_manage_metadata",
                redact=redact,
            )
        )
    if not isinstance(payload, dict):
        raise GraphError(
            GraphProblem(
                kind="debug_token_failed",
                message="Meta debug_token returned an unexpected response.",
                next_step=_debug_next_step(),
                http_status=status,
            )
        )
    return payload


def _debug_token_problem(problem: GraphProblem) -> GraphProblem:
    if problem.kind == "provider_unavailable":
        return problem
    detail = f"HTTP {problem.http_status}" if problem.http_status else "Graph error"
    if problem.graph_code is not None:
        detail += f", code {problem.graph_code}"
    return GraphProblem(
        kind="debug_token_failed",
        message=(
            "Meta debug_token could not validate the Page access token or app credentials "
            f"({detail}). Check META_APP_ID, META_APP_SECRET and the saved token."
        ),
        next_step=_debug_next_step(),
        graph_code=problem.graph_code,
        http_status=problem.http_status,
    )


def _fallback_extra(kind: str, asset_id: str, page_id: str | None) -> dict[str, Any]:
    if kind == "instagram":
        return {
            "asset_id": asset_id,
            "page_id": page_id or "",
            "name": None,
            "username": None,
            "linked_ig_id": None,
            "token_asset_id": None,
            "verification_mode": _FALLBACK_MODE,
            "pages_read_engagement_absent": True,
        }
    return {
        "asset_id": asset_id,
        "name": None,
        "token_asset_id": None,
        "verification_mode": _FALLBACK_MODE,
        "pages_read_engagement_absent": True,
    }


def _fallback_asset(
    client: MetaGraphClient,
    kind: str,
    asset_id: str,
    page_id: str | None,
    token: str,
    secrets: tuple[str, ...],
    *,
    app_id: str | None,
    base_url: str | None,
    transport: httpx.BaseTransport | None,
) -> dict[str, Any]:
    """Fail-closed proof via debug_token granular_scopes + permitted endpoints."""
    page = page_id if kind == "instagram" else asset_id
    ig_id = asset_id if kind == "instagram" else None
    extra = _fallback_extra(kind, asset_id, page_id)
    env_app_id = os.environ.get("META_APP_ID", "").strip()
    env_secret = os.environ.get("META_APP_SECRET", "").strip()
    if not env_app_id or not _ASSET_RE.fullmatch(env_app_id) or not env_secret:
        return _failed(_pages_read_engagement_problem(kind, page), secrets, **extra)
    saved_app = str(app_id or "").strip()
    if saved_app and saved_app != env_app_id:
        problem = GraphProblem(
            kind="app_mismatch",
            message=(
                f"The saved App ID {saved_app} does not match META_APP_ID {env_app_id}. "
                "The Page access token must belong to the same Meta app used for debug_token."
            ),
            next_step=_debug_next_step(),
        )
        return _attention(problem, secrets, **extra)
    try:
        payload = _debug_token_request(
            token,
            app_id=env_app_id,
            app_secret=env_secret,
            base_url=base_url,
            version=client.version,
            transport=transport,
            secrets=secrets,
        )
    except ProviderUnavailable:
        return _failed(_provider_problem(), secrets, **extra)
    except GraphError as exc:
        problem = (
            _provider_problem()
            if exc.problem.kind == "provider_unavailable"
            else _debug_token_problem(exc.problem)
        )
        return _failed(problem, secrets, **extra)
    data = payload.get("data")
    if not isinstance(data, Mapping):
        problem = GraphProblem(
            kind="debug_token_failed",
            message=(
                "Meta debug_token did not return token details. Check META_APP_ID and "
                "META_APP_SECRET, then verify again."
            ),
            next_step=_debug_next_step(),
        )
        return _attention(problem, secrets, **extra)
    if data.get("is_valid") is not True:
        problem = GraphProblem(
            kind="token_expired",
            message="Meta debug_token reports this Page access token is invalid or expired.",
            next_step=_page_token_next_step(kind),
        )
        return _attention(problem, secrets, **extra)
    token_type = str(data.get("type") or "").strip()
    if token_type != "PAGE":
        problem = GraphProblem(
            kind="wrong_asset",
            message=(
                f"Meta debug_token reports token type {token_type or 'unknown'}, not a PAGE "
                "access token. Use a Page access token for this Page."
            ),
            next_step=_page_token_next_step(kind),
        )
        return _attention(problem, secrets, **extra)
    token_app_id = str(data.get("app_id") or "").strip()
    if token_app_id != env_app_id or (saved_app and token_app_id != saved_app):
        problem = GraphProblem(
            kind="app_mismatch",
            message=(
                f"This Page access token belongs to Meta App {token_app_id or 'unknown'}, not "
                f"App {saved_app or env_app_id}. Use a token from the same Meta app."
            ),
            next_step=_debug_next_step(),
        )
        return _attention(problem, secrets, **extra)
    raw_scopes = data.get("scopes")
    scopes = (
        [str(item).strip() for item in raw_scopes if isinstance(item, str) and item.strip()]
        if isinstance(raw_scopes, list)
        else []
    )
    required = list(REQUIRED_PERMISSIONS[kind])
    missing = [name for name in required if name not in scopes]
    if missing:
        problem = GraphProblem(
            kind="missing_permission",
            message="The access token is missing required permissions: " + ", ".join(missing) + ".",
            next_step=_permission_next_step(kind),
        )
        return _attention(problem, secrets, **extra, token_scopes=scopes)
    raw_granular = data.get("granular_scopes")
    granular: dict[str, list[str]] = {}
    if isinstance(raw_granular, list):
        for row in raw_granular:
            if not isinstance(row, Mapping):
                continue
            scope = str(row.get("scope") or "").strip()
            targets = row.get("target_ids")
            ids = (
                [str(item).strip() for item in targets if str(item).strip()]
                if isinstance(targets, list)
                else []
            )
            if scope:
                granular.setdefault(scope, []).extend(ids)
    for permission in required:
        instagram_scoped = ig_id is not None and permission in _IG_SCOPED_PERMISSIONS
        expected = ig_id if instagram_scoped else page
        label = "Instagram account" if instagram_scoped else "Page"
        found = granular.get(permission, [])
        if not found:
            problem = GraphProblem(
                kind="instagram_mismatch" if instagram_scoped else "wrong_asset",
                message=(
                    f"Meta debug_token granular_scopes for {permission} has no target_ids, so "
                    f"ownership of {label} {expected} cannot be proven."
                ),
                next_step=(
                    _instagram_asset_next_step()
                    if instagram_scoped
                    else _page_asset_next_step()
                ),
            )
            return _attention(problem, secrets, **extra)
        if set(found) != {expected}:
            problem = GraphProblem(
                kind="instagram_mismatch" if instagram_scoped else "wrong_asset",
                message=(
                    f"Meta debug_token granular_scopes for {permission} targets "
                    f"{', '.join(found)}, not {label} {expected}."
                ),
                next_step=(
                    _instagram_asset_next_step()
                    if instagram_scoped
                    else _page_asset_next_step()
                ),
            )
            return _attention(problem, secrets, **extra)
    extra["token_asset_id"] = page
    extra["token_scopes"] = scopes
    username = None
    if kind == "instagram" and ig_id is not None:
        try:
            ig_payload = client.request(
                "GET",
                ig_id,
                params={"fields": "id,username"},
                permission="instagram_basic",
            )
        except GraphError as exc:
            return _failed(_social_problem(exc.problem, kind), secrets, **extra)
        except ProviderUnavailable:
            return _failed(_provider_problem(), secrets, **extra)
        returned_ig = str(ig_payload.get("id") or "").strip()
        if returned_ig != ig_id:
            problem = GraphProblem(
                kind="instagram_mismatch",
                message=(
                    f"Meta returned Instagram account {returned_ig or 'without an id'}, "
                    f"not {ig_id}."
                ),
                next_step=_instagram_asset_next_step(),
            )
            return _attention(problem, secrets, **extra)
        raw_username = str(ig_payload.get("username") or "").strip()
        username = (_clean(raw_username, secrets) or None) if raw_username else None
        extra["username"] = username
        extra["name"] = username
        extra["linked_ig_id"] = ig_id
    if kind == "instagram":
        label = f"@{username}" if username else f"Instagram account {ig_id}"
        detail = (
            f"Meta debug_token confirmed Page {page} and {label} ({ig_id}) are scoped to this "
            "Page access token; pages_read_engagement is not granted, so the Page link field "
            "was not read."
        )
    else:
        detail = (
            f"Meta debug_token confirmed this Page access token is scoped to Page {page} "
            "(granular_scopes match); pages_read_engagement is not granted, so the Page node "
            "was not read."
        )
    return _step("ok", True, detail=_clean(detail, secrets), **extra)


def _check_asset(
    client: MetaGraphClient,
    asset_id: str,
    kind: str,
    secrets: tuple[str, ...],
    *,
    page_id: str | None = None,
    token: str = "",
    app_id: str | None = None,
    base_url: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    if kind == "instagram":
        return _check_instagram_asset(
            client,
            asset_id,
            page_id or "",
            secrets,
            token=token,
            app_id=app_id,
            base_url=base_url,
            transport=transport,
        )
    label = "Page"
    extra: dict[str, Any] = {
        "asset_id": asset_id,
        "name": None,
        "token_asset_id": None,
        "verification_mode": _PAGE_NODE_MODE,
        "pages_read_engagement_absent": False,
    }
    try:
        payload = client.request(
            "GET",
            asset_id,
            params={"fields": "id,name"},
            permission="pages_show_list",
        )
    except GraphError as exc:
        if _is_pages_read_engagement(exc.problem):
            return _fallback_asset(
                client,
                kind,
                asset_id,
                None,
                token,
                secrets,
                app_id=app_id,
                base_url=base_url,
                transport=transport,
            )
        return _failed(_social_problem(exc.problem, kind), secrets, **extra)
    except ProviderUnavailable:
        return _failed(_provider_problem(), secrets, **extra)

    returned_id = str(payload.get("id") or "").strip()
    if returned_id != asset_id:
        raw_name = str(payload.get("name") or "").strip()
        name = (_clean(raw_name, secrets) or None) if raw_name else None
        problem = GraphProblem(
            kind="invalid_parameter",
            message=f"Meta returned {label} {returned_id or 'without an id'}, not {asset_id}.",
            next_step=_parameter_next_step(kind),
        )
        return _failed(problem, secrets, **{**extra, "name": name})
    try:
        me = client.request(
            "GET",
            "me",
            params={"fields": "id,name"},
            permission="pages_show_list",
        )
    except GraphError as exc:
        if _is_pages_read_engagement(exc.problem):
            return _fallback_asset(
                client,
                kind,
                asset_id,
                None,
                token,
                secrets,
                app_id=app_id,
                base_url=base_url,
                transport=transport,
            )
        return _failed(_social_problem(exc.problem, kind), secrets, **extra)
    except ProviderUnavailable:
        return _failed(_provider_problem(), secrets, **extra)

    token_id = str(me.get("id") or "").strip()
    raw_name = str(payload.get("name") or me.get("name") or "").strip()
    name = (_clean(raw_name, secrets) or None) if raw_name else None
    if token_id != asset_id:
        problem = GraphProblem(
            kind="wrong_asset",
            message=(
                f"The access token belongs to asset {token_id or 'unknown'}, not {label} {asset_id}. "
                "Use a Page access token for this Page."
            ),
            next_step=_page_token_next_step(kind),
        )
        return _attention(problem, secrets, **{**extra, "name": name, "token_asset_id": token_id})
    return _step(
        "ok",
        True,
        detail=_clean(f"Meta confirmed {label} {asset_id}" + (f" ({name})." if name else "."), secrets),
        **{**extra, "name": name, "token_asset_id": token_id},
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
    *,
    token: str = "",
    app_id: str | None = None,
    base_url: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    extra: dict[str, Any] = {
        "asset_id": ig_id,
        "page_id": page_id,
        "name": None,
        "username": None,
        "linked_ig_id": None,
        "token_asset_id": None,
        "verification_mode": _PAGE_NODE_MODE,
        "pages_read_engagement_absent": False,
    }
    try:
        page = client.request(
            "GET",
            page_id,
            params={"fields": "instagram_business_account{id,username}"},
            permission="instagram_basic",
        )
    except GraphError as exc:
        if _is_pages_read_engagement(exc.problem):
            return _fallback_asset(
                client,
                "instagram",
                ig_id,
                page_id,
                token,
                secrets,
                app_id=app_id,
                base_url=base_url,
                transport=transport,
            )
        return _failed(_social_problem(exc.problem, "instagram"), secrets, **extra)
    except ProviderUnavailable:
        return _failed(_provider_problem(), secrets, **extra)

    returned_id = str(page.get("id") or "").strip()
    if returned_id != page_id:
        problem = GraphProblem(
            kind="invalid_parameter",
            message=f"Meta returned Page {returned_id or 'without an id'}, not {page_id}.",
            next_step=_parameter_next_step("instagram"),
        )
        return _failed(problem, secrets, **extra)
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
        return _attention(problem, secrets, **extra)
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
        return _attention(problem, secrets, **extra)
    try:
        me = client.request(
            "GET",
            "me",
            params={"fields": "id,name"},
            permission="pages_show_list",
        )
    except GraphError as exc:
        if _is_pages_read_engagement(exc.problem):
            return _fallback_asset(
                client,
                "instagram",
                ig_id,
                page_id,
                token,
                secrets,
                app_id=app_id,
                base_url=base_url,
                transport=transport,
            )
        return _failed(_social_problem(exc.problem, "instagram"), secrets, **extra)
    except ProviderUnavailable:
        return _failed(_provider_problem(), secrets, **extra)
    token_id = str(me.get("id") or "").strip()
    extra["token_asset_id"] = token_id
    if token_id != page_id:
        problem = GraphProblem(
            kind="wrong_asset",
            message=(
                f"The access token belongs to asset {token_id or 'unknown'}, not Page {page_id}. "
                "Use a Page access token for the Facebook Page linked to this Instagram account."
            ),
            next_step=_page_token_next_step("instagram"),
        )
        return _attention(problem, secrets, **extra)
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
    *,
    granted_override: list[str] | None = None,
    token: str = "",
    app_id: str | None = None,
    base_url: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    required = list(REQUIRED_PERMISSIONS[kind])
    if blocker is not None:
        return _skipped(blocker, secrets, required=required, granted=[], missing=required)
    if granted_override is not None:
        granted = list(
            dict.fromkeys(
                item for item in granted_override if isinstance(item, str) and item.strip()
            )
        )
        missing = [name for name in required if name not in granted]
        if missing:
            problem = GraphProblem(
                kind="missing_permission",
                message=(
                    "The access token is missing required permissions: " + ", ".join(missing) + "."
                ),
                next_step=_permission_next_step(kind),
            )
            return _attention(
                problem,
                secrets,
                required=required,
                granted=granted,
                missing=missing,
                granted_source="debug_token",
            )
        return _step(
            "ok",
            True,
            detail=_clean(
                f"All required permissions are granted: {', '.join(required)} "
                "(confirmed by debug_token scopes).",
                secrets,
            ),
            required=required,
            granted=granted,
            missing=[],
            granted_source="debug_token",
        )
    try:
        payload = client.request(
            "GET",
            "me/permissions",
            permission=required[0] if required else "pages_show_list",
        )
    except GraphError as exc:
        if _is_page_token_permissions_unsupported(exc.problem):
            return _permissions_from_debug_token(
                client,
                kind,
                secrets,
                token=token,
                app_id=app_id,
                base_url=base_url,
                transport=transport,
            )
        return _failed(
            _social_problem(exc.problem, kind),
            secrets,
            required=required,
            granted=[],
            missing=required,
        )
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
            next_step=_permission_next_step(kind),
        )
        return _attention(
            problem,
            secrets,
            required=required,
            granted=granted,
            missing=missing,
            granted_source="me_permissions",
        )
    return _step(
        "ok",
        True,
        detail=_clean(f"All required permissions are granted: {', '.join(required)}.", secrets),
        required=required,
        granted=granted,
        missing=[],
        granted_source="me_permissions",
    )


def _permissions_from_debug_token(
    client: MetaGraphClient,
    kind: str,
    secrets: tuple[str, ...],
    *,
    token: str,
    app_id: str | None,
    base_url: str | None,
    transport: httpx.BaseTransport | None,
) -> dict[str, Any]:
    """Confirm scopes via app-authenticated ``debug_token`` on a Page token.

    Meta rejects ``GET /me/permissions`` with code 100 "Tried accessing
    nonexisting field (permissions)" when the caller is a Page token, because
    ``/me`` resolves to the Page, not a User. Reuse ``_debug_token_request``
    and fail closed unless the token is a valid PAGE token for the configured
    app with every required scope granted.
    """

    required = list(REQUIRED_PERMISSIONS[kind])
    extra: dict[str, Any] = {
        "required": required,
        "granted": [],
        "missing": required,
    }
    env_app_id = os.environ.get("META_APP_ID", "").strip()
    env_secret = os.environ.get("META_APP_SECRET", "").strip()
    if not env_app_id or not _ASSET_RE.fullmatch(env_app_id) or not env_secret:
        problem = GraphProblem(
            kind="permissions_unverified",
            message=(
                "Meta rejects GET /me/permissions for a Page access token, and "
                "META_APP_ID/META_APP_SECRET are not configured to confirm permissions "
                "through debug_token."
            ),
            next_step=_debug_next_step(),
            graph_code=100,
            http_status=400,
        )
        return _failed(problem, secrets, **extra)
    saved_app = str(app_id or "").strip()
    if saved_app and saved_app != env_app_id:
        problem = GraphProblem(
            kind="app_mismatch",
            message=(
                f"The saved App ID {saved_app} does not match META_APP_ID {env_app_id}. "
                "The Page access token must belong to the same Meta app used for debug_token."
            ),
            next_step=_debug_next_step(),
        )
        return _attention(problem, secrets, **extra)
    try:
        payload = _debug_token_request(
            token,
            app_id=env_app_id,
            app_secret=env_secret,
            base_url=base_url,
            version=client.version,
            transport=transport,
            secrets=secrets,
        )
    except ProviderUnavailable:
        return _failed(_provider_problem(), secrets, **extra)
    except GraphError as exc:
        problem = (
            _provider_problem()
            if exc.problem.kind == "provider_unavailable"
            else _debug_token_problem(exc.problem)
        )
        return _failed(problem, secrets, **extra)
    data = payload.get("data")
    if not isinstance(data, Mapping):
        problem = GraphProblem(
            kind="debug_token_failed",
            message=(
                "Meta debug_token did not return token details. Check META_APP_ID and "
                "META_APP_SECRET, then verify again."
            ),
            next_step=_debug_next_step(),
        )
        return _attention(problem, secrets, **extra)
    if data.get("is_valid") is not True:
        problem = GraphProblem(
            kind="token_expired",
            message="Meta debug_token reports this Page access token is invalid or expired.",
            next_step=_page_token_next_step(kind),
        )
        return _attention(problem, secrets, **extra)
    token_type = str(data.get("type") or "").strip()
    if token_type != "PAGE":
        problem = GraphProblem(
            kind="wrong_asset",
            message=(
                f"Meta debug_token reports token type {token_type or 'unknown'}, not a PAGE "
                "access token. Use a Page access token for this Page."
            ),
            next_step=_page_token_next_step(kind),
        )
        return _attention(problem, secrets, **extra)
    token_app_id = str(data.get("app_id") or "").strip()
    if token_app_id != env_app_id or (saved_app and token_app_id != saved_app):
        problem = GraphProblem(
            kind="app_mismatch",
            message=(
                f"This Page access token belongs to Meta App {token_app_id or 'unknown'}, not "
                f"App {saved_app or env_app_id}. Use a token from the same Meta app."
            ),
            next_step=_debug_next_step(),
        )
        return _attention(problem, secrets, **extra)
    raw_scopes = data.get("scopes")
    scopes = (
        [str(item).strip() for item in raw_scopes if isinstance(item, str) and item.strip()]
        if isinstance(raw_scopes, list)
        else []
    )
    missing = [name for name in required if name not in scopes]
    extra = {
        **extra,
        "granted": scopes,
        "missing": missing,
        "granted_source": "debug_token",
    }
    if missing:
        problem = GraphProblem(
            kind="missing_permission",
            message="The access token is missing required permissions: " + ", ".join(missing) + ".",
            next_step=_permission_next_step(kind),
        )
        return _attention(problem, secrets, **extra)
    return _step(
        "ok",
        True,
        detail=_clean(
            f"All required permissions are granted: {', '.join(required)} "
            "(confirmed by debug_token scopes).",
            secrets,
        ),
        **extra,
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
    required = list(REQUIRED_SUBSCRIBED_FIELDS)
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
            _social_problem(exc.problem, kind),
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
            for item in (token, verify_token, os.environ.get("META_APP_SECRET", ""))
            if isinstance(item, str) and item.strip()
        )
    )
    asset_step = _check_asset(
        client,
        asset,
        kind,
        secrets,
        page_id=linked_page,
        token=token,
        app_id=app_id,
        base_url=base_url,
        transport=transport,
    )
    blocker = _blocking(asset_step)
    verification_mode = str(asset_step.get("verification_mode") or _PAGE_NODE_MODE)
    pages_read_engagement_absent = bool(asset_step.get("pages_read_engagement_absent", False))
    granted_override = None
    if asset_step.get("ok") and verification_mode == _FALLBACK_MODE:
        raw_scopes = asset_step.get("token_scopes")
        granted_override = (
            [str(item) for item in raw_scopes if isinstance(item, str)]
            if isinstance(raw_scopes, list)
            else []
        )
    permissions = _check_permissions(
        client,
        kind,
        secrets,
        blocker,
        granted_override=granted_override,
        token=token,
        app_id=app_id,
        base_url=base_url,
        transport=transport,
    )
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
        "verification_mode": verification_mode,
        "pages_read_engagement_absent": pages_read_engagement_absent,
        "required_permissions": list(REQUIRED_PERMISSIONS[kind]),
        "required_subscribed_fields": list(REQUIRED_SUBSCRIBED_FIELDS),
        **steps,
    }


__all__ = ["verify_social_setup"]

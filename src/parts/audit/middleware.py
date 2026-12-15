"""Audit — ASGI tee, event derivation and the middleware entry points.

Part of the :mod:`src.audit` split; the facade re-exports every name here.
"""
from __future__ import annotations

import json
import os
import sys

from fastapi import Request

from src.parts.audit.catalog import ROUTES, Rule
from src.parts.audit.writer import (
    _CAP,
    _KEY,
    _MODE_ACTIONS,
    _MUTATING,
    _REF,
    _insert,
    _resolve_identity,
    _scalar,
    _uuid,
    record,
)


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

def _json(raw: bytes):
    if not raw or len(raw) > _CAP:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def _target(spec: str | None, params: dict, resp) -> str | None:
    if not spec:
        return None
    kind, _, ref = spec.partition(":")
    if ref.startswith("@"):
        value = resp.get(ref[1:]) if isinstance(resp, dict) else None
    else:
        value = params.get(ref.strip("{}"))
    value = str(value) if isinstance(value, (str, int)) and not isinstance(value, bool) else ""
    return f"{kind}:{value}" if _REF.fullmatch(value) else None


def _detail(rule: Rule, req, resp, extra) -> dict:
    out: dict = {}
    for field in rule.fields:
        if field == "*":
            if isinstance(req, dict):
                out["fields"] = sorted(k for k in req if isinstance(k, str) and _KEY.fullmatch(k))[:12]
            continue
        source, key = (resp, field[1:]) if field.startswith("@") else (req, field)
        value = _scalar(source.get(key)) if isinstance(source, dict) else None
        if value is not None:
            out[key] = value
    if isinstance(extra, dict):  # request.state.audit_detail from the handler
        for key, value in list(extra.items())[:8]:
            value = _scalar(value)
            if isinstance(key, str) and _KEY.fullmatch(key) and value is not None:
                out[key] = value
    return out


def _event(method: str, path: str, status: int, params: dict, req_raw: bytes, resp_raw: bytes, extra):
    """(action, category, target, detail) for a successful request, or None."""
    rule = ROUTES.get((method, path))
    if rule is None or (rule.created_only and status != 201):
        return None
    req, resp = _json(req_raw), _json(resp_raw)
    if isinstance(resp, dict) and (resp.get("duplicate") is True or resp.get("dry_run") is True):
        return None  # an idempotent replay or a dry run changed nothing
    detail = _detail(rule, req, resp, extra)
    action = rule.action
    if action == "inbox.mode":
        action = _MODE_ACTIONS.get(detail.pop("mode", None), action)
    return action, rule.category, _target(rule.target, params, resp), detail


def _record_request(method, path, status, params, req_raw, resp_raw, claims, token, extra, staff_actor=None) -> None:
    event = _event(method, path, status, params, req_raw, resp_raw, extra)
    if event is None:
        return
    if claims is None:
        from src.auth import verify_jwt

        try:
            claims = verify_jwt(token)
        except Exception:
            print(f"[audit] not recorded {event[0]}: session could not be verified", file=sys.stderr)
            return
    if staff_actor is not None and isinstance(claims, dict) and _uuid(claims.get("sub")) == staff_actor.user_id:
        _insert(staff_actor.tenant_id, staff_actor.user_id, None, *event, staff=True)
        return
    who = _resolve_identity(claims)
    if who is None:
        print(f"[audit] not recorded {event[0]}: no business in the session", file=sys.stderr)
        return
    record(*who, *event)


def _is_json(headers) -> bool:
    for name, value in headers or ():
        if name == b"content-type":
            return value.split(b";")[0].strip().lower() == b"application/json"
    return False


def _is_private_body_path(path: str | None) -> bool:
    """Routes whose request body must never be teed into an audit candidate.

    Every ``/api/model/*`` request can carry an API key and (for the custom
    "Other" destinations) a private endpoint URL, so the whole prefix is
    private: no model route may ever fall back to the generic JSON tee. The
    provider signup/registration bodies carry credentials too.
    """
    text = str(path or "")
    return text in (
        "/api/integrations/meta/signup/finish",
        "/api/integrations/meta/signup/register",
        "/api/integrations/automation-webhook",
    ) or text.startswith("/api/model/")


class AuditMiddleware:
    """Pure ASGI: tees at most _CAP bytes of JSON in/out and records after the response is sent."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        # Tenant containers hold no DB credentials (LF-001); the host records for them.
        if (scope["type"] != "http" or scope["method"] not in _MUTATING
                or os.environ.get("VN_TENANT_RUNTIME", "") == "1"):
            await self.app(scope, receive, send)
            return
        req_buf, resp_buf = bytearray(), bytearray()
        status = 0
        private_body = _is_private_body_path(scope.get("path"))
        tee_request = not private_body and _is_json(scope.get("headers"))

        async def tee_receive():
            message = await receive()
            if tee_request and message["type"] == "http.request" and len(req_buf) <= _CAP:
                req_buf.extend(message.get("body", b"")[: _CAP + 1 - len(req_buf)])
            return message

        async def tee_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body" and len(resp_buf) <= _CAP:
                resp_buf.extend(message.get("body", b"")[: _CAP + 1 - len(resp_buf)])
            await send(message)

        await self.app(scope, tee_receive, tee_send)
        if 0 < status < 400:
            try:
                self._enqueue(scope, status, bytes(req_buf), bytes(resp_buf))
            except Exception as e:  # the response is already out
                print(f"[audit] not queued: {type(e).__name__}", file=sys.stderr)

    @staticmethod
    def _enqueue(scope, status: int, req_raw: bytes, resp_raw: bytes) -> None:
        path = getattr(scope.get("route"), "path", None)
        if (scope["method"], path) not in ROUTES:
            return
        state = scope.get("state")
        state = state if isinstance(state, dict) else {}
        claims = state.get("jwt_claims")
        token = None
        if not isinstance(claims, dict):
            claims = None
            if path.startswith("/control/v1/"):
                from src.auth import get_bearer_token

                token = get_bearer_token(Request(scope))
            if not token:
                return
        staff_actor = state.get("team_actor")
        args = (scope["method"], path, status, dict(scope.get("path_params") or {}),
                req_raw, resp_raw, claims, token, state.get("audit_detail"))
        from src.audit import _submit  # late-bound: ``tests/conftest.py`` patches it on the facade

        if getattr(staff_actor, "role", None) == "staff":
            _submit(_record_request, *args, staff_actor)
        else:
            _submit(_record_request, *args)


def install(app) -> None:
    """Add the audit middleware; call after the JWT middleware so it wraps it."""
    app.add_middleware(AuditMiddleware)

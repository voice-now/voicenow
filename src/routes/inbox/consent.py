"""Inbox routes — consent notice, acceptance and revocation.

Imported by :mod:`src.unified_server_inbox_routes`; see the package docstring of
:mod:`src.routes.inbox` for the split layout.
"""
from __future__ import annotations

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, StrictBool

import src.unified_server_inbox_routes as _facade  # late-bound patch seam
from src.control_plane import ai_inbox_consent

from src.routes.inbox.common import _consent_activation, router


# ---------------------------------------------------------------------------
# Consent (dipakai onboarding; tetap dipertahankan)
# ---------------------------------------------------------------------------


class ConsentAcceptance(BaseModel):
    # Optional compatibility field. Authorization always comes from the session;
    # the value is ignored so a client cannot point consent at another tenant.
    tenant_id: str | None = Field(default=None, max_length=36)
    expected_revision: str = Field(min_length=1, max_length=19)
    version: str = Field(min_length=1, max_length=120)
    displayed_text: str = Field(min_length=1, max_length=20000)
    explicit_opt_in: StrictBool
    locale: str = Field(default="en", pattern="^(id|en)$")


class ConsentRevocation(BaseModel):
    tenant_id: str | None = Field(default=None, max_length=36)
    expected_revision: str = Field(min_length=1, max_length=19)


@router.get("/consent")
def consent_notice(request: Request, locale: str = "en"):
    owner = _facade._owner(request)
    tenant = _facade._tenant(request)
    try:
        notice = ai_inbox_consent._current_notice(locale=locale)
        accepted, revision = ai_inbox_consent.snapshot(tenant_id=tenant, owner_id=owner)
    except ai_inbox_consent.ConsentUnavailable as exc:
        raise HTTPException(status_code=503, detail="consent unavailable") from exc
    return {
        "tenant_id": tenant,
        "revision": revision,
        "version": notice.version,
        "text": notice.text,
        "locale": notice.locale,
        "accepted": accepted,
        "activation_allowed": _consent_activation(tenant, owner),
    }


@router.post("/consent")
def accept_consent(request: Request, body: ConsentAcceptance):
    owner = _facade._owner(request)
    tenant = _facade._tenant(request)
    try:
        receipt = ai_inbox_consent.compare_write(
            tenant_id=tenant,
            owner_id=owner,
            expected_revision=body.expected_revision,
            action="accept",
            version=body.version,
            displayed_text=body.displayed_text,
            explicit_opt_in=body.explicit_opt_in,
            locale=body.locale,
        )
    except ai_inbox_consent.ConsentConflict as exc:
        raise HTTPException(status_code=409, detail="consent changed") from exc
    except ai_inbox_consent.ConsentUnavailable as exc:
        raise HTTPException(status_code=503, detail="consent could not be recorded") from exc
    return {"receipt": receipt, "activation_allowed": _consent_activation(tenant, owner)}


@router.post("/consent/revoke")
def revoke_consent(request: Request, body: ConsentRevocation):
    owner = _facade._owner(request)
    tenant = _facade._tenant(request)
    try:
        receipt = ai_inbox_consent.compare_write(
            tenant_id=tenant, owner_id=owner, expected_revision=body.expected_revision, action="revoke"
        )
    except ai_inbox_consent.ConsentConflict as exc:
        raise HTTPException(status_code=409, detail="consent changed") from exc
    except ai_inbox_consent.ConsentUnavailable as exc:
        raise HTTPException(status_code=503, detail="revocation could not be recorded") from exc
    return {"receipt": receipt, "activation_allowed": False}


@router.get("/consent/revocation-state")
def revocation_state(request: Request):
    owner = _facade._owner(request)
    tenant = _facade._tenant(request)
    try:
        revision = ai_inbox_consent.revocation_revision(tenant_id=tenant, owner_id=owner)
    except ai_inbox_consent.ConsentUnavailable as exc:
        raise HTTPException(status_code=503, detail="revocation state unavailable") from exc
    return {"tenant_id": tenant, "revision": revision}

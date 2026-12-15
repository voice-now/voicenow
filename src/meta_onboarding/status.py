"""Reading and resetting the stored wizard position.

`state` is what the API reports (stage, missing steps, expiry, public URL,
masked ids); `status` is the compact D10 card; `reset`, `skip` and `disconnect`
are the three ways a person can undo or step away from the wizard.

Nothing here calls Meta or returns a secret.
"""

from __future__ import annotations

import logging
from typing import Any

from src import install, meta_channel
from src.meta_onboarding import state as state_mod
from src.meta_onboarding import store
from src.meta_onboarding import verify as verify_mod
from src.meta_onboarding import webhook as webhook_mod
from src.meta_onboarding.errors import ServiceError, problem

log = logging.getLogger(__name__)


def state(tenant_id: str) -> dict[str, Any]:
    """Stage, what is missing, token expiry, public URL and masked ids."""
    current = state_mod.load(tenant_id)
    binding = store.binding_for(tenant_id) or {}
    credentials = store.credentials(tenant_id) or {}
    payload = dict(current.payload)
    base = str(payload.get("public_url") or verify_mod.public_base_url())
    return {
        "ok": True,
        **current.public(),
        "public_url": {
            "ok": bool(payload.get("public_url_ok")),
            "url": base,
            "callback_url": webhook_mod.callback_url(base) if base else "",
            "reason": payload.get("public_url_reason") or ("ok" if payload.get("public_url_ok") else "unchecked"),
        },
        "app_id": state_mod.mask_id(credentials.get("app_id")),
        "waba_id": state_mod.mask_id(binding.get("waba_id")),
        "phone_number_id": state_mod.mask_id(binding.get("phone_number_id")),
        "display_phone_number": payload.get("display_phone_number") or "",
        "discovery_path": payload.get("discovery_path"),
        "token_expiry": store.token_expiry(current),
        "public_url_ok": bool(payload.get("public_url_ok")),
        "verify_token": store.verify_token_for(tenant_id) if credentials else None,
        "proof": store.inbound_progress(tenant_id),
        "number_registered": bool(payload.get("number_registered")),
    }


def status(tenant_id: str) -> dict[str, Any]:
    """The D10 status card: connected, not connected, or token expiring."""
    current = state_mod.load(tenant_id)
    expiry = store.token_expiry(current)
    binding = store.binding_for(tenant_id)
    # A binding created before this wizard (or kept after a reset) is already
    # live, so the card must say Connected for it too. Inside the wizard the
    # card only says Connected once the number step is done and the binding has
    # passed (or came from) Meta verification. A newly saved BYO binding stays
    # pending until Verify connection succeeds.
    bound = bool(binding and binding.get("phone_number_id"))
    try:
        verified = bool(meta_channel.public_status(tenant_id).get("verified"))
    except Exception:  # noqa: BLE001 — a status card failure must not 500
        verified = False
    connected = bound and verified and (current.at_least("number_ready") or current.stage == "idle")
    if not connected:
        label = "not_connected"
    elif expiry.get("state") in ("expiring", "expired"):
        label = "token_expiring"
    else:
        label = "connected"
    return {
        "ok": True,
        "state": label,
        "connected": connected,
        "stage": current.stage,
        "expires_at": expiry.get("expires_at"),
        "hours_remaining": expiry.get("hours_remaining"),
        "never_expires": bool(expiry.get("never_expires")),
        "public_url_ok": bool(current.payload.get("public_url_ok")),
        "waba_id": state_mod.mask_id((binding or {}).get("waba_id")),
        "phone_number_id": state_mod.mask_id((binding or {}).get("phone_number_id")),
        "number_registered": bool(current.payload.get("number_registered")),
        "skips": current.skips,
    }


def reset(tenant_id: str) -> dict[str, Any]:
    """Back to idle. The token, the binding and the audit trail stay."""
    current = state_mod.reset(tenant_id)
    if current.stage != "idle":
        raise problem("reset_failed", "The wizard could not be reset.", "Try again.", status=503)
    return {"ok": True, **current.public()}


def skip(tenant_id: str, scope: str) -> dict[str, Any]:
    """Record a D2/D5 skip and keep the progress already made."""
    scope = str(scope or "").strip()
    if scope not in state_mod.SKIP_FLAGS:
        raise problem(
            "invalid_skip",
            f"Unknown skip: {scope or 'none'}.",
            "Use whatsapp or public_url.",
        )
    current = state_mod.skip(tenant_id, scope)
    log.info("meta onboarding skip tenant=%s scope=%s stage=%s", state_mod.mask_id(tenant_id), scope, current.stage)
    return {"ok": True, **current.public()}


def disconnect(tenant_id: str) -> dict[str, Any]:
    """Remove the stored credentials and binding without touching history."""
    tid = meta_channel.tenant_uuid(tenant_id)
    store.query(f"delete from public.meta_onboarding_secrets where tenant_id='{tid}'")
    try:
        store.query(f"delete from public.meta_channels where tenant_id='{tid}'")
    except ServiceError:
        pass
    state_mod.reset(tenant_id)
    state_mod.record_event(tid, "idle", "disconnect")
    return {"ok": True, **state_mod.load(tid).public()}


def install_facts() -> dict[str, Any]:
    """Non-secret install facts for the first-run banner (D1)."""
    try:
        snapshot = install.install_state()
    except install.InstallError:
        return {"claimed": True, "available": False}
    return {
        "claimed": snapshot.claimed,
        "business_name": snapshot.business_name,
        "signup_open": snapshot.signup_open,
    }




__all__ = [
    "disconnect",
    "install_facts",
    "reset",
    "skip",
    "state",
    "status",
]

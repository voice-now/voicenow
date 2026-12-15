"""The wizard steps, in order.

Each function returns the current truth and is safe to run twice. The HTTP
routes and the CLI both call :mod:`src.meta_onboarding.service`, which re-exports
these functions.

No secret leaves this module: the access token only reaches Meta in an
`Authorization` header, the App secret stays encrypted, and the PIN goes in the
registration request body and nowhere else.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from src import meta_channel
from src.meta_graph_setup import GraphError, GraphProblem, MetaGraphClient
from src.meta_onboarding import state as state_mod
from src.meta_onboarding.status import state as wizard_state
from src.meta_onboarding import store
from src.meta_onboarding import discover as discover_mod
from src.meta_onboarding import subscribe as subscribe_mod
from src.meta_onboarding import verify as verify_mod
from src.meta_onboarding import webhook as webhook_mod
from src.meta_onboarding.errors import ServiceError, map_error, problem
from src.providers.base import ProviderUnavailable

log = logging.getLogger(__name__)

REGISTER_PATH = "register"
REGISTER_PRODUCT = "whatsapp"



def transport() -> httpx.BaseTransport | None:
    return None


def graph_client(token: str) -> MetaGraphClient:
    return MetaGraphClient(token, transport=transport())


# ---------------------------------------------------------------------------


def save_secrets(tenant_id: str, app_id: Any, app_secret: Any, token: Any) -> dict[str, Any]:
    """Validate shape, prove the token with Meta, then store it encrypted."""
    current = state_mod.load(tenant_id)
    if current.at_least("waba_resolved"):
        # A saved binding already holds a working token. Saying so is honest and
        # avoids overwriting a channel that is receiving messages.
        return {**wizard_state(tenant_id), "reused": True}

    try:
        credentials = verify_mod.validate_credentials(app_id, app_secret, token)
    except verify_mod.InvalidCredential as exc:
        raise ServiceError(
            GraphProblem(
                kind="invalid_shape",
                message=exc.message,
                next_step="Correct this field, then save again.",
            ),
            status_code=422,
        ) from exc

    client = graph_client(credentials.token)
    try:
        profile = verify_mod.me_profile(client)
        info = verify_mod.debug_token(
            credentials.app_id,
            credentials.app_secret,
            credentials.token,
            transport=transport(),
        )
    except (GraphError, ProviderUnavailable, httpx.HTTPError) as exc:
        raise map_error(exc, client) from exc

    state_mod.advance(tenant_id, "secrets_saved", payload={"app_id": credentials.app_id})
    store.write_credentials(
        tenant_id,
        app_id=credentials.app_id,
        app_secret_encrypted=meta_channel.encrypt_secret(credentials.app_secret),
        app_secret_updated_at=store.NOW,
    )
    store.write_credentials(
        tenant_id,
        access_token_encrypted=meta_channel.encrypt_secret(credentials.token),
        token_updated_at=store.NOW,
    )
    store.register_handshake_token(tenant_id, store.verify_token_for(tenant_id))

    expiry = info.expiry()
    saved = state_mod.advance(
        tenant_id,
        "token_verified",
        payload={
            "token_expiry": expiry,
            "token_scopes": list(info.scopes),
            "meta_user": profile.get("name") or "",
            "app_id": credentials.app_id,
        },
    )
    return {
        "ok": True,
        **saved.public(),
        "app_id": state_mod.mask_id(credentials.app_id),
        "token_expiry": expiry,
        "warning": expiry if expiry.get("state") == "expiring" else None,
    }


def discover(tenant_id: str, *, phone_number_id: str | None = None) -> dict[str, Any]:
    """Run the four discovery paths and store the one that worked."""
    current = state_mod.load(tenant_id)
    if not current.at_least("token_verified"):
        raise problem(
            "wrong_stage",
            "Save the App ID, App secret and token first.",
            "Save the three values, then find the account.",
        )
    token = store.token_for(tenant_id)
    try:
        found = discover_mod.discover(graph_client(token), phone_number_id=phone_number_id)
    except discover_mod.DiscoveryBlocked as exc:
        raise map_error(exc) from exc
    payload = {
        "discovery_path": found.path_used,
        "candidates": [candidate.public() for candidate in found.candidates],
        "manual_required": found.manual_required,
    }
    saved = state_mod.save(tenant_id, payload=payload)
    return {
        "ok": True,
        **saved.public(),
        **found.public(),
        "manual_hint": (
            "Open WhatsApp Manager, copy the WhatsApp Business Account ID, then paste it here."
            if found.manual_required
            else None
        ),
    }


def bind(tenant_id: str, waba_id: Any, phone_number_id: Any) -> dict[str, Any]:
    """Check the number belongs to the account, then save the binding."""
    current = state_mod.load(tenant_id)
    if not current.at_least("token_verified"):
        raise problem(
            "wrong_stage",
            "Save the App ID, App secret and token first.",
            "Save the three values, then choose the account.",
        )
    waba = numeric(waba_id, "waba_id")
    phone = numeric(phone_number_id, "phone_number_id")
    binding = store.binding_for(tenant_id)
    if (
        current.at_least("waba_resolved")
        and binding
        and str(binding.get("waba_id") or "") == waba
        and str(binding.get("phone_number_id") or "") == phone
    ):
        # Same account and number: report the stored truth, do not write again.
        return {
            "ok": True,
            **current.public(),
            "reused": True,
            "waba_id": state_mod.mask_id(waba),
            "phone_number_id": state_mod.mask_id(phone),
        }
    token = store.token_for(tenant_id)
    client = graph_client(token)
    try:
        payload = client.request(
            "GET",
            f"{waba}/phone_numbers",
            params={"fields": "id,display_phone_number,verified_name,status", "limit": "50"},
        )
    except (GraphError, ProviderUnavailable) as exc:
        raise map_error(exc, client) from exc
    rows = payload.get("data") if isinstance(payload, dict) else None
    listed = next(
        (row for row in (rows or []) if isinstance(row, dict) and str(row.get("id") or "") == phone),
        None,
    )
    if listed is None:
        raise problem(
            "phone_not_on_waba",
            f"Phone Number ID {state_mod.mask_id(phone)} is not part of this account.",
            "Compare the WABA ID and Phone Number ID with WhatsApp Manager, then choose again.",
        )

    credentials = store.credentials(tenant_id) or {}
    try:
        meta_channel.save_byo_binding(
            tenant_id,
            app_id=str(credentials.get("app_id") or ""),
            waba_id=waba,
            phone_number_id=phone,
            access_token=token,
            verify_token=store.verify_token_for(tenant_id),
        )
        # The bind step just checked this phone under the saved token via Graph;
        # the binding is verified even though save_byo_binding starts pending so
        # the self-hosted wizard's explicit Verify check can promote it later.
        meta_channel.mark_binding_verified(tenant_id, verified=True)
    except Exception as exc:  # noqa: BLE001 - HTTPException carries the safe sentence
        status = getattr(exc, "status_code", None)
        detail = getattr(exc, "detail", None) or "The binding could not be saved."
        raise problem(
            "binding_failed",
            str(detail),
            "Check the account and number in WhatsApp Manager, then choose again.",
            status=int(status) if isinstance(status, int) else 409,
        ) from exc

    # The token now lives in meta_channels.encrypted_token; the sibling copy is
    # no longer needed.
    store.query(
        "update public.meta_onboarding_secrets set access_token_encrypted=null, "
        f"updated_at=now() where tenant_id='{meta_channel.tenant_uuid(tenant_id)}'"
    )
    saved = state_mod.advance(
        tenant_id,
        "waba_resolved",
        payload={
            "waba_id": waba,
            "phone_number_id": phone,
            "display_phone_number": str(listed.get("display_phone_number") or ""),
            "discovery_path": current.payload.get("discovery_path") or discover_mod.PATH_MANUAL,
        },
    )
    return {
        "ok": True,
        **saved.public(),
        "waba_id": state_mod.mask_id(waba),
        "phone_number_id": state_mod.mask_id(phone),
        "display_phone_number": str(listed.get("display_phone_number") or ""),
    }


def link(tenant_id: str) -> dict[str, Any]:
    """Subscribe this app to the account, then read the edge back."""
    current = state_mod.load(tenant_id)
    if not current.at_least("waba_resolved"):
        raise problem("wrong_stage", "Choose the account and number first.", "Choose the account, then link it.")
    binding = store.binding_for(tenant_id)
    if not binding:
        raise problem("missing_binding", "No WhatsApp binding is saved yet.", "Choose the account and number first.")
    try:
        result = subscribe_mod.link(graph_client(store.token_for(tenant_id)), str(binding.get("waba_id") or ""), str(binding.get("app_id") or ""))
    except (GraphError, ProviderUnavailable) as exc:
        raise map_error(exc) from exc
    if result.problem is not None:
        raise ServiceError(result.problem, status_code=409 if result.problem.kind == "wrong_app" else 422)
    if result.pending:
        raise problem(
            "link_pending",
            "Meta accepted the link but does not list this app yet.",
            "Wait a few seconds and press Link again.",
        )
    saved = state_mod.advance(tenant_id, "app_linked", payload={"linked_apps": [app.public() for app in result.apps]})
    return {"ok": True, **saved.public(), **result.public()}


def register_webhook(tenant_id: str) -> dict[str, Any]:
    """Prove the public URL answers our handshake, then register and verify."""
    current = state_mod.load(tenant_id)
    if not current.at_least("app_linked"):
        raise problem("wrong_stage", "Link the app to the account first.", "Link the app, then register the webhook.")
    if current.at_least("webhook_registered"):
        # Already registered: report the stored truth instead of writing again.
        return {
            "ok": True,
            **current.public(),
            "reused": True,
            "callback_url": current.payload.get("callback_url") or webhook_mod.callback_url(verify_mod.public_base_url()),
            "fields": list(current.payload.get("webhook_fields") or []),
        }
    base = verify_mod.public_base_url()
    token = store.verify_token_for(tenant_id)
    probe = verify_mod.probe_handshake(base, token, transport=transport())
    report = verify_mod.public_report(probe, base)
    if not probe.ok:
        state_mod.save(tenant_id, payload={"public_url_ok": False, "public_url_reason": probe.reason})
        return {"ok": False, **state_mod.load(tenant_id).public(), "public_url": report}

    credentials = store.credentials(tenant_id) or {}
    app_id = str(credentials.get("app_id") or current.payload.get("app_id") or "")
    callback = probe.callback_url or webhook_mod.callback_url(base)
    try:
        result = webhook_mod.register(
            graph_client(store.token_for(tenant_id)),
            app_id,
            callback=callback,
            verify_token=token,
        )
    except (GraphError, ProviderUnavailable) as exc:
        raise map_error(exc) from exc
    if result.problem is not None:
        raise ServiceError(result.problem, status_code=409)
    if result.pending:
        raise problem(
            "webhook_pending",
            "Meta accepted the webhook but does not list it yet.",
            "Wait a few seconds and press the button again.",
        )
    saved = state_mod.advance(
        tenant_id,
        "webhook_registered",
        payload={
            "public_url_ok": True,
            "public_url": base,
            "callback_url": callback,
            "webhook_fields": list(result.fields),
        },
    )
    return {"ok": True, **saved.public(), **result.public(), "public_url": report}


def register_number(tenant_id: str, pin: Any) -> dict[str, Any]:
    """Register the number once with a 6-digit PIN. The PIN is never stored."""
    current = state_mod.load(tenant_id)
    if not current.at_least("webhook_registered"):
        raise problem(
            "wrong_stage",
            "Register the webhook first.",
            "Finish the webhook step, then register the number.",
        )
    if current.payload.get("number_registered"):
        return {**wizard_state(tenant_id), "reused": True, "number_registered": True}
    code = str(pin or "").strip()
    if not (len(code) == 6 and code.isdigit()):
        raise problem(
            "invalid_pin",
            "The PIN must be six digits.",
            "Enter the six-digit PIN you chose when the number was created, then try again.",
        )
    binding = store.binding_for(tenant_id) or {}
    phone = str(binding.get("phone_number_id") or "")
    try:
        # The PIN goes in the JSON body, never the URL, so it cannot leak
        # through a proxy log or a request trace.
        graph_client(store.token_for(tenant_id)).request(
            "POST",
            f"{phone}/{REGISTER_PATH}",
            json_body={"messaging_product": REGISTER_PRODUCT, "pin": code},
        )
    except GraphError as exc:
        if _already_registered(exc.problem):
            pass
        else:
            raise map_error(exc) from exc
    except ProviderUnavailable as exc:
        raise map_error(exc) from exc
    saved = state_mod.advance(tenant_id, "number_ready", payload={"number_registered": True})
    return {"ok": True, **saved.public(), "number_registered": True}


def _already_registered(problem: GraphProblem) -> bool:
    text = (problem.message or "").lower()
    return problem.kind == "invalid_parameter" and "already registered" in text


def prove_inbound(tenant_id: str) -> dict[str, Any]:
    """D7: received and replied are read from our own inbox, never assumed."""
    current = state_mod.load(tenant_id)
    progress = store.inbound_progress(tenant_id)
    if progress["received"] and current.at_least("number_ready") and not current.at_least("inbound_proven"):
        try:
            current = state_mod.advance(tenant_id, "inbound_proven", payload={"proven_at": now()})
        except state_mod.StateError:
            current = state_mod.load(tenant_id)
    return {"ok": True, **current.public(), "proof": progress}


def numeric(value: Any, field_name: str) -> str:
    text = str(value or "").strip()
    if not text.isdigit() or len(text) > 32:
        raise problem(
            "invalid_id",
            f"The {field_name.replace('_', ' ')} must be all digits.",
            "Copy it again from WhatsApp Manager.",
        )
    return text


def now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


__all__ = [
    "bind",
    "discover",
    "link",
    "prove_inbound",
    "register_number",
    "register_webhook",
    "save_secrets",
]

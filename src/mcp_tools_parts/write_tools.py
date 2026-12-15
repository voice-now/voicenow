"""MCP write tools: WhatsApp binding, token link and flow publish.

Imported by :mod:`src.mcp_tools`; see the package docstring of
:mod:`src.mcp_tools_parts` for the split layout.
"""
from __future__ import annotations

import json
from typing import Any

import src.mcp_tools as _facade  # late-bound patch seam
from src import meta_channel, whatsapp_token_links
from src.mcp_tools_parts.context import Refusal, _guarded, _json, current_call, log, mcp
from src.mcp_tools_parts.data import _stored_token


# ---------------------------------------------------------------------------
# Write tools
# ---------------------------------------------------------------------------


@mcp.tool(
    name="voicenow_bind_whatsapp",
    description=(
        "Bind a WhatsApp Business Account and phone number to VoiceNow. Takes the "
        "public Meta ids only (app_id, waba_id, phone_number_id). If no WhatsApp "
        "access token is stored yet, the tool refuses and returns a one-time "
        "dashboard link the user opens to paste the token themselves. Requires "
        "the channels:write scope."
    ),
    structured_output=False,
)
@_guarded("voicenow_bind_whatsapp", "channels:write")
def bind_whatsapp(
    app_id: str,
    waba_id: str,
    phone_number_id: str,
) -> str:
    call = current_call()
    tenant = call.identity.tenant_id
    for value, field in (
        (app_id, "app_id"),
        (waba_id, "waba_id"),
        (phone_number_id, "phone_number_id"),
    ):
        text = str(value or "").strip()
        if not text.isdigit() or len(text) > 32:
            raise Refusal(
                f"The {field} must be the numeric Meta id. Read it from Meta's phone "
                "number list (phone_number_id) and the WABA list (waba_id), then retry."
            )
    token = _stored_token(tenant)
    if token is None:
        secret, _row = whatsapp_token_links.create(
            tenant,
            app_id=app_id,
            waba_id=waba_id,
            phone_number_id=phone_number_id,
            token_id=call.identity.token_id,
        )
        url = whatsapp_token_links.link_url(call.origin, secret)
        raise Refusal(
            "No WhatsApp access token is stored for this business yet, and it must "
            "never be sent through this chat. Open this one-time link in the "
            f"dashboard while signed in and paste the System User access token: {url} "
            "The link is single use and expires in "
            f"{whatsapp_token_links.ttl_minutes()} minutes. Then call "
            "voicenow_bind_whatsapp again with the same ids."
        )
    # Keep the verify token the manual wizard may have stored: this call only
    # rebinds ids and must not wipe non-secret configuration.
    try:
        existing = meta_channel.byo_metadata(tenant) or {}
    except Exception:  # noqa: BLE001 - losing the optional metadata must not block binding
        existing = {}
    status = meta_channel.save_byo_binding(
        tenant,
        app_id=str(app_id),
        waba_id=str(waba_id),
        phone_number_id=str(phone_number_id),
        access_token=token,
        verify_token=existing.get("verify_token"),
    )
    whatsapp_token_links.consume_pending(tenant)
    verified = bool(status.get("verified"))
    provider_ready = verified and bool(status.get("credentials_ready"))
    return _json(
        {
            "bound": bool(status.get("connected")),
            "verified": verified,
            "channel": "whatsapp",
            "phone_number_id": status.get("phone_number_id"),
            "waba_id": status.get("waba_id"),
            "mode": status.get("mode"),
            "provider_ready": provider_ready,
            "readiness": status.get("readiness")
            or ("ready" if provider_ready else "verification_required" if status.get("connected") else "channel_unbound"),
            "next": "Ask the owner to open Meta Setup and press Verify connection. "
            "Then call voicenow_channel_status to confirm readiness, and "
            "voicenow_publish_flow if the agent flow is ready.",
        }
    )


@mcp.tool(
    name="voicenow_token_link",
    description=(
        "Create a single-use, short-lived dashboard link where the user pastes "
        "the WhatsApp access token themselves. The token is never returned to, or "
        "accepted from, the agent. Requires the channels:write scope."
    ),
    structured_output=False,
)
@_guarded("voicenow_token_link", "channels:write")
def token_link() -> str:
    call = current_call()
    secret, row = whatsapp_token_links.create(
        call.identity.tenant_id,
        token_id=call.identity.token_id,
    )
    url = whatsapp_token_links.link_url(call.origin, secret)
    return _json(
        {
            "url": url,
            "expires_at": row.get("expires_at"),
            "single_use": True,
            "instructions": (
                "Open this link in the dashboard while signed in and paste the "
                "WhatsApp System User access token there. Never paste it into this "
                "chat. After saving, call voicenow_bind_whatsapp with app_id, "
                "waba_id and phone_number_id."
            ),
        }
    )


@mcp.tool(
    name="voicenow_publish_flow",
    description=(
        "Publish the current agent flow draft for this business and return the "
        "resulting prompt length. Nothing else is returned. Requires the "
        "flows:publish scope."
    ),
    structured_output=False,
)
@_guarded("voicenow_publish_flow", "flows:publish")
def publish_flow() -> str:
    tenant = current_call().identity.tenant_id
    row = _facade._tenant_row(tenant)
    if row is None:
        raise Refusal("This business could not be read, so there is nothing to publish.")
    draft = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
    workflow = row.get("workflow_config") if isinstance(row.get("workflow_config"), dict) else {}
    if not draft:
        raise Refusal(
            "There is no agent flow draft to publish yet. Build or save the flow in "
            "Agent Studio first, then call voicenow_publish_flow again."
        )
    locale = str(draft.get("language") or "en")
    try:
        prompt = _facade.build_tenant_system_prompt(
            draft,
            str(row.get("name") or ""),
            workflow,
            vertical=str(row.get("vertical") or "") or None,
            locale=locale,
        )
    except Exception as exc:  # noqa: BLE001 - a broken draft must not half-publish
        log.warning("[mcp] publish render failed: %s", type(exc).__name__)
        raise Refusal(
            "The agent flow draft could not be rendered, so nothing was published. "
            "Open Agent Studio and fix the flow, then retry."
        ) from None
    published_at = _facade._promote_draft(tenant)
    if published_at is None:
        raise Refusal(
            "The draft was not published: the business is not allowed to publish "
            "right now (it may be suspended or still need the consent step). Finish "
            "onboarding in the dashboard, then retry."
        )
    return _json(
        {
            "published": True,
            "published_at": published_at,
            "prompt_characters": len(prompt),
        }
    )


@mcp.tool(
    name="voicenow_set_lead_tag",
    description=(
        "Attach a Sales Lite qualification tag (hot, warm, not_interested, "
        "qualified) to one conversation, with optional JSON evidence such as "
        "the goal or message volume. An empty lead_tag clears the tag. Requires "
        "the channels:write scope."
    ),
    structured_output=False,
)
@_guarded("voicenow_set_lead_tag", "channels:write")
def set_lead_tag(
    conversation_id: str = "",
    lead_tag: str = "",
    channel: str = "",
    context: str = "",
) -> str:
    from src import inbox_wa, lead_triage

    tenant = current_call().identity.tenant_id
    conversation = str(conversation_id or "").strip()
    if not conversation:
        raise Refusal("conversation_id is required.")
    try:
        normalized = lead_triage.normalize_lead_tag(lead_tag)
    except ValueError:
        raise Refusal(
            "lead_tag must be hot, warm, not_interested, qualified or empty to clear it."
        ) from None
    evidence: dict[str, Any] = {}
    supplied = str(context or "").strip()
    if supplied:
        try:
            parsed = json.loads(supplied)
        except ValueError:
            raise Refusal("context must be a JSON object, for example {\"goal\": \"book visits\"}.") from None
        if not isinstance(parsed, dict):
            raise Refusal("context must be a JSON object, not a list or a scalar.")
        evidence = parsed
    try:
        row = inbox_wa.set_lead_tag(
            tenant,
            conversation,
            normalized,
            context=evidence,
            channel=(channel or "").strip() or None,
        )
    except inbox_wa.InboxStoreUnavailable:
        raise Refusal("The Inbox store is unavailable right now; try again shortly.") from None
    except inbox_wa.InboxError as exc:
        raise Refusal(f"The conversation could not be tagged: {exc}.") from exc
    if row is None:
        raise Refusal("The conversation does not exist for this business.")
    return _json(
        {
            "conversation_id": row.get("conversation_id"),
            "channel": row.get("channel"),
            "lead_tag": row.get("lead_tag"),
            "lead_context": row.get("lead_context") or {},
        }
    )

"""Shared Meta-social helpers for manual Messenger and Instagram DM.

Messenger and Instagram DM use the same Meta webhook signature, message
deduplication, staff-echo suppression, 24-hour messaging window and Send API
shape. Keeping that logic here means each adapter only declares its channel,
asset id and permissions instead of copying protocol code.

Nothing in this module logs or returns an access token. Error text that leaves
the adapter passes through :func:`src.provider_errors.sanitize_provider_error`
with the token supplied as an exact secret.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from src.channels.base import (
    ChannelAdapter,
    ChannelSendResult,
    InboundParse,
    dedupe_events,
    header_value,
)
from src.contracts.d24 import (
    CHANNEL_CAPABILITIES,
    ChannelCapability,
    ChannelInboundEvent,
    ChannelKind,
)
from src.meta_graph_setup.config import graph_base_url, graph_version
from src.provider_errors import MAX_PROVIDER_ERROR_CHARS, sanitize_provider_error

SOCIAL_CHANNELS: tuple[str, ...] = ("messenger", "instagram")
OBJECT_FOR_CHANNEL: dict[str, str] = {"messenger": "page", "instagram": "instagram"}
#
# Minimum permissions and Page webhook fields the manual setup checks. The
# Instagram entries are the Page-linked Instagram Messaging requirements.
REQUIRED_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "messenger": ("pages_show_list", "pages_manage_metadata", "pages_messaging"),
    "instagram": (
        "instagram_basic",
        "instagram_manage_messages",
        "pages_show_list",
        "pages_manage_metadata",
    ),
}
# Page-object subscription fields shared by Messenger and Instagram DM. The
# Instagram app-level ``instagram`` object still subscribes to ``messages``;
# keeping ``messaging_postbacks`` on the Page avoids a later Instagram verify
# replacing the Messenger subscription on a shared Page.
REQUIRED_SUBSCRIBED_FIELDS: tuple[str, ...] = ("messages", "messaging_postbacks")

SERVICE_WINDOW = timedelta(hours=24)
# Messenger text messages are capped at 2,000 characters by the Send API.
MAX_TEXT_CHARS = 2000
DEFAULT_GRAPH_VERSION = "v21.0"

_ASSET_RE = re.compile(r"[0-9]{1,32}")
_PEER_RE = re.compile(r"[A-Za-z0-9._-]{1,128}")
_SIGNATURE_RE = re.compile(r"[0-9a-f]{64}")
_WINDOW_SUBCODES = frozenset({2018278})
_WINDOW_PHRASES = (
    "outside of allowed window",
    "outside the allowed window",
    "outside of the allowed window",
    "outside 24 hour",
    "24-hour window",
    "24 hour window",
)


# ---------------------------------------------------------------------------
# Identity normalization
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SocialIdentity:
    """Conversation identity for a Meta-social asset.

    Messenger uses ``asset_id=page_id`` and ``peer_id=psid``; Instagram DM will
    use ``asset_id=ig_user_id`` and ``peer_id=igsid``. ``conversation_id`` is
    asset-scoped so two pages/accounts on one install never share a thread.
    """

    channel: str
    asset_id: str
    peer_id: str

    @property
    def conversation_id(self) -> str:
        return f"{self.channel}:{self.asset_id}:{self.peer_id}"

    def as_dict(self) -> dict[str, str]:
        return {
            "channel": self.channel,
            "asset_id": self.asset_id,
            "peer_id": self.peer_id,
        }


def normalize_identity(
    channel: str, asset_id: Any, peer_id: Any
) -> SocialIdentity | None:
    """Validate ``(channel, asset_id, peer_id)`` and return the normalized tuple."""
    kind = str(channel or "").strip().lower()
    asset = str(asset_id or "").strip()
    peer = str(peer_id or "").strip()
    if kind not in SOCIAL_CHANNELS:
        return None
    if not _ASSET_RE.fullmatch(asset) or not _PEER_RE.fullmatch(peer):
        return None
    return SocialIdentity(channel=kind, asset_id=asset, peer_id=peer)


def conversation_id(channel: str, asset_id: Any, peer_id: Any) -> str:
    identity = normalize_identity(channel, asset_id, peer_id)
    if identity is None:
        raise ValueError("invalid social conversation identity")
    return identity.conversation_id


def parse_conversation_id(channel: str, value: Any) -> tuple[str | None, str | None]:
    """Return ``(asset_id, peer_id)`` from a normalized or bare peer value."""
    kind = str(channel or "").strip().lower()
    raw = str(value or "").strip()
    if kind not in SOCIAL_CHANNELS or not raw:
        return None, None
    parts = raw.split(":")
    if len(parts) == 3 and parts[0] == kind:
        identity = normalize_identity(kind, parts[1], parts[2])
        return (identity.asset_id, identity.peer_id) if identity else (None, None)
    if ":" in raw:
        return None, None
    if not _PEER_RE.fullmatch(raw):
        return None, None
    return None, raw


# ---------------------------------------------------------------------------
# 24-hour messaging window
# ---------------------------------------------------------------------------


def service_window_open(last_inbound_at: datetime | None, *, now: datetime | None = None) -> bool:
    """True only while the customer's last message is inside the 24-hour window."""
    if last_inbound_at is None:
        return False
    current = now or datetime.now(timezone.utc)
    if last_inbound_at.tzinfo is None:
        last_inbound_at = last_inbound_at.replace(tzinfo=timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return (current - last_inbound_at) <= SERVICE_WINDOW


def window_expires_at(last_inbound_at: datetime | None) -> datetime | None:
    if last_inbound_at is None:
        return None
    if last_inbound_at.tzinfo is None:
        last_inbound_at = last_inbound_at.replace(tzinfo=timezone.utc)
    return last_inbound_at + SERVICE_WINDOW


def _window_closed_detail(channel: str) -> str:
    label = "Messenger" if channel == "messenger" else "Instagram DM"
    return (
        f"{label} 24-hour messaging window is closed: a standard reply cannot be sent "
        "outside it (no message tag or policy bypass)"
    )


# ---------------------------------------------------------------------------
# Signature verification
# ---------------------------------------------------------------------------


def meta_signature(secret: str, raw_body: bytes) -> str:
    return "sha256=" + hmac.new(
        str(secret or "").encode("utf-8"), bytes(raw_body), hashlib.sha256
    ).hexdigest()


def verify_meta_signature(
    headers: Mapping[str, str],
    raw_body: bytes,
    *,
    secret: str | None = None,
) -> bool:
    """Verify Meta's ``X-Hub-Signature-256`` HMAC-SHA256 over the raw body.

    Fail closed: missing secret, missing/malformed header, or non-bytes body
    returns ``False``. Comparison is constant-time.
    """
    app_secret = (
        str(secret).strip()
        if secret is not None
        else os.environ.get("META_APP_SECRET", "").strip()
    )
    signature = header_value(headers, "X-Hub-Signature-256").strip()
    if not app_secret or not signature or not isinstance(raw_body, (bytes, bytearray)):
        return False
    if len(signature) != 71 or not signature.startswith("sha256="):
        return False
    if not _SIGNATURE_RE.fullmatch(signature[7:]):
        return False
    expected = meta_signature(app_secret, bytes(raw_body))
    return hmac.compare_digest(signature.encode("utf-8"), expected.encode("utf-8"))


# ---------------------------------------------------------------------------
# Inbound parse (shared by Messenger and Instagram DM)
# ---------------------------------------------------------------------------


def _text(value: Any, limit: int = 256) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned[:limit] if cleaned else None


def _asset_id(value: Any) -> str | None:
    text = str(value or "").strip()
    return text if _ASSET_RE.fullmatch(text) else None


def _peer_id(value: Any) -> str | None:
    text = str(value or "").strip()
    return text if _PEER_RE.fullmatch(text) else None


def _occurred_at(value: Any) -> datetime:
    try:
        stamp = int(str(value))
    except (TypeError, ValueError):
        return datetime.now(timezone.utc)
    if stamp <= 0:
        return datetime.now(timezone.utc)
    # Page webhooks use milliseconds; tolerate seconds from fixtures.
    seconds = stamp / 1000.0 if stamp >= 100_000_000_000 else float(stamp)
    if seconds > datetime.now(timezone.utc).timestamp() + 300:
        return datetime.now(timezone.utc)
    return datetime.fromtimestamp(seconds, tz=timezone.utc)


def is_echo_message(
    message: Mapping[str, Any],
    *,
    sender_id: str | None,
    asset_id: str | None,
) -> bool:
    """True for app/page echoes (``is_echo``) and Page-sent messages."""
    if message.get("is_echo") is True:
        return True
    return bool(sender_id and asset_id and sender_id == asset_id)


def _echo_event_id(channel: str, asset_id: str, peer_id: str, mid: str | None, timestamp: Any) -> str:
    if mid:
        return f"{asset_id}:echo:{mid}"
    seed = f"{channel}:{asset_id}:{peer_id}:{timestamp or ''}"
    return f"{asset_id}:echo:" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:40]


def _unsupported_key(item: Mapping[str, Any]) -> str:
    for name in ("postback", "delivery", "read", "reaction", "optin", "referral"):
        if isinstance(item.get(name), Mapping):
            return name
    return "unknown"


def parse_webhook(
    payload: Mapping[str, Any],
    *,
    channel: str,
    tenant_id: str,
) -> InboundParse:
    """Normalize a Meta-social webhook payload into typed inbound events.

    Text messages become ``kind="message"`` events whose ``event_id`` is the
    platform ``mid``. Staff echoes become ``kind="unknown"`` events so the
    runtime records them without ever entering the AI reply path. Unsupported
    shapes are reported and never raise.
    """
    kind = str(channel or "").strip().lower()
    if kind not in SOCIAL_CHANNELS:
        return InboundParse(unsupported=("channel:unknown",))
    expected_object = OBJECT_FOR_CHANNEL[kind]
    if not isinstance(payload, Mapping):
        return InboundParse(unsupported=("payload:not_object",))
    if payload.get("object") != expected_object:
        return InboundParse(unsupported=(f"object:{payload.get('object')}",))
    entries = payload.get("entry")
    if not isinstance(entries, list):
        return InboundParse(unsupported=("entry:not_list",))

    events: list[ChannelInboundEvent] = []
    unsupported: list[str] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            unsupported.append("entry:not_object")
            continue
        entry_asset = _asset_id(entry.get("id"))
        if not entry_asset:
            unsupported.append("entry:invalid_asset_id")
            continue
        items = entry.get("messaging")
        if items is None:
            unsupported.append("entry:missing_messaging")
            continue
        if not isinstance(items, list):
            unsupported.append("entry:messaging_not_list")
            continue
        for item in items:
            if not isinstance(item, Mapping):
                unsupported.append("messaging:not_object")
                continue
            sender = item.get("sender") if isinstance(item.get("sender"), Mapping) else {}
            recipient = (
                item.get("recipient") if isinstance(item.get("recipient"), Mapping) else {}
            )
            sender_id = _peer_id(sender.get("id")) if sender else None
            recipient_id = _peer_id(recipient.get("id")) if recipient else None
            asset_id = entry_asset or _asset_id(recipient_id)
            if not asset_id:
                unsupported.append("messaging:invalid_asset_id")
                continue
            timestamp = item.get("timestamp")
            occurred = _occurred_at(timestamp)
            message = item.get("message")
            if not isinstance(message, Mapping):
                unsupported.append(f"messaging:{_unsupported_key(item)}")
                continue
            mid = _text(message.get("mid"), 256)
            if is_echo_message(message, sender_id=sender_id, asset_id=asset_id):
                peer_id = recipient_id if sender_id == asset_id else sender_id
                identity = normalize_identity(kind, asset_id, peer_id)
                if identity is None:
                    unsupported.append("echo:invalid_identity")
                    continue
                events.append(
                    ChannelInboundEvent(
                        channel=kind,  # type: ignore[arg-type]
                        tenant_id=tenant_id,
                        event_id=_echo_event_id(kind, asset_id, peer_id or "", mid, timestamp),
                        kind="unknown",
                        sender=identity.peer_id,
                        recipient=asset_id,
                        occurred_at=occurred,
                        text="echo",
                        provider_thread_id=identity.peer_id,
                        raw={
                            "echo": True,
                            "staff_echo": sender_id == asset_id,
                            "provider_event_id": mid,
                            "identity": identity.as_dict(),
                            "asset_id": asset_id,
                            "peer_id": identity.peer_id,
                        },
                    )
                )
                continue
            identity = normalize_identity(kind, asset_id, sender_id)
            if identity is None:
                unsupported.append("message:invalid_identity")
                continue
            body = message.get("text")
            if not isinstance(body, str) or not body.strip():
                if message.get("attachments"):
                    unsupported.append("message:attachment_not_supported")
                else:
                    unsupported.append("message:non_text")
                continue
            if not mid:
                unsupported.append("message:missing_mid")
                continue
            events.append(
                    ChannelInboundEvent(
                        channel=kind,  # type: ignore[arg-type]
                        tenant_id=tenant_id,
                        # Asset-scoped so the same platform mid on another Page/
                        # Instagram asset never collides in adapter/Inbox dedupe.
                        event_id=f"{asset_id}:{mid}",
                        kind="message",
                    sender=identity.peer_id,
                    recipient=asset_id,
                    occurred_at=occurred,
                    text=body.strip()[:MAX_TEXT_CHARS],
                    provider_thread_id=identity.peer_id,
                    raw={
                        "type": "text",
                        "message_type": "text",
                        "mid": mid,
                        "provider_message_id": mid,
                        "asset_id": asset_id,
                        "peer_id": identity.peer_id,
                        "identity": identity.as_dict(),
                    },
                )
            )
    return InboundParse(
        events=tuple(dedupe_events(events)),
        unsupported=tuple(unsupported),
        contacts=(),
        provider={"channel": kind, "object": expected_object},
    )


# ---------------------------------------------------------------------------
# Egress (shared Send API shape)
# ---------------------------------------------------------------------------


def _asset_of_binding(binding: Mapping[str, Any], channel: str) -> str | None:
    # Instagram bindings store the linked Facebook Page ID in page_id and the
    # Instagram Professional Account ID in external_id/asset_id. Never pick the
    # Page ID as the Instagram send asset.
    keys = (
        ("ig_id", "instagram_user_id", "ig_user_id", "asset_id", "external_id")
        if channel == "instagram"
        else ("page_id", "asset_id", "external_id", "platform_id")
    )
    for key in keys:
        candidate = _asset_id(binding.get(key))
        if candidate:
            return candidate
    return None


def _post_json(
    url: str, token: str, payload: Mapping[str, Any], *, timeout: float = 7.0
) -> tuple[int, dict[str, Any]]:
    """POST Graph API. Network seam — unit tests patch this function."""
    import httpx

    response = httpx.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json=dict(payload),
        timeout=timeout,
        follow_redirects=False,
    )
    try:
        body = response.json() if response.content else {}
    except ValueError:
        body = {}
    return response.status_code, body if isinstance(body, dict) else {}


def _graph_error(body: Mapping[str, Any]) -> tuple[str | None, str | None, str]:
    error = body.get("error") if isinstance(body, Mapping) else None
    if not isinstance(error, Mapping):
        return None, None, ""
    code = str(error.get("code")) if error.get("code") is not None else None
    subcode = (
        str(error.get("error_subcode"))
        if error.get("error_subcode") is not None
        else None
    )
    message = _text(error.get("message"), 1000) or ""
    return code, subcode, message


def _normalize_subcode(value: str | None) -> int | None:
    """Normalize a Graph error subcode that may arrive as str or int."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def _is_window_error(code: str | None, subcode: str | None, message: str) -> bool:
    if _normalize_subcode(subcode) in _WINDOW_SUBCODES:
        return True
    lowered = message.lower()
    return any(phrase in lowered for phrase in _WINDOW_PHRASES)


def _resolve_token(
    channel: str, binding: Mapping[str, Any], asset_id: str
) -> str:
    token = binding.get("access_token")
    if isinstance(token, str) and token.strip():
        return token.strip()
    tenant = binding.get("tenant_id")
    if not isinstance(tenant, str) or not tenant.strip():
        raise LookupError("credentials_missing")
    from src import meta_social_channel

    bound_asset, decrypted = meta_social_channel.channel_credentials(tenant, channel)
    if bound_asset != asset_id:
        raise LookupError("credentials_binding_changed")
    if not decrypted:
        raise LookupError("credentials_missing")
    return decrypted


def _binding_secrets(
    kind: str, binding: Mapping[str, Any], token: str
) -> tuple[str, ...]:
    """Exact secret values to scrub from provider errors.

    The access token, the binding's stored per-tenant verify token (not only
    the env fallback), and -- when the binding omitted it -- the stored
    tenant webhook token are all supplied to the sanitizer.
    """
    values: list[str] = []
    if isinstance(token, str) and token.strip():
        values.append(token.strip())
    verify = binding.get("verify_token")
    if isinstance(verify, str) and verify.strip():
        values.append(verify.strip())
    if not (isinstance(verify, str) and verify.strip()):
        tenant = binding.get("tenant_id")
        if isinstance(tenant, str) and tenant.strip():
            try:
                from src import meta_social_channel

                stored = meta_social_channel.stored_verify_token(tenant, kind)
            except Exception:  # noqa: BLE001 — redaction fallback must not fail a send
                stored = None
            if isinstance(stored, str) and stored.strip():
                values.append(stored.strip())
    return tuple(dict.fromkeys(values))


async def send_text(
    channel: str,
    binding: Mapping[str, Any],
    to: str,
    text: str,
    *,
    last_inbound_at: datetime | None = None,
    idempotency_key: str | None = None,
) -> ChannelSendResult:
    """Send one standard text reply inside the 24-hour window.

    Outside the window the result is ``status="template_required"`` with
    ``error_code="window_closed"`` and no network call. There is deliberately
    no message-tag fallback or policy bypass.
    """
    del idempotency_key  # Meta Send API has no idempotency key; Inbox dedupes locally.
    kind = str(channel or "").strip().lower()
    if kind not in SOCIAL_CHANNELS:
        return ChannelSendResult.failed("unknown social channel", error_code="invalid_channel")
    body = str(text or "").strip()
    if not body:
        return ChannelSendResult.failed("empty message body", error_code="empty_text")
    asset_in_to, peer = parse_conversation_id(kind, to)
    if not peer:
        return ChannelSendResult.failed("invalid recipient", error_code="invalid_recipient")
    asset_id = _asset_of_binding(binding, kind)
    if not asset_id:
        return ChannelSendResult.not_enabled(f"{kind} binding is not ready")
    if asset_in_to and asset_in_to != asset_id:
        return ChannelSendResult.failed(
            "conversation belongs to another asset", error_code="channel_changed"
        )
    if not service_window_open(last_inbound_at):
        return ChannelSendResult.template_required(
            _window_closed_detail(kind), error_code="window_closed"
        )
    try:
        token = _resolve_token(kind, binding, asset_id)
    except LookupError as exc:
        return ChannelSendResult.not_enabled(f"{kind} credentials unavailable ({exc})")
    except Exception:
        return ChannelSendResult.not_enabled(f"{kind} credentials unavailable")
    payload: dict[str, Any] = {
        "recipient": {"id": peer},
        "messaging_type": "RESPONSE",
        "message": {"text": body[:MAX_TEXT_CHARS]},
    }
    url = f"{graph_base_url()}/{graph_version()}/{asset_id}/messages"
    try:
        status, response = _post_json(url, token, payload)
    except Exception as exc:  # noqa: BLE001 — network failure is a typed result
        return ChannelSendResult.failed(
            f"Graph request failed: {type(exc).__name__}",
            error_code="network",
            retryable=True,
        )
    if 200 <= status < 300:
        provider_id = _text(response.get("message_id"), 256)
        if not provider_id:
            return ChannelSendResult.failed(
                "Graph accepted the message without a message id",
                error_code="no_message_id",
            )
        return ChannelSendResult.sent(provider_id)
    code, subcode, message = _graph_error(response)
    secrets = _binding_secrets(kind, binding, token)
    clean = sanitize_provider_error(
        message or f"Graph rejected the message (HTTP {status})",
        limit=MAX_PROVIDER_ERROR_CHARS,
        secrets=secrets,
    ) or f"Graph rejected the message (HTTP {status})"
    if _is_window_error(code, subcode, message):
        detail = sanitize_provider_error(
            f"{_window_closed_detail(kind)} ({clean})",
            limit=MAX_PROVIDER_ERROR_CHARS,
            secrets=secrets,
        ) or _window_closed_detail(kind)
        return ChannelSendResult.template_required(detail, error_code="window_closed")
    retryable = status >= 500 or status == 429 or code in ("1", "2")
    return ChannelSendResult.failed(
        clean,
        error_code=code or f"http_{status}",
        retryable=retryable,
    )


class MetaSocialAdapter(ChannelAdapter):
    """Shared adapter base for manual Meta-social channels."""

    kind: ChannelKind = "messenger"
    display_name = "Messenger"

    def capabilities(self) -> ChannelCapability:
        return CHANNEL_CAPABILITIES[self.kind]

    def verify_signature(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        return verify_meta_signature(headers, raw_body)

    def parse(self, payload: Mapping[str, Any], *, tenant_id: str) -> InboundParse:
        return parse_webhook(payload, channel=self.kind, tenant_id=tenant_id)

    async def send_text(
        self,
        binding: Mapping[str, Any],
        to: str,
        text: str,
        *,
        last_inbound_at: datetime | None = None,
        idempotency_key: str | None = None,
    ) -> ChannelSendResult:
        return await send_text(
            self.kind,
            binding,
            to,
            text,
            last_inbound_at=last_inbound_at,
            idempotency_key=idempotency_key,
        )

    def resolve_tenant(self, binding_hint: Any) -> str | None:
        if isinstance(binding_hint, Mapping):
            tenant = binding_hint.get("tenant_id")
            if tenant:
                return str(tenant)
            if self.kind == "instagram":
                external = (
                    binding_hint.get("ig_id")
                    or binding_hint.get("instagram_user_id")
                    or binding_hint.get("asset_id")
                    or binding_hint.get("external_id")
                )
            else:
                external = (
                    binding_hint.get("page_id")
                    or binding_hint.get("asset_id")
                    or binding_hint.get("external_id")
                )
        else:
            external = binding_hint
        asset = _asset_id(external)
        if not asset:
            return None
        try:
            from src import meta_social_channel

            return meta_social_channel.tenant_for_asset(self.kind, asset)
        except Exception:  # noqa: BLE001 — lookup is optional
            return None


__all__ = [
    "DEFAULT_GRAPH_VERSION",
    "MAX_TEXT_CHARS",
    "MetaSocialAdapter",
    "OBJECT_FOR_CHANNEL",
    "REQUIRED_PERMISSIONS",
    "REQUIRED_SUBSCRIBED_FIELDS",
    "SERVICE_WINDOW",
    "SOCIAL_CHANNELS",
    "SocialIdentity",
    "conversation_id",
    "is_echo_message",
    "meta_signature",
    "normalize_identity",
    "parse_conversation_id",
    "parse_webhook",
    "send_text",
    "service_window_open",
    "verify_meta_signature",
    "window_expires_at",
]

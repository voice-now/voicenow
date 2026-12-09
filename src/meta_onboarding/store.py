"""Credential and state persistence for the WhatsApp wizard.

The credentials saved before a WABA is known live in a sibling table
(`meta_onboarding_secrets`) because `meta_channels` requires a WABA and a phone
number first. Both use the same Fernet scheme from :mod:`src.meta_channel`.

`META_APP_SECRET` keeps precedence over the stored secret, so an existing
install behaves exactly as before (D8). Nothing here returns a token, secret or
PIN; ids leave masked.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from src import meta_channel
from src.control_plane import db
from src.meta_onboarding import state as state_mod
from src.meta_onboarding import webhook as webhook_mod
from src.meta_onboarding.errors import ServiceError, problem

log = logging.getLogger(__name__)

# Sentinel for a column that must carry SQL ``now()`` rather than a literal.
NOW = object()


# Credential store (sibling table: meta_channels needs a WABA first)
# ---------------------------------------------------------------------------


def query(sql: str) -> str:
    try:
        return db.psql_service(sql)
    except db.DatabaseError as exc:
        raise problem(
            "store_unavailable",
            "The onboarding store could not be read.",
            "Check that the database is running, then try again.",
            status=503,
        ) from exc


def json_row(text: str) -> dict[str, Any] | None:
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line == "null":
            continue
        value = json.loads(line)
        return value if isinstance(value, dict) else None
    return None


def credentials(tenant_id: str) -> dict[str, Any] | None:
    tid = meta_channel.tenant_uuid(tenant_id)
    return json_row(
        query(
            "select coalesce(json_build_object('app_id',app_id,"
            "'app_secret_encrypted',app_secret_encrypted,"
            "'access_token_encrypted',access_token_encrypted,"
            "'verify_token',verify_token)::text,'null') "
            f"from public.meta_onboarding_secrets where tenant_id='{tid}'"
        )
    )


def write_credentials(tenant_id: str, **fields: Any) -> None:
    """Upsert the named credential columns.

    ``None`` leaves a stored value untouched; the :data:`NOW` sentinel writes
    SQL ``now()`` for a timestamp column.
    """
    tid = meta_channel.tenant_uuid(tenant_id)
    columns = ["tenant_id"]
    values = [f"'{tid}'"]
    updates = []
    for name, value in fields.items():
        if value is None:
            continue
        columns.append(name)
        values.append("now()" if value is NOW else meta_channel.literal(str(value)))
        updates.append(f"{name}=excluded.{name}")
    updates.append("updated_at=now()")
    query(
        f"insert into public.meta_onboarding_secrets as s ({','.join(columns)}) "
        f"values ({','.join(values)}) on conflict (tenant_id) do update set {','.join(updates)}"
    )


def app_secret_for_tenant(tenant_id: str) -> str | None:
    """The App secret the webhook route must verify with.

    ``META_APP_SECRET`` wins when the operator set it, so an existing install
    keeps behaving exactly as before. Otherwise the value the wizard saved is
    decrypted, which is what makes it usable without restarting a container.
    """
    env_secret = os.environ.get("META_APP_SECRET", "").strip()
    if env_secret:
        return env_secret
    row = credentials(tenant_id)
    encrypted = (row or {}).get("app_secret_encrypted")
    if not encrypted:
        return None
    try:
        return meta_channel.decrypt_secret(str(encrypted))
    except Exception:  # noqa: BLE001 - a bad ciphertext must not accept a webhook
        log.warning("stored Meta app secret could not be decrypted for this tenant")
        return None


def token_for(tenant_id: str) -> str:
    """The stored access token: encrypted sibling first, bound channel second."""
    row = credentials(tenant_id)
    encrypted = (row or {}).get("access_token_encrypted")
    if encrypted:
        try:
            return meta_channel.decrypt_secret(str(encrypted))
        except Exception as exc:  # noqa: BLE001 - map to a plain sentence
            raise problem(
                "credential_unreadable",
                "The saved access token could not be read.",
                "Save the token again in the wizard.",
                status=503,
            ) from exc
    try:
        return meta_channel.channel_credentials(tenant_id)[2]
    except Exception as exc:  # noqa: BLE001 - no binding yet
        raise problem(
            "missing_token",
            "No access token is saved yet.",
            "Paste the App ID, App secret and access token, then save.",
        ) from exc


def verify_token_for(tenant_id: str) -> str:
    """The shared handshake string, generated once and kept with the state."""
    row = credentials(tenant_id) or {}
    existing = str(row.get("verify_token") or "").strip()
    if existing:
        return existing
    token = webhook_mod.new_verify_token()
    write_credentials(tenant_id, verify_token=token)
    register_handshake_token(tenant_id, token)
    return token


def register_handshake_token(tenant_id: str, token: str) -> None:
    """Make the wizard token the tenant's handshake token.

    ``public.meta_webhook_tokens`` is the table the existing
    ``GET /api/meta/webhook`` handshake reads, so writing the generated value
    there means the probe and Meta use the same string and one lookup path
    accepts both the dashboard and the wizard token.
    """
    tid = meta_channel.tenant_uuid(tenant_id)
    try:
        query(
            "insert into public.meta_webhook_tokens as t (tenant_id,token) "
            f"values ('{tid}',{meta_channel.literal(token)}) "
            "on conflict (tenant_id) do update set token=t.token"
        )
    except ServiceError:
        # The dashboard table may not be migrated here; the probe then fails
        # with a plain "rejected" reason instead of silently registering.
        log.warning("handshake token table unavailable; wizard verify token not linked")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def binding_for(tenant_id: str) -> dict[str, Any] | None:
    try:
        return meta_channel.byo_metadata(tenant_id)
    except Exception:  # noqa: BLE001 - a missing table means "not bound yet"
        return None


def inbound_progress(tenant_id: str) -> dict[str, Any]:
    tid = meta_channel.tenant_uuid(tenant_id)
    row = json_row(
        query(
            "select coalesce(json_build_object("
            "'received', exists(select 1 from public.inbox_messages m "
            f"where m.tenant_id='{tid}' and m.direction='inbound'),"
            "'replied', exists(select 1 from public.inbox_messages m "
            f"where m.tenant_id='{tid}' and m.direction='outbound'),"
            "'last_inbound_at',(select max(m.created_at) from public.inbox_messages m "
            f"where m.tenant_id='{tid}' and m.direction='inbound'),"
            "'last_reply_at',(select max(m.created_at) from public.inbox_messages m "
            f"where m.tenant_id='{tid}' and m.direction='outbound')"
            ")::text,'{}')"
        )
    ) or {}
    received = bool(row.get("received"))
    replied = bool(row.get("replied"))
    return {
        "waiting": not received,
        "received": received,
        "replied": replied,
        "last_inbound_at": row.get("last_inbound_at"),
        "last_reply_at": row.get("last_reply_at"),
    }


def token_expiry(tenant: state_mod.OnboardingState) -> dict[str, Any]:
    stored = tenant.payload.get("token_expiry")
    if isinstance(stored, dict) and stored.get("state"):
        return stored
    return {"state": "unknown", "never_expires": False, "hours_remaining": None}




__all__ = [
    "app_secret_for_tenant",
    "binding_for",
    "credentials",
    "inbound_progress",
    "json_row",
    "query",
    "register_handshake_token",
    "token_expiry",
    "token_for",
    "verify_token_for",
    "write_credentials",
]

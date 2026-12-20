"""Single-business self-hosted install: claim, signup policy, invitations.

A self-hosted deployment normally represents one business. The schema stays
multi-tenant (``public.tenants`` + ``public.tenant_staff``, the members table),
but the application decides which of these three shapes an install uses:

``PUBLIC_SIGNUP_MODE`` (default ``owner_only``)
    * ``owner_only`` — the first signup claims the one business; later signups
      are refused with a message telling them to ask the owner for an invite.
    * ``staff`` — the first signup claims the business; later signups join it as
      active staff instead of creating another business.
    * ``disabled`` — public signup is closed; only invitation links work.

``ALLOW_ADDITIONAL_TENANTS`` (default ``false``)
    When ``true`` the legacy multi-tenant behaviour comes back: every signup
    creates its own tenant and none of the single-business refusal applies.

The race between two simultaneous first signups is broken inside Postgres by
``public.claim_install_owner`` (``migrations/0006``): the singleton primary key
on ``install_claim`` serializes the callers, and only the transaction that
inserted the row creates the tenant.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any
from uuid import UUID

from src.control_plane import db

SIGNUP_MODES = ("owner_only", "staff", "disabled")
DEFAULT_SIGNUP_MODE = "owner_only"
DEFAULT_BUSINESS_NAME = "Voice Now"
DEFAULT_VERTICAL = "retail"
DEFAULT_INVITE_TTL_HOURS = 168

# `tenants.vertical` carries a CHECK constraint; keep the env override inside it.
VERTICALS = ("villa", "restaurant", "clinic", "sales_meeting", "retail", "properti", "logistik")

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_SLUG_RE = re.compile(r"[^a-z0-9]+")

REFUSAL_MESSAGE = (
    "This install already has an owner. Ask the owner to send you an invitation "
    "from the dashboard, then accept it from the link they share."
)
DISABLED_MESSAGE = (
    "Public signup is disabled on this install. Ask the owner for an invitation link."
)
STAFF_JOINED_MESSAGE = "You joined the existing business as staff."


class InstallError(RuntimeError):
    """The install store is unavailable. Message is safe for an HTTP boundary."""


@dataclass(frozen=True)
class InstallState:
    claimed: bool
    business_name: str | None
    tenant_id: str | None
    tenant_count: int
    signup_mode: str
    allow_additional_tenants: bool
    signup_open: bool

    def public(self) -> dict[str, Any]:
        return {
            "claimed": self.claimed,
            "business_name": self.business_name,
            "tenant_id": self.tenant_id,
            "signup_mode": self.signup_mode,
            "allow_additional_tenants": self.allow_additional_tenants,
            "signup_open": self.signup_open,
            "refusal_message": REFUSAL_MESSAGE,
            "disabled_message": DISABLED_MESSAGE,
        }


# ---------------------------------------------------------------------------
# Configuration (read at call time so tests and operators can change env)
# ---------------------------------------------------------------------------


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def signup_mode() -> str:
    """Normalised ``PUBLIC_SIGNUP_MODE``. Unknown values fail safe to owner_only."""
    raw = (os.environ.get("PUBLIC_SIGNUP_MODE") or "").strip().lower()
    return raw if raw in SIGNUP_MODES else DEFAULT_SIGNUP_MODE


def allow_additional_tenants() -> bool:
    return _bool_env("ALLOW_ADDITIONAL_TENANTS", False)


def business_name() -> str:
    raw = (os.environ.get("INSTALL_BUSINESS_NAME") or "").strip()
    return raw[:200] if raw else DEFAULT_BUSINESS_NAME


def slugify(value: str) -> str:
    slug = _SLUG_RE.sub("-", value.strip().lower()).strip("-")
    return slug[:64] or "business"


def business_slug() -> str:
    raw = (os.environ.get("INSTALL_BUSINESS_SLUG") or "").strip()
    return slugify(raw) if raw else slugify(business_name())


def business_vertical() -> str:
    raw = (os.environ.get("INSTALL_BUSINESS_VERTICAL") or "").strip().lower()
    return raw if raw in VERTICALS else DEFAULT_VERTICAL


def invite_ttl_hours() -> int:
    raw = (os.environ.get("INVITE_TTL_HOURS") or "").strip()
    try:
        hours = int(raw)
    except ValueError:
        return DEFAULT_INVITE_TTL_HOURS
    return hours if 1 <= hours <= 24 * 30 else DEFAULT_INVITE_TTL_HOURS


def public_base_url() -> str:
    raw = (
        os.environ.get("PUBLIC_BASE_URL")
        or os.environ.get("SITE_URL")
        or os.environ.get("NEXT_PUBLIC_SITE_URL")
        or ""
    ).strip()
    return raw.rstrip("/") or "http://localhost:3001"


def invite_link(token: str) -> str:
    return f"{public_base_url()}/invite/{token}"


# ---------------------------------------------------------------------------
# Store access
# ---------------------------------------------------------------------------


def _service(sql: str) -> str:
    """Run one statement as service_role. Kept tiny so tests can patch it."""
    try:
        return db.psql_service(sql)
    except Exception as exc:  # noqa: BLE001 - transport errors are sanitised by db.py
        raise InstallError("install store unavailable") from exc


def _json_row(out: str) -> dict[str, Any]:
    for line in (out or "").splitlines():
        line = line.strip()
        if line:
            value = json.loads(line)
            return value if isinstance(value, dict) else {"value": value}
    return {}


def _uuid(value: str) -> str:
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InstallError("invalid user") from exc


def _member_role(uid: str) -> dict[str, Any]:
    """Committed membership for ``uid`` (owner/staff/none).

    Called before the signup policy and again after a claim conflict so a
    duplicate request from the account that just won the install race is
    recognised as the owner instead of being reported as claimed by someone
    else.
    """
    return _json_row(
        _service(f"select public.install_member_role('{uid}'::uuid)::text")
    )


def install_state() -> InstallState:
    sql = (
        "select json_build_object("
        "'claimed', exists(select 1 from public.install_claim),"
        "'business_name', (select business_name from public.install_claim where id limit 1),"
        "'tenant_id', (select tenant_id from public.install_claim where id limit 1),"
        "'tenant_count', (select count(*) from public.tenants where status <> 'deleted')"
        ")::text"
    )
    row = _json_row(_service(sql))
    claimed = bool(row.get("claimed"))
    mode = signup_mode()
    additional = allow_additional_tenants()
    if additional:
        signup_open = True
    elif not claimed:
        signup_open = mode != "disabled"
    else:
        signup_open = mode == "staff"
    return InstallState(
        claimed=claimed,
        business_name=(str(row["business_name"]) if row.get("business_name") else None),
        tenant_id=(str(row["tenant_id"]) if row.get("tenant_id") else None),
        tenant_count=int(row.get("tenant_count") or 0),
        signup_mode=mode,
        allow_additional_tenants=additional,
        signup_open=signup_open,
    )


def claim_install(user_id: str, email: str, *, mode: str | None = None,
                  additional: bool | None = None) -> dict[str, Any]:
    """Claim the install for ``user_id`` or apply the signup policy.

    Returns ``{"status": owner|staff|refused|disabled|needs_email|unclaimed}``.
    The decision is a single SQL call; concurrent first signups cannot both win.
    """
    uid = _uuid(user_id)
    selected_mode = (mode or signup_mode()).strip().lower()
    if selected_mode not in SIGNUP_MODES:
        selected_mode = DEFAULT_SIGNUP_MODE
    use_additional = allow_additional_tenants() if additional is None else additional

    # An existing member (owner or active staff) is never treated as a new
    # signup: sign-in must keep working even when public signup is closed.
    if not use_additional:
        member = _member_role(uid)
        if member.get("role") in ("owner", "staff"):
            return {
                "status": member["role"],
                "tenant_id": member.get("tenant_id"),
                "mode": selected_mode,
            }

    if selected_mode == "disabled" and not use_additional:
        return {"status": "disabled", "message": DISABLED_MESSAGE}

    sql = (
        "select public.claim_install_owner("
        f"'{uid}'::uuid,{db.sql_literal(business_name())},{db.sql_literal(business_vertical())},"
        f"{db.sql_literal(business_slug())},{'true' if use_additional else 'false'},"
        f"{db.sql_literal(email or '')})::text"
    )
    result = _json_row(_service(sql))
    if use_additional:
        # Legacy behaviour: this signup always gets a tenant of its own.
        return {**result, "mode": selected_mode, "allow_additional_tenants": True}

    if result.get("status") == "owner":
        return {**result, "mode": selected_mode, "message": "You own this business."}

    if result.get("status") == "claimed":
        # The singleton row is written by whoever crossed the insert first.
        # A concurrent request from that SAME owner can reach the conflict
        # before its initial membership lookup saw the commit; re-read the
        # committed role so an idempotent own-claim stays an owner (200) while
        # a different second account still follows the signup policy.
        member = _member_role(uid)
        if member.get("role") == "owner":
            return {
                "status": "owner",
                "tenant_id": member.get("tenant_id") or result.get("tenant_id"),
                "created": False,
                "mode": selected_mode,
                "message": "You own this business.",
            }
        if member.get("role") == "staff":
            return {
                "status": "staff",
                "tenant_id": member.get("tenant_id") or result.get("tenant_id"),
                "created": False,
                "mode": selected_mode,
                "message": STAFF_JOINED_MESSAGE,
            }
        if selected_mode == "staff":
            joined = _json_row(
                _service(
                    "select public.join_install_staff("
                    f"'{uid}'::uuid,{db.sql_literal(email or '')})::text"
                )
            )
            status = joined.get("status")
            if status == "staff":
                return {**joined, "mode": selected_mode, "message": STAFF_JOINED_MESSAGE}
            if status == "owner":
                return {**joined, "mode": selected_mode}
            if status == "needs_email":
                return {
                    "status": "needs_email",
                    "mode": selected_mode,
                    "message": "Confirm your email address before joining the business.",
                }
            return {
                "status": "refused",
                "mode": selected_mode,
                "message": REFUSAL_MESSAGE,
            }
        return {
            "status": "refused",
            "mode": selected_mode,
            "message": REFUSAL_MESSAGE,
        }

    return {**result, "mode": selected_mode}


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------


def new_invite_token() -> tuple[str, str, datetime]:
    """Return (raw token, sha256 hash, expiry). Only the hash is persisted."""
    raw = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    expires = datetime.now(timezone.utc) + timedelta(hours=invite_ttl_hours())
    return raw, digest, expires


def hash_invite_token(raw: str) -> str:
    return hashlib.sha256((raw or "").encode("utf-8")).hexdigest()


def email_delivery_configured() -> bool:
    return bool((os.environ.get("SMTP_HOST") or "").strip())


def send_invite_email(to_email: str, business: str, link: str) -> bool:
    """Best-effort SMTP delivery. The caller always returns the link as well.

    No provider is configured in the default self-hosted install, so this
    returns ``False`` and the owner copies the link from the dashboard instead
    of the UI silently pretending an email went out.
    """
    if not email_delivery_configured():
        return False
    host = (os.environ.get("SMTP_HOST") or "").strip()
    try:
        port = int((os.environ.get("SMTP_PORT") or "587").strip())
    except ValueError:
        port = 587
    user = (os.environ.get("SMTP_USER") or "").strip()
    password = os.environ.get("SMTP_PASSWORD") or ""
    sender = (os.environ.get("SMTP_FROM") or user or "no-reply@localhost").strip()
    message = EmailMessage()
    message["Subject"] = f"You are invited to {business}"
    message["From"] = sender
    message["To"] = to_email
    message.set_content(
        f"{business} invited you to join as staff.\n\n"
        f"Accept the invitation here:\n{link}\n\n"
        "The link can be used once and expires in a few days."
    )
    try:
        if port == 465:
            client = smtplib.SMTP_SSL(host, port, timeout=10, context=ssl.create_default_context())
        else:
            client = smtplib.SMTP(host, port, timeout=10)
        with client:
            if port != 465 and _bool_env("SMTP_STARTTLS", True):
                client.starttls(context=ssl.create_default_context())
            if user:
                client.login(user, password)
            client.send_message(message)
        return True
    except Exception:  # noqa: BLE001 - delivery is optional; the link is the fallback
        return False


def verify_invite_token(raw: str) -> dict[str, Any]:
    """Look up a pending invitation by its raw token. Never returns the hash."""
    digest = hash_invite_token(raw)
    sql = (
        "select coalesce(json_build_object("
        "'status','pending','id',m.id,'email',m.email,'business',t.name,'tenant_id',t.id"
        ")::text,'{}') from public.tenant_staff m "
        "join public.tenants t on t.id=m.tenant_id "
        f"where m.invite_token_hash={db.sql_literal(digest)} "
        "and m.state='invited' and t.status <> 'deleted' "
        "and (m.invite_expires_at is null or m.invite_expires_at > now()) limit 1"
    )
    row = _json_row(_service(sql))
    return row if row.get("status") else {"status": "invalid"}

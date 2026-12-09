"""Owner activity log ("Log Aktivitas") and the account-deletion request (LAUNCH-FINAL LF-098).

The middleware records allowlisted, successful (< 400) mutating customer requests
after the response has gone out: a bounded background pool writes through
psql_service, and every failure is logged with the "[audit]" prefix and never
reaches the caller. Logs carry action keys and error types only, never tokens,
bodies or phone numbers. Detail holds whitelisted non-personal fields only
(never message text, phone numbers or guest names). A handler may enrich its
event by setting request.state.audit_detail (scalar values, same rule).

Only the business owner is recorded: every insert is guarded by
tenants.owner_id = actor, so a stale tenant claim cannot file an event under a
business the caller does not own. Wiring (src/unified_server.py, integrator):
``install(app)`` after the JWT middleware, then ``app.include_router(router)``.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Literal, NamedTuple

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.concurrency import run_in_threadpool

from src.control_plane import db

CATEGORIES = ("reservations", "inbox", "agent", "knowledge", "settings", "billing", "account")

# Actions only the browser knows about (a CSV built client-side, Supabase Auth calls).
CLIENT_ACTIONS = {
    "export.calls": "agent",
    "export.tickets": "reservations",
    "export.inbox": "inbox",
    "account.password_changed": "account",
    "account.signed_out_all": "account",
}

DELETION_ACTION = "account.deletion_requested"


class Rule(NamedTuple):
    action: str
    category: str
    # "kind:{param}" takes a path parameter, "kind:@field" a field of the JSON response.
    target: str | None = None
    # Detail fields: "x" from the JSON request, "@x" from the JSON response,
    # "*" = the names of the request keys that were sent (never their values).
    fields: tuple[str, ...] = ()
    # An idempotent create that answers 200 replayed an earlier request; only 201 is new.
    created_only: bool = False


# Method + route template (request.scope["route"].path) → event. Inventory guard:
# tests/test_audit_log.py fails for any mutating /api/ or /control/v1/ route that
# is neither here nor in EXCLUDED.
ROUTES: dict[tuple[str, str], Rule] = {
    ("PUT", "/api/integrations/automation-webhook"): Rule("integration.webhook_key_updated", "settings"),
    ("POST", "/api/team/invitations"): Rule("team.invited", "account"),
    ("POST", "/api/team/invitations/{invitation_id}/accept"): Rule("team.joined", "account"),
    ("DELETE", "/api/team/invitations/{invitation_id}"): Rule("team.revoked", "account"),
    ("PUT", "/api/tickets/{ticket_id}/promise"): Rule("promise.saved", "reservations", "ticket:{ticket_id}"),
    ("POST", "/api/tickets/{ticket_id}/promise/answer"): Rule("promise.checked", "reservations", "ticket:{ticket_id}"),
    ("POST", "/api/ticket-promises/from-chat"): Rule("promise.request_linked", "reservations"),
    ("POST", "/api/tickets/{ticket_id}/promise/send"): Rule("promise.send_requested", "reservations", "ticket:{ticket_id}"),
    ("POST", "/api/tickets/{ticket_id}/promise/manual"): Rule("promise.answered_manually", "reservations", "ticket:{ticket_id}"),
    ("POST", "/api/tickets/{ticket_id}/promise/receipt"): Rule("promise.acknowledged", "reservations", "ticket:{ticket_id}"),
    ("PUT", "/api/broadcasts/{draft_id}"): Rule("broadcast.draft_saved", "settings"),
    ("POST", "/api/integrations/meta/signup/start"): Rule("channel.signup_started", "settings"),
    ("POST", "/api/integrations/meta/signup/finish"): Rule("channel.asset_bound", "settings"),
    ("POST", "/api/integrations/meta/signup/refresh"): Rule("channel.checks_refreshed", "settings"),
    ("POST", "/api/integrations/meta/signup/subscribe"): Rule("channel.subscribed", "settings"),
    ("POST", "/api/integrations/meta/signup/register"): Rule("channel.registered", "settings"),
    ("POST", "/api/integrations/meta/signup/sync"): Rule("channel.sync_requested", "settings"),
    ("POST", "/api/tickets"): Rule("ticket.create", "reservations", "ticket:@id"),
    ("PATCH", "/api/tickets/{ticket_id}"): Rule("ticket.update", "reservations", "ticket:{ticket_id}", ("status",)),
    ("DELETE", "/api/tickets/{ticket_id}"): Rule("ticket.delete", "reservations", "ticket:{ticket_id}"),
    ("POST", "/api/tickets/{ticket_id}/manual-call-followups"):
        Rule("ticket.call_logged", "reservations", "ticket:{ticket_id}", ("outcome",), created_only=True),
    ("POST", "/api/tickets/{ticket_id}/wa-intents"):
        Rule("ticket.message_queued", "reservations", "ticket:{ticket_id}", ("action",)),
    ("PATCH", "/api/tickets/{ticket_id}/wa-intents/{intent_id}"):
        Rule("ticket.message_edited", "reservations", "ticket:{ticket_id}"),
    ("POST", "/api/tickets/{ticket_id}/wa-intents/{intent_id}/resolve"):
        Rule("ticket.message_resolved", "reservations", "ticket:{ticket_id}", ("outcome",)),
    ("POST", "/api/reservations"): Rule("reservation.create", "reservations", "reservation:@id"),
    ("PATCH", "/api/reservations/{rid}"): Rule("reservation.update", "reservations", "reservation:{rid}", ("status",)),
    ("DELETE", "/api/reservations/{rid}"): Rule("reservation.delete", "reservations", "reservation:{rid}"),
    ("POST", "/api/inbox/consent"): Rule("inbox.consent_accept", "inbox"),
    ("POST", "/api/inbox/consent/revoke"): Rule("inbox.consent_revoke", "inbox"),
    # mode human → inbox.takeover, ai → inbox.resume; the conversation id is a phone number: never kept.
    ("POST", "/api/inbox/mode"): Rule("inbox.mode", "inbox", None, ("mode",)),
    # AI-first handoff: ownership changes are audited as their own actions.
    ("POST", "/api/inbox/state"): Rule("inbox.state", "inbox", None, ("state",)),
    ("POST", "/api/inbox/assign"): Rule("inbox.assign", "inbox"),
    ("POST", "/api/inbox/reconcile"): Rule("inbox.reconcile", "inbox", None, ("outcome",)),
    # Account binding: the 8-digit code and its hash are never kept (no detail fields).
    # Batch 3: staff reply text and the conversation id (phone number) are never kept.
    ("POST", "/api/inbox/reply"): Rule("inbox.staff_reply", "inbox"),
    ("POST", "/api/inbox/ai-switch"): Rule("inbox.ai_switch", "inbox", None, ("disabled",)),
    ("PATCH", "/api/agents/me/config"): Rule("agent.save", "agent", None, ("*",)),
    ("POST", "/api/agents/me/publish"): Rule("agent.publish", "agent"),
    ("POST", "/api/agents/call/signed-url"): Rule("agent.browser_call_session_issued", "agent"),
    ("POST", "/api/agents/preview/signed-url"): Rule("agent.browser_preview_session_issued", "agent"),
    ("POST", "/api/agents/sync"): Rule("agent.sync", "agent"),
    ("POST", "/api/agents/voice-clone"): Rule("agent.voice_clone", "agent"),
    # REVAMP-FLOW-20261117: alur agen dan otomasi adalah perubahan perilaku agen,
    # jadi masuk kategori agent. Nilai isian tidak disalin (field "*" hanya nama kunci).
    ("PATCH", "/api/agents/me/flow"): Rule("agent.flow_saved", "agent", None, ("*",)),
    ("POST", "/api/agents/me/flow/apply-template"):
        Rule("agent.template_applied", "agent", None, ("template", "vertical")),
    ("POST", "/api/onboarding/template"):
        Rule("agent.onboarding_template_applied", "agent", None, ("template",)),
    # ELEVENAGENTS-13-ADOPTION: Agent Studio (blueprint, SOP, aksi, KB, uji).
    # Detail hanya nama kunci / field non-rahasia; nilai kunci akses tidak pernah.
    ("POST", "/api/agents/templates/{template_id}/apply"):
        Rule("agent.blueprint_template_applied", "agent", "template:{template_id}", ("*",)),
    ("PUT", "/api/agents/me/blueprint"): Rule("agent.blueprint_saved", "agent", None, ("*",)),
    ("POST", "/api/agents/me/blueprint/publish"): Rule("agent.blueprint_published", "agent"),
    ("POST", "/api/agents/me/procedures"):
        Rule("agent.procedure_created", "agent", None, ("name", "enabled")),
    ("PATCH", "/api/agents/me/procedures/{procedure_id}"):
        Rule("agent.procedure_updated", "agent", "procedure:{procedure_id}", ("*",)),
    ("DELETE", "/api/agents/me/procedures/{procedure_id}"):
        Rule("agent.procedure_deleted", "agent", "procedure:{procedure_id}"),
    ("POST", "/api/agents/me/procedures/compile"): Rule("agent.procedures_compiled", "agent"),
    ("PUT", "/api/agents/me/tools"): Rule("agent.tools_saved", "agent", None, ("*",)),
    # Hanya nama konektor; alamat tujuan, header, dan nilai kunci akses tidak dicatat.
    ("PUT", "/api/agents/me/tools/webhook"):
        Rule("agent.webhook_saved", "agent", None, ("name",)),
    ("POST", "/api/agents/knowledge-base/text"):
        Rule("kb.add", "knowledge", None, ("name",)),
    ("POST", "/api/agents/knowledge-base/url"):
        Rule("kb.add", "knowledge", None, ("name",)),
    ("POST", "/api/agents/knowledge-base/file"): Rule("kb.add", "knowledge"),
    ("POST", "/api/agents/knowledge-base/crawl"):
        Rule("kb.crawl", "knowledge", None, ("name",)),
    ("DELETE", "/api/agents/knowledge-base/{document_id}"):
        Rule("kb.delete", "knowledge", "document:{document_id}"),
    ("POST", "/api/agents/knowledge-base/{document_id}/resync"):
        Rule("kb.reindex", "knowledge", "document:{document_id}"),
    ("POST", "/api/agents/tests"): Rule("agent.test_created", "agent", None, ("name",)),
    ("PATCH", "/api/agents/tests/{test_id}"):
        Rule("agent.test_updated", "agent", "test:{test_id}", ("name",)),
    ("DELETE", "/api/agents/tests/{test_id}"):
        Rule("agent.test_deleted", "agent", "test:{test_id}"),
    ("POST", "/api/agents/tests/run"): Rule("agent.tests_run", "agent", None, ("simulate",)),
    ("POST", "/api/automations"): Rule("automation.create", "agent", "automation:@id",
                                       ("template_id",)),
    ("PATCH", "/api/automations/{automation_id}"):
        Rule("automation.update", "agent", "automation:{automation_id}", ("*",)),
    ("POST", "/api/automations/{automation_id}/activate"):
        Rule("automation.activate", "agent", "automation:{automation_id}"),
    ("POST", "/api/automations/{automation_id}/off"):
        Rule("automation.deactivate", "agent", "automation:{automation_id}"),
    ("DELETE", "/api/automations/{automation_id}"):
        Rule("automation.delete", "agent", "automation:{automation_id}"),
    ("POST", "/api/knowledge/upload"): Rule("kb.add", "knowledge", "document:@id", ("@title", "@status")),
    ("DELETE", "/api/knowledge/documents/{doc_id}"): Rule("kb.delete", "knowledge", "document:{doc_id}"),
    ("POST", "/api/knowledge/documents/{doc_id}/reindex"): Rule("kb.reindex", "knowledge", "document:{doc_id}"),
    ("PATCH", "/api/settings/business"): Rule("settings.update", "settings", None, ("*",)),
    # Agent MCP (migrations/0009): tokens are credentials, so only the label and
    # the requested scopes are recorded. The WhatsApp access token submitted
    # through the one-time link page is never an audit detail.
    ("POST", "/api/settings/agent-tokens"):
        Rule("settings.agent_token_created", "settings", None, ("name", "scopes")),
    ("DELETE", "/api/settings/agent-tokens/{token_id}"):
        Rule("settings.agent_token_revoked", "settings", "agent_token:{token_id}"),
    ("POST", "/api/integrations/whatsapp-token-link/complete"):
        Rule("settings.whatsapp_token_stored", "settings"),
    ("POST", "/api/message-templates"): Rule("template.create", "settings", "template:@id", ("name",)),
    ("PUT", "/api/message-templates/{template_id}"):
        Rule("template.update", "settings", "template:{template_id}", ("name",)),
    ("DELETE", "/api/message-templates/{template_id}"): Rule("template.delete", "settings", "template:{template_id}"),
}

# Mutating routes deliberately not recorded, with the reason (reviewed with ROUTES).
EXCLUDED: dict[str, str] = {
    "POST /api/meta/webhook": "signed provider event; content and credentials never enter the activity log",
    "POST /api/mcp":
        "tenant MCP endpoint: every tool call writes its own row in agent_token_audit, "
        "and agent transcript arguments must never enter the activity log",
    "POST /api/elevenlabs/webhook": "signed provider post-call webhook; content and credentials never enter the activity log",
    "POST /api/demo/signed-url": "anonymous public demo signed-URL request (rate-limited, no account mutation)",
    # D-24 Adendum 7 Des 2026: transport demo Qwen (token/config/SDP/tool) tidak
    # menulis data akun; tool demo hanya pratinjau/pencarian, create_ticket ditolak.
    "POST /api/demo/qwen/token": "anonymous public demo token (rate-limited, single-use, no account mutation)",
    "POST /api/demo/qwen/webrtc/config": "demo-only session config for a short-lived token; stores nothing",
    "POST /api/demo/qwen/webrtc/sdp": "demo-only SDP proxy; media negotiation stores nothing",
    "POST /api/demo/qwen/webrtc/tool":
        "demo-only server tools under a short-lived token; preview/search write no business data",
    "POST /api/ticket-promises/chat-source": "scoped proxy; staff action audited at from-chat",
    "POST /api/internal/tenant/promise-status": "tenant sender reconciliation with the ticket journal",
    "POST /api/internal/tenant/staff-access": "read-only scoped membership check",
    # Tanpa perubahan keadaan: pratinjau instruksi hanya merender teks dari alur
    # yang dikirim, dan uji otomasi (dry-run) tidak pernah memanggil pengirim.
    "POST /api/agents/me/flow/preview": "read-only: renders instructions, no write",
    "POST /api/agents/me/flow/uji": "read-only: replays utterances, writes nothing",
    # ELEVENAGENTS-13: validasi alamat & perkiraan harga tidak menyimpan apa pun.
    "POST /api/agents/me/tools/webhook/validate":
        "read-only: validates the destination address, stores nothing",
    "POST /api/admin/elevenlabs/templates/sync":
        "admin: provider template catalog sync, local catalog is not modified",
    "POST /api/automations/{automation_id}/dry-run": "read-only: interactive test, no send",
    # EMPTY-STATE-20261117: kanal support ke tim Voice Now, bukan perubahan akun.
    # Percakapan yang diteruskan disimpan sendiri di support_conversations (30 hari).
    "POST /api/support/chat": "read-only: AI answer, nothing stored",
    "POST /api/support/escalate": "support channel: stored in support_conversations, not account config",
    "POST /api/support/conversation/messages": "support channel: stored in support_conversations, not account config",
    "POST /control/v1/admin/support/{cid}/reply": "admin tooling",
    "POST /control/v1/admin/support/{cid}/close": "admin tooling",
    "DELETE /api/admin/notify-me/{signup_id}": "admin tooling",
    "POST /api/admin/personas": "admin tooling",
    "PATCH /api/admin/personas/{persona_id}": "admin tooling",
    "DELETE /api/admin/personas/{persona_id}": "admin tooling",
    "PUT /api/knowledge": "admin: demo knowledge editor (_require_admin)",
    "POST /api/knowledge/preview": "admin: demo knowledge preview",
    "POST /api/marketing/conversations": "admin: marketing content",
    "PUT /api/marketing/conversations/{slug}": "admin: marketing content",
    "DELETE /api/marketing/conversations/{slug}": "admin: marketing content",
    "POST /api/marketing/conversations/{slug}/audio": "admin: marketing content",
    "POST /control/v1/admin/demo-agent": "admin tooling",
    "POST /control/v1/admin/demo-agent/toggle": "admin tooling",
    "PATCH /control/v1/admin/prelaunch": "admin tooling",
    "POST /control/v1/admin/tenants/{tenant_id}/ai-inbox": "admin tooling",
    "POST /control/v1/admin/tenants/{tenant_id}/booking-addon": "admin tooling",
    "POST /control/v1/booking-agent": "authenticated reservation tool; conversation and guest data stay out of request audits",
    "POST /control/v1/booking-session/exchange": "single use staff handoff exchange",
    "POST /api/booking/handoff": "short lived staff handoff; code and verifier are never logged",
    "POST /control/v1/booking-notify": "internal bridge: booking engine Meta Official WA dispatch",
    # Snapshot dibaca container (bukan aksi pemilik); laporan eksekusi otomasi
    # dicatat sebagai baris automation_runs/automation_sends, bukan Log Aktivitas —
    # mencatatnya lagi di sini akan menggandakan satu kejadian.
    "POST /control/v1/tickets": "internal bridge: container ticket relay (ingest key)",
    "POST /control/v1/calls": "internal bridge: container call relay (ingest key)",
    "POST /control/v1/usage": "internal bridge: usage metering (ingest key)",
    "POST /control/v1/usage/flush": "internal bridge: usage metering (ingest key)",
    "POST /api/tickets/actions/wa-intents":
        "internal: host-to-container proxy target; the owner action is /api/tickets/{ticket_id}/wa-intents",
    "PATCH /api/tickets/actions/state":
        "internal: host-to-container proxy target; owner decision audited at PATCH /api/tickets/{ticket_id}",
    "POST /api/tickets/actions/delete":
        "internal: host-to-container privacy deletion; owner action audited at DELETE /api/tickets/{ticket_id}",
    "PATCH /api/tickets/actions/wa-intents/{intent_id}":
        "internal: host-to-container proxy target; the owner action is /api/tickets/{ticket_id}/wa-intents/{intent_id}",
    "POST /api/tickets/actions/wa-intents/{intent_id}/resolve":
        "internal: host-to-container proxy target; the owner action is the /api/tickets/{ticket_id} resolve route",
    "POST /control/v1/provision": "onboarding infrastructure step, also called with the service token",
    "POST /control/v1/webhooks/payment": "public: payment provider callback, not an owner action",
    "POST /control/v1/dev/pay": "dev only: dummy payment provider",
    "POST /api/notify-me": "public unauthenticated: launch waitlist sign-up",
    "POST /api/track/pageview": "public unauthenticated: anonymous tracking",
    "POST /api/track/event": "public unauthenticated: anonymous tracking",
    "POST /api/knowledge/test-retrieval": "read-only semantics: knowledge search",
    "POST /control/v1/invoices/quote": "read-only semantics: price quote",
    "POST /control/v1/invoices/{invoice_id}/sync": "automatic: payment status poll after checkout (web/lib/checkout.ts)",
    "POST /api/audit/client-event": "records its own validated event",
    "POST /api/account/deletion-request": "records account.deletion_requested itself, synchronously",
}

_MUTATING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_CAP = 16_384  # JSON bytes read for detail fields; a larger body yields no detail
_KEY = re.compile(r"[a-z][a-z0-9_]{0,31}")
_ACTION = re.compile(r"[a-z]+\.[a-z_]{1,40}")
_REF = re.compile(r"[A-Za-z0-9_-]{1,64}")
_MODE_ACTIONS = {"human": "inbox.takeover", "ai": "inbox.resume"}

# ponytail: one small process-local pool; events past the backlog are dropped and
# logged. A durable outbox is the upgrade if dropped events ever show up in logs.
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="audit")
_BACKLOG = threading.BoundedSemaphore(500)


def _submit(fn, *args) -> None:
    """Run fn off the request path; never raises."""
    backlog = _BACKLOG
    if not backlog.acquire(blocking=False):
        print("[audit] dropped: write backlog full", file=sys.stderr)
        return

    def run() -> None:
        try:
            fn(*args)
        except Exception as e:  # background work must never surface
            print(f"[audit] background task failed: {type(e).__name__}", file=sys.stderr)
        finally:
            backlog.release()

    try:
        _POOL.submit(run)
    except Exception as e:  # interpreter shutdown
        backlog.release()
        print(f"[audit] dropped: {type(e).__name__}", file=sys.stderr)


def _uuid(value) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def _literal(value: str) -> str:
    """SQL string literal, escaped as ai_inbox_consent._literal; NUL cannot travel in a psql argument."""
    return "'" + value.replace("\x00", "").replace("'", "''") + "'"


def _printable(value: str, limit: int) -> str:
    # Control characters out: jsonb rejects \u0000 and logs/UI never need them.
    return "".join(ch for ch in value if ch.isprintable())[:limit].strip()


def _scalar(value):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value if abs(value) <= 10**12 else None
    if isinstance(value, str):
        return _printable(value, 120) or None
    return None  # objects, lists and floats are never recorded


def _identity(claims) -> tuple[str, str, str | None] | None:
    """(tenant, actor, email) from verified JWT claims, or None without a business claim."""
    if not isinstance(claims, dict):
        return None
    meta = claims.get("app_metadata")
    tenant = _uuid(meta.get("tenant_id")) if isinstance(meta, dict) else None
    actor = _uuid(claims.get("sub"))
    if not tenant or not actor:
        return None
    email = claims.get("email")
    email = _printable(email, 320) if isinstance(email, str) else ""
    return tenant, actor, email or None


def _insert(tenant_id: str, actor_id: str, actor_email: str | None, action: str, category: str,
            target: str | None = None, detail: dict | None = None, *, staff: bool = False) -> bool:
    """Insert one event. False = the actor does not own the business; raises on store errors."""
    tenant, actor = _uuid(tenant_id), _uuid(actor_id)
    if not tenant or not actor or category not in CATEGORIES or not _ACTION.fullmatch(action):
        raise ValueError("invalid audit event")
    email = _literal(actor_email) if actor_email else "NULL"
    ref = _literal(target) if target else "NULL"
    body = _literal(json.dumps(detail or {}, ensure_ascii=True, separators=(",", ":")))
    authority = f"t.owner_id = '{actor}'::uuid"
    if staff:
        authority = (f"EXISTS(SELECT 1 FROM public.tenant_staff m WHERE m.tenant_id=t.id "
                     f"AND m.user_id='{actor}'::uuid AND m.state='active')")
    sql = ("WITH ins AS (INSERT INTO public.audit_events "
           "(tenant_id, actor_id, actor_email, action, category, target, detail) "
           f"SELECT t.id, '{actor}'::uuid, {email}, {_literal(action)}, {_literal(category)}, {ref}, {body}::jsonb "
           f"FROM public.tenants t WHERE t.id = '{tenant}'::uuid AND {authority} "
           "RETURNING 1) SELECT count(*) FROM ins")
    return db.psql_service(sql).strip() == "1"


def record(tenant_id: str, actor_id: str, actor_email: str | None, action: str, category: str,
           target: str | None = None, detail: dict | None = None) -> bool:
    """Best-effort insert for a business the actor owns. Never raises."""
    try:
        if _insert(tenant_id, actor_id, actor_email, action, category, target, detail):
            return True
        print(f"[audit] not recorded {action}: actor does not own the business", file=sys.stderr)
    except Exception as e:
        print(f"[audit] not recorded {action}: {type(e).__name__}", file=sys.stderr)
    return False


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
    who = _identity(claims)
    if who is None:
        print(f"[audit] not recorded {event[0]}: no business in the session", file=sys.stderr)
        return
    record(*who, *event)


def _is_json(headers) -> bool:
    for name, value in headers or ():
        if name == b"content-type":
            return value.split(b";")[0].strip().lower() == b"application/json"
    return False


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
        private_body = scope.get("path") in ("/api/integrations/meta/signup/finish",
                        "/api/integrations/meta/signup/register", "/api/integrations/automation-webhook")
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
        if getattr(staff_actor, "role", None) == "staff":
            _submit(_record_request, *args, staff_actor)
        else:
            _submit(_record_request, *args)


def install(app) -> None:
    """Add the audit middleware; call after the JWT middleware so it wraps it."""
    app.add_middleware(AuditMiddleware)


# ---------------------------------------------------------------------------
# Router: GET /api/audit, POST /api/audit/client-event, /api/account/deletion-request
# ---------------------------------------------------------------------------

router = APIRouter(tags=["audit"])


def _session(request: Request):
    """(tenant, actor, email) or the 401/403 response."""
    claims = getattr(request.state, "jwt_claims", None)
    if not isinstance(claims, dict) or not _uuid(claims.get("sub")):
        return JSONResponse({"detail": "authentication required"}, status_code=401)
    who = _identity(claims)
    if who is None:
        return JSONResponse({"detail": "no business for this account"}, status_code=403)
    return who


def _unavailable(what: str, error: Exception) -> JSONResponse:
    print(f"[audit] {what} failed: {type(error).__name__}", file=sys.stderr)
    return JSONResponse({"detail": "activity store unavailable"}, status_code=503)


def _not_owner() -> JSONResponse:
    return JSONResponse({"detail": "business not owned by this account"}, status_code=403)


def _owned(tenant: str, actor: str) -> str:
    return (f"SELECT t.id FROM public.tenants t WHERE t.id = '{tenant}'::uuid "
            f"AND t.owner_id = '{actor}'::uuid AND t.status <> 'deleted'")


def _cursor(value: str) -> str | None:
    try:
        moment = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.isoformat()


def _page(tenant: str, actor: str, limit: int, before: str | None, category: str | None) -> dict | None:
    where = ""
    if category:
        where += f" AND e.category = {_literal(category)}"
    if before:
        where += f" AND e.created_at < '{before}'::timestamptz"
    # ponytail: created_at alone is the cursor; now() differs per transaction (µs),
    # so two events of one business sharing a page boundary is not a real case.
    out = db.psql_service(
        f"WITH owned AS ({_owned(tenant, actor)}), "
        "page AS (SELECT e.id, e.created_at, e.actor_email, e.action, e.target, e.detail "
        f"FROM public.audit_events e JOIN owned o ON o.id = e.tenant_id WHERE true{where} "
        f"ORDER BY e.created_at DESC, e.id DESC LIMIT {limit + 1}) "
        "SELECT json_build_object('owned', EXISTS (SELECT 1 FROM owned), 'events', "
        "coalesce((SELECT json_agg(p ORDER BY p.created_at DESC, p.id DESC) FROM page p), '[]'::json))::text")
    data = json.loads(out)
    if not data.get("owned"):
        return None
    events = data["events"][:limit]
    more = len(data["events"]) > limit
    return {"events": events, "next_before": events[-1]["created_at"] if more else None}


@router.get("/api/audit")
async def list_audit(request: Request, limit: int = Query(50, ge=1, le=100),
                     before: str | None = None, category: str | None = None):
    who = _session(request)
    if isinstance(who, JSONResponse):
        return who
    category = category or None
    if category is not None and category not in CATEGORIES:
        return JSONResponse({"detail": "unknown category"}, status_code=422)
    cursor = _cursor(before) if before else None
    if before and cursor is None:
        return JSONResponse({"detail": "before must be an ISO 8601 timestamp"}, status_code=422)
    tenant, actor, _ = who
    try:
        page = await run_in_threadpool(_page, tenant, actor, limit, cursor, category)
    except Exception as e:
        return _unavailable("list", e)
    return page if page is not None else _not_owner()


class ClientEvent(BaseModel):
    model_config = ConfigDict(strict=True)

    action: Literal["export.calls", "export.tickets", "export.inbox",
                    "account.password_changed", "account.signed_out_all"]
    rows: int | None = Field(None, ge=0, le=10_000_000)


@router.post("/api/audit/client-event")
async def client_event(request: Request, body: ClientEvent):
    who = _session(request)
    if isinstance(who, JSONResponse):
        return who
    # Row counts only mean something for exports; other callers may send rows: 0.
    detail = {"rows": body.rows} if body.rows is not None and body.action.startswith("export.") else {}
    try:
        stored = await run_in_threadpool(_insert, *who, body.action, CLIENT_ACTIONS[body.action], None, detail)
    except Exception as e:
        return _unavailable("client event", e)
    return {"ok": True} if stored else _not_owner()


class DeletionRequest(BaseModel):
    confirm: StrictBool


def _deletion(tenant: str, actor: str, email: str | None, create: bool) -> dict | None:
    """Earliest deletion request of an owned business (inserting one when asked and absent)."""
    prior = ("SELECT min(e.created_at) AS at FROM public.audit_events e "
             f"WHERE e.tenant_id = '{tenant}'::uuid AND e.action = '{DELETION_ACTION}'")
    result = ("'requested_at', r.at, 'deadline_at', r.at + interval '30 days')::text")
    if create:
        who = _literal(email) if email else "NULL"
        # The advisory lock is its own statement: the CTE below then reads a snapshot
        # taken after a concurrent request committed, so a double submit inserts once.
        sql = (f"SELECT pg_advisory_xact_lock(hashtext('audit.deletion_request'), hashtext('{tenant}')); "
               f"WITH owned AS ({_owned(tenant, actor)}), prior AS ({prior}), "
               "ins AS (INSERT INTO public.audit_events (tenant_id, actor_id, actor_email, action, category) "
               f"SELECT o.id, '{actor}'::uuid, {who}, '{DELETION_ACTION}', 'account' "
               "FROM owned o, prior p WHERE p.at IS NULL RETURNING created_at) "
               "SELECT json_build_object('owned', EXISTS (SELECT 1 FROM owned), "
               "'created', EXISTS (SELECT 1 FROM ins), " + result + " "
               "FROM (SELECT coalesce((SELECT created_at FROM ins), (SELECT at FROM prior)) AS at) r")
    else:
        sql = (f"WITH owned AS ({_owned(tenant, actor)}), prior AS ({prior}) "
               "SELECT json_build_object('owned', EXISTS (SELECT 1 FROM owned), 'created', false, "
               + result + " FROM prior r")
    data = json.loads(db.psql_service(sql))
    if not data.get("owned"):
        return None
    if create and not data.get("requested_at"):
        raise RuntimeError("deletion request not stored")
    return data


def _deletion_body(state: dict) -> dict:
    return {"requested_at": state.get("requested_at"), "deadline_at": state.get("deadline_at")}


@router.get("/api/account/deletion-request")
async def deletion_status(request: Request):
    who = _session(request)
    if isinstance(who, JSONResponse):
        return who
    tenant, actor, _ = who
    try:
        state = await run_in_threadpool(_deletion, tenant, actor, None, False)
    except Exception as e:
        return _unavailable("deletion status", e)
    return _deletion_body(state) if state is not None else _not_owner()


@router.post("/api/account/deletion-request")
async def request_deletion(request: Request, body: DeletionRequest):
    if body.confirm is not True:
        return JSONResponse({"detail": "confirm must be true"}, status_code=422)
    who = _session(request)
    if isinstance(who, JSONResponse):
        return who
    tenant, actor, email = who
    try:
        state = await run_in_threadpool(_deletion, tenant, actor, email, True)
    except Exception as e:
        return _unavailable("deletion request", e)
    if state is None:
        return _not_owner()
    if state.get("created"):
        from src.control_plane import notify

        _submit(notify.account_deletion_requested, tenant, email, state["requested_at"], state["deadline_at"])
    return _deletion_body(state)

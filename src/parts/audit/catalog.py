"""Audit — categories, route→event rules and excluded-route reasons.

Part of the :mod:`src.audit` split; the facade re-exports every name here.
"""
from __future__ import annotations

from typing import NamedTuple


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
    # Run 4b: one tool per row. Only the slug and verb are kept; URL and header
    # values may carry credentials, so they never enter the activity log.
    ("POST", "/api/agents/me/tools"):
        Rule("agent.tool_created", "agent", "tool:@id", ("name", "method")),
    ("PATCH", "/api/agents/me/tools/{tool_id}"):
        Rule("agent.tool_updated", "agent", "tool:{tool_id}", ("*",)),
    ("DELETE", "/api/agents/me/tools/{tool_id}"):
        Rule("agent.tool_deleted", "agent", "tool:{tool_id}"),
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
    # Owner model setup: bodies carry API keys (and, for "Other", a custom URL).
    # They are never an audit detail; only the model status is owner-visible.
    "POST /api/model/test": "read-only connection test; the API key never enters the activity log",
    "POST /api/model/save": "owner model setup; the API key and custom URL never enter the activity log",
    "POST /api/model/voice/save": "voice credentials; API keys never enter the activity log",
    "POST /api/model/catalog": "read-only model list fetch; credentials stay out of activity log",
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

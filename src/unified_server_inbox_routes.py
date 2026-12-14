"""Human Inbox stateless (Supabase + Meta Cloud API).

Kontrak HTTP luar dipertahankan semirip mungkin dengan versi container: daftar
percakapan, riwayat pesan, balas staf, ambil alih / kembalikan ke AI, saklar AI
per percakapan, consent, dan status. Yang **dihapus**: binding `wa_identity`
(DOM/Playwright), proxy ke container tenant, rekonsiliasi dual-writer, dan
antrean SQLite lokal.

Semua query diskalakan per tenant dan setiap balasan staf melewati
:func:`src.inbox_wa.send_staff_reply` (adapter WhatsApp resmi + jendela 24 jam).

Split layout (``src/routes/inbox/``), imported in this order:

  common         identity/scope seams, channel + readiness guards
  consent        /consent, /consent/revoke, /consent/revocation-state
  status         /status, /capabilities
  conversations  /conversations, /messages
  controls       mode/reply/ai-switch/channels/state/assign/reconcile
  leads          Sales Lite: GET /api/inbox?lead_tag=…, PATCH …/lead-tag,
                 POST …/lead-triage

The parts are ordinary modules; this module imports them in registration order
and re-exports every name, so it stays the single public namespace.  Handlers
that must honour a monkeypatch made here read the name from this module at call
time (``import src.unified_server_inbox_routes as _facade``), which keeps the
patch seams working while the code itself lives in a real module.
"""

from __future__ import annotations

# Imported in registration order: each module attaches its routes to the shared
# ``router`` at import time, so route order is the order below.
from src.routes.inbox.common import (  # noqa: F401 - re-exported namespace
    APIRouter,
    HTTPException,
    Request,
    TenantResolutionError,
    _channel,
    _consent_activation,
    _inbox_ready,
    _owner,
    _sub_from_request,
    _tenant,
    _tenant_scope,
    ai_inbox_consent,
    inbox_wa,
    os,
    resolve_tenant_strict,
    router,
)
from src.routes.inbox.consent import (  # noqa: F401 - re-exported namespace
    BaseModel,
    ConsentAcceptance,
    ConsentRevocation,
    Field,
    StrictBool,
    accept_consent,
    consent_notice,
    revocation_state,
    revoke_consent,
)
from src.routes.inbox.status import (  # noqa: F401 - re-exported namespace
    _runtime_health,
    capabilities,
    channel_catalog,
    gate,
    inbox_status,
)
from src.routes.inbox.conversations import (  # noqa: F401 - re-exported namespace
    Any,
    Mapping,
    _contact_title,
    _conversation_item,
    conversations,
    lifecycle,
    messages,
    normalize_handoff_reason,
)
from src.routes.inbox.controls import (  # noqa: F401 - re-exported namespace
    AiSwitch,
    Assignment,
    ModeChange,
    Reconciliation,
    StaffReply,
    StateChange,
    _conversation_response,
    _resolve_thread,
    ai_switch,
    assign_conversation,
    change_mode,
    change_state,
    channels,
    pending_unknown,
    reconcile,
    staff_reply,
    uuid,
)
from src.routes.inbox.leads import (  # noqa: F401 - re-exported namespace
    LeadTagChange,
    LeadTriageRequest,
    change_lead_tag,
    inbox_list,
    triage_lead,
)

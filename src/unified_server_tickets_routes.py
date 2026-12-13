# src/unified_server_tickets_routes.py
"""PR-1: /api/tickets/* FastAPI routes. Extracted to avoid bloating unified_server.

N02 (24 Okt 2026): tindakan staf Confirm/Follow-up → intent pesan WhatsApp
durable+idempotent → dikirim worker sender via sesi WA tenant. Kontrak:
runs/N02-TICKET-WHATSAPP/contracts.md. Host = jalur staf (proxy ke container
bila termap); container = pelaksana (addressing by call_id — id tiket host ≠
container). Status transport: pending → sent | failed | unknown; `sent` = klik
kirim WA Web selesai (bukan bukti diterima handset); `unknown` tidak pernah
di-resend otomatis.

Split layout (``src/routes/tickets/``), imported in this order:

  common    tenant/locale helpers, ops events, staff proxy seams
  schemas   request bodies
  crud      /api/tickets list, create, detail, replay, delete, follow-ups
  intents   WhatsApp intent creation and draft payloads (N02)
  actions   container-addressed /actions/* endpoints
  staff     staff-facing /{ticket_id}/wa-* endpoints

The parts are ordinary modules; this module imports them in registration order
and re-exports every name, so it stays the single public namespace.  Handlers
that must honour a monkeypatch made here read the name from this module at call
time (``import src.unified_server_tickets_routes as _facade``), which keeps the
patch seams working while the code itself lives in a real module.
"""

from __future__ import annotations

# Imported in registration order: each module attaches its routes to the shared
# ``router`` at import time, so route order is the order below.
from src.routes.tickets.common import (  # noqa: F401 - re-exported namespace
    APIRouter,
    HTTPException,
    Request,
    _MAX_WA_MESSAGE_LEN,
    _WA_ACTIONS,
    _emit_ops_event,
    _intent_payload,
    _local_fallback_allowed,
    _proxied_json,
    _proxied_response,
    _proxy_tenant_wa,
    _recipient_of,
    _reviewed_message,
    _sender_info,
    _tenant_locale,
    _ticket_for_staff_or_404,
    _ticket_source,
    _wa_staff_email,
    normalize_locale,
    os,
    router,
    storage,
    sys,
    twa,
)
from src.routes.tickets.schemas import (  # noqa: F401 - re-exported namespace
    Any,
    BaseModel,
    CreateTicketBody,
    ManualCallFollowupBody,
    TicketSourceBody,
    TicketStateBody,
    UpdateTicketBody,
    WaIntentBody,
    WaIntentContainerBody,
    WaIntentContainerResolveBody,
    WaIntentContainerReviseBody,
    WaIntentResolveBody,
    WaIntentReviseBody,
)
from src.routes.tickets.crud import (  # noqa: F401 - re-exported namespace
    _create,
    _manual_followup_payload,
    _update,
    _update_local,
    create,
    delete,
    get_one,
    list_manual_call_followups,
    list_tickets,
    load_profile,
    record_manual_call_followup,
    replay,
    update,
)
from src.routes.tickets.intents import (  # noqa: F401 - re-exported namespace
    _create_intent_local,
    _customer_last_message_at,
    _draft_payload,
    json,
)
from src.routes.tickets.actions import (  # noqa: F401 - re-exported namespace
    container_ticket_delete,
    container_ticket_state,
    wa_draft_container,
    wa_intent_container_create,
    wa_intent_container_list,
    wa_intent_container_resolve,
    wa_intent_container_revise,
)
from src.routes.tickets.staff import (  # noqa: F401 - re-exported namespace
    wa_draft,
    wa_intent_resolve,
    wa_intent_revise,
    wa_intents_create,
    wa_intents_list,
)
from src.tenant_scope import resolve_tenant  # noqa: F401 - re-exported namespace

# Pydantic bakes the resolved annotation objects into a model's ``__signature__``.
# When the parts were executed in this module's namespace, a model in one part
# reported this module as its home in that signature; keep that introspection
# stable now that the classes live in a real submodule.
for _name, _value in list(globals().items()):
    if isinstance(_value, type) and _value.__module__.startswith("src.routes.tickets."):
        _value.__module__ = __name__
del _name, _value

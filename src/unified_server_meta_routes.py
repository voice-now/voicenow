"""Callback Cloud API Meta + status kanal resmi untuk owner (stateless D-24).

Tidak ada lagi endpoint jembatan container (`/internal/tenant/*`), tidak ada
kontrol cutover QR (`start-validation`/`promote`/`restore-qr`), dan tidak ada
rekonsiliasi dual-writer. Satu webhook terverifikasi, satu status kanal, satu
katalog kanal, dan satu daftar pekerjaan staf yang menunggu.

Split layout (``src/unified_server_meta_routes_parts/``), imported in this order:

  common   router, auth helpers, webhook URL/secret resolution, Graph transport
  byo      BYO credential save/verify and the structured setup report endpoints
  panel    provider/channel status panel and the Meta webhook callback
  hub      optional Hub-forwarded binding + owner handoff link

This module is a monkeypatch seam: tests patch ``_owner``, ``_actor``,
``_graph_transport``, ``_fetch_phone_profile``, ``get_registry``,
``meta_channel`` and ``meta_webhook_tokens`` on this path.  The parts are
ordinary modules; this module imports them in registration order and re-exports
every name.  A call site that must honour a patch made here reads the name from
this module at call time (``import src.unified_server_meta_routes as _facade``),
which keeps the seams working while the code itself lives in a real module.
"""

from __future__ import annotations

# Imported in registration order: each module attaches its routes to the shared
# ``router`` at import time, so route order is the order below.
from src.unified_server_meta_routes_parts.common import (  # noqa: F401 - re-exported namespace
    APIRouter,
    Any,
    GRAPH_DEFAULT_VERSION,
    HTTPException,
    JSONResponse,
    MAX_WEBHOOK_BYTES,
    PROVIDER_ENV_HINTS,
    Request,
    _actor,
    _app_secret_configured,
    _configured_public_base_url,
    _fetch_phone_profile,
    _graph_transport,
    _handshake_token_valid,
    _json_object,
    _owner,
    _public_base_url,
    _raw_body,
    _verify_token,
    _verify_token_check,
    _webhook_env_ready,
    _webhook_secret,
    _webhook_tenant,
    _webhook_token_payload,
    _webhook_url,
    hmac,
    httpx,
    log,
    logging,
    meta_channel,
    meta_webhook_tokens,
    onboarding,
    os,
    resolve_staff_access,
    router,
)
from src.providers.registry import get_registry  # noqa: F401 - re-exported namespace
from src.unified_server_meta_routes_parts.byo import (  # noqa: F401 - re-exported namespace
    _setup_report,
    _setup_response,
    _webhook_setup,
    byo_save,
    byo_verify,
    meta_graph_setup,
    meta_graph_status,
    verify_meta_setup,
)
from src.unified_server_meta_routes_parts.messenger import (  # noqa: F401 - re-exported namespace
    messenger_save,
    messenger_status,
    messenger_verify,
)
from src.unified_server_meta_routes_parts.instagram import (  # noqa: F401 - re-exported namespace
    instagram_save,
    instagram_status,
    instagram_verify,
)
from src.unified_server_meta_routes_parts.panel import (  # noqa: F401 - re-exported namespace
    PlainTextResponse,
    channel_catalog,
    channels,
    gate,
    inbox_wa,
    json,
    meta_events,
    meta_hub,
    meta_voice,
    pending,
    providers_status,
    rotate_webhook_token,
    status,
    verify_callback,
    webhook,
    webhook_token,
)
from src.unified_server_meta_routes_parts.hub import (  # noqa: F401 - re-exported namespace
    hub_bind,
    hub_handoff,
    hub_social_disconnect,
    hub_social_status,
)

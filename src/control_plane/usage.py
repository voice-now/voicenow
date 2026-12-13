"""Usage metering relay: channels -> control plane -> ``usage_events``.

The relay stores append-only voice seconds per tenant; the self-hosted usage
module derives usage units (``ceil(seconds / 3)``) from the same rows on read,
so metering and the usage limit never disagree.

POST /control/v1/usage  (machine-to-machine, ingest key - NOT JWT)
  Auth: Authorization: Bearer <raw-key>, compared in constant time against
        ``EVENT_INGEST_TOKEN``; the tenant named in the payload must exist.
  Payload: {tenant_id, call_id, seconds, kind?, reported_at?} or an array.
  Relay: INSERT into public.usage_events through the shared SQL transport.
  When the database is unreachable: append to cache/usage_spool.jsonl (JSONL)
        and return 202 {queued: n}.

Flush: drains the spool into usage_events (delete-after-success). A retried
  relay is idempotent thanks to the partial unique index on
  ``(tenant_id, call_id, kind)`` for ``kind = 'call_seconds'``.

Usage:
  python -m src.control_plane.usage flush

Split layout (``src/control_plane/parts/usage/``), imported in this order:

  config          runtime config, ``_is_db_unreachable`` and the spool path
  auth            the ingest key check
  metering        payload validation, the idempotent insert and the spool
  ingest_routes   POST /tickets, POST /calls (container → host relay)
  usage_routes    POST /usage and the protected flush/spool routes
  cli             ``python -m src.control_plane.usage``

The import order is load-bearing: ``ingest_routes`` creates the router and the
later parts register their routes on it.

This module is a monkeypatch seam: tests and the ticket relay patch
``_verify_ingest_key`` and ``_psql`` on this path. The parts therefore resolve
both names through this module at call time, never at import time, and every
name is re-exported here unchanged.
"""
from __future__ import annotations

# config
from src.control_plane.parts.usage.config import (
    SPOOL_PATH,
    _UUID_RE,
    _is_db_unreachable,
    _psql,
    _psql_service,
    logger,
)

# auth
from src.control_plane.parts.usage.auth import _hash_key, _verify_ingest_key

# metering
from src.control_plane.parts.usage.metering import (
    _append_spool,
    _insert_events,
    _normalize_payload,
    _sql_escape,
    flush_spool,
)

# ingest_routes
from src.control_plane.parts.usage.ingest_routes import (
    _CALL_ID_RE,
    _FOLLOWUP_RELAY_READY,
    _VERTICAL_RE,
    post_call,
    post_ticket,
    router,
)

# usage_routes
from src.control_plane.parts.usage.usage_routes import (
    _check_ingest_token,
    get_spool,
    ingest_default_token_refusal,
    post_flush,
    post_usage,
)

# cli
from src.control_plane.parts.usage.cli import _cli_flush, _cli_spool, main

__all__ = [
    "SPOOL_PATH",
    "_CALL_ID_RE",
    "_FOLLOWUP_RELAY_READY",
    "_UUID_RE",
    "_VERTICAL_RE",
    "_append_spool",
    "_check_ingest_token",
    "_cli_flush",
    "_cli_spool",
    "_hash_key",
    "_insert_events",
    "_is_db_unreachable",
    "_normalize_payload",
    "_psql",
    "_psql_service",
    "_sql_escape",
    "_verify_ingest_key",
    "flush_spool",
    "get_spool",
    "ingest_default_token_refusal",
    "logger",
    "main",
    "post_call",
    "post_flush",
    "post_ticket",
    "post_usage",
    "router",
]

if __name__ == "__main__":  # python -m src.control_plane.usage flush
    raise SystemExit(main())

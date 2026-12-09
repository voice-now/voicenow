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

Split layout (``src/control_plane/parts/usage/``), loaded in this order by
``src/_source_parts.py``:

  config          runtime config, ``_is_db_unreachable`` and the spool path
  auth            the ingest key check
  metering        payload validation, the idempotent insert and the spool
  ingest_routes   POST /tickets, POST /calls (container → host relay)
  usage_routes    POST /usage and the protected flush/spool routes
  cli             ``python -m src.control_plane.usage``

This module is a monkeypatch seam: tests and the ticket relay patch
``_verify_ingest_key`` and ``_psql`` on this path. The parts are executed into
this module's namespace, not imported as submodules, so every call site keeps
reading the patched name, ``from src.control_plane.usage import ...`` and
``dir()`` stay unchanged.
"""
from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/usage",
    ("config", "auth", "metering", "ingest_routes", "usage_routes", "cli"),
)

del load_parts

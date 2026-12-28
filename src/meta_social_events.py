"""Ingest Messenger (Meta Page) webhooks → shared runtime → Human Inbox.

The router verifies ``X-Hub-Signature-256`` before this module runs. Each Page
``entry`` resolves to the tenant that owns that Page in
``public.channel_bindings``; the shared Messenger adapter normalizes text
messages and staff echoes, and the existing runtime handles dedup, Human Inbox
storage, optional AI and handoff.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Mapping

from src import meta_social_channel, meta_runtime
from src.channels.messenger import ADAPTER

log = logging.getLogger(__name__)

_ASSET_RE = re.compile(r"[0-9]{1,32}")


async def ingest_async(body: Mapping[str, Any]) -> dict[str, Any]:
    """Process one verified ``object=page`` webhook delivery."""
    results: list[dict[str, Any]] = []
    entries = body.get("entry") if isinstance(body, Mapping) else None
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, Mapping):
            continue
        page_id = str(entry.get("id") or "").strip()
        if not _ASSET_RE.fullmatch(page_id):
            continue
        tenant = meta_social_channel.tenant_for_asset("messenger", page_id)
        if not tenant:
            continue
        try:
            parsed = ADAPTER.parse(
                {"object": "page", "entry": [dict(entry)]}, tenant_id=tenant
            )
            outcomes = await meta_runtime.process_events(tenant, parsed.events)
            results.append(
                {
                    "channel": "messenger",
                    "tenant_id": tenant,
                    "events": [outcome.to_payload() for outcome in outcomes],
                    "pending": [],
                    "unsupported": list(parsed.unsupported),
                    "contacts": [],
                }
            )
        except Exception as exc:  # noqa: BLE001 — one entry fails without breaking the batch
            log.warning("messenger webhook entry could not be processed (%s)", type(exc).__name__)
            results.append(
                {"channel": "messenger", "tenant_id": tenant, "error": type(exc).__name__}
            )
    return {"received": True, "results": results}


__all__ = ["ingest_async"]

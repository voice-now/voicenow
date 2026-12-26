"""Ingest Messenger (Meta Page) and Instagram DM webhooks → runtime → Inbox.

The router verifies ``X-Hub-Signature-256`` before this module runs. Each
``entry`` resolves to the tenant that owns that Page/Instagram asset in
``public.channel_bindings``; the shared Meta-social adapter normalizes text
messages and staff echoes, and the existing runtime handles dedup, Human Inbox
storage, optional AI and handoff.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Mapping

from src import meta_social_channel, meta_runtime
from src.channels.instagram import ADAPTER as INSTAGRAM_ADAPTER
from src.channels.messenger import ADAPTER as MESSENGER_ADAPTER

log = logging.getLogger(__name__)

_ASSET_RE = re.compile(r"[0-9]{1,32}")
_SOCIAL_OBJECTS: dict[str, tuple[str, str, Any]] = {
    "page": ("messenger", "page", MESSENGER_ADAPTER),
    "instagram": ("instagram", "instagram", INSTAGRAM_ADAPTER),
}


async def ingest_async(body: Mapping[str, Any]) -> dict[str, Any]:
    """Process one verified ``object=page`` or ``object=instagram`` delivery."""
    if not isinstance(body, Mapping):
        return {"received": True, "results": []}
    config = _SOCIAL_OBJECTS.get(str(body.get("object") or ""))
    if config is None:
        return {"received": True, "results": []}
    channel, object_name, adapter = config
    results: list[dict[str, Any]] = []
    entries = body.get("entry")
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, Mapping):
            continue
        asset_id = str(entry.get("id") or "").strip()
        if not _ASSET_RE.fullmatch(asset_id):
            continue
        tenant = meta_social_channel.tenant_for_asset(channel, asset_id)
        if not tenant:
            continue
        try:
            parsed = adapter.parse(
                {"object": object_name, "entry": [dict(entry)]}, tenant_id=tenant
            )
            outcomes = await meta_runtime.process_events(tenant, parsed.events)
            results.append(
                {
                    "channel": channel,
                    "tenant_id": tenant,
                    "events": [outcome.to_payload() for outcome in outcomes],
                    "pending": [],
                    "unsupported": list(parsed.unsupported),
                    "contacts": [],
                }
            )
        except Exception as exc:  # noqa: BLE001 — one entry fails without breaking the batch
            log.warning(
                "%s webhook entry could not be processed (%s)",
                channel,
                type(exc).__name__,
            )
            results.append({"channel": channel, "tenant_id": tenant, "error": type(exc).__name__})
    return {"received": True, "results": results}


__all__ = ["ingest_async"]

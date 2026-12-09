"""``verify_setup``: one structured, secret-free setup report.

One responsibility per module; see :mod:`src.meta_graph_setup`.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

import httpx

from .checks import (
    _blocking,
    _check_numbers,
    _check_phone,
    _check_subscription,
    _checked_at,
    _graph_id,
    _network_step,
)
from .client import MetaGraphClient

def verify_setup(
    *,
    waba_id: str,
    phone_number_id: str,
    token: str,
    app_id: str | None = None,
    subscribe: bool = True,
    version: str | None = None,
    base_url: str | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run the setup checks and return one structured, secret-free report.

    ``subscribe=True`` (the Verify connection action) also calls
    ``POST /{waba_id}/subscribed_apps``; ``subscribe=False`` (the read-only
    ``graph-status`` poll) only reads. Both are idempotent: re-running them
    returns the same report apart from ``checked_at``.
    """
    waba = _graph_id(waba_id, "waba_id")
    phone = _graph_id(phone_number_id, "phone_number_id")
    client = MetaGraphClient(
        token,
        version=version,
        base_url=base_url,
        transport=transport,
        sleep=sleep,
    )
    subscription = _check_subscription(client, waba, app_id, subscribe=subscribe)
    blocker = _blocking(subscription)
    numbers = _check_numbers(client, waba, phone, blocker)
    phone_number = _check_phone(client, phone, numbers, blocker)
    network = _network_step(client)
    steps = {
        "network": network,
        "subscription": subscription,
        "phone_numbers": numbers,
        "phone_number": phone_number,
    }
    return {
        # `ok` covers the Graph checks only; webhook readiness is added by the route.
        "ok": all(step["ok"] for step in steps.values()),
        "checked_at": _checked_at(now),
        "graph_version": client.version,
        **steps,
    }

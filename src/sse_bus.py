"""Shared SSE bus — bounded per-subscriber queues + ContextVar test isolation.

Extracted from unified_server.py:153-190 & dashboard_server.py:251-312.
Both servers `from src.sse_bus import push_event`.

push_event never silently drops for call path — logs warning if queue unavailable.
SSE consumers use the bus; t_audio_out stays immediate (not buffered here).

Uses queue.Queue (thread-safe, sync callers like webrtc_bridge worker).
Explicit queues and ContextVar are retained for existing fixture callers.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import os
import queue
import threading
from datetime import datetime, timezone
from collections.abc import Callable
from typing import Any, AsyncGenerator

from fastapi import Request
from fastapi.responses import StreamingResponse

logger = logging.getLogger(__name__)

# CORS origins — centralized env handling per task 24 (unified_server imports from here)
def get_cors_origins() -> list[str]:
    raw = os.environ.get(
        "DASHBOARD_CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001",
    )
    return [o.strip() for o in raw.split(",") if o.strip()] if raw else []


CORS_ORIGINS = get_cors_origins()

# Legacy queue retained for direct readers and ContextVar fixtures. Live HTTP
# subscribers use separate bounded queues below.
_queues: dict[int, queue.Queue[Any]] = {}
_queues_lock = threading.Lock()
_subscriptions: dict[queue.Queue[Any], str | None] = {}
_subscriptions_lock = threading.Lock()
_queue_ctx: contextvars.ContextVar[queue.Queue[Any] | None] = contextvars.ContextVar(
    "_sse_queue_ctx", default=None
)


def _get_queue() -> queue.Queue[Any]:
    """Return the SSE queue. ContextVar isolation takes precedence."""
    ctx_q = _queue_ctx.get()
    if ctx_q is not None:
        return ctx_q
    # Shared global queue (key 0) — same across threads/event-loops.
    # TEL-01: bounded — tanpa konsumen /api/calls/live (mis. container tenant),
    # antrean tak berbatas tumbuh diam-diam di RAM 1g container.
    with _queues_lock:
        q_opt: queue.Queue[Any] | None = _queues.get(0)
        if q_opt is None:
            try:
                max_events = max(10, int(os.environ.get("SSE_BUS_MAX_EVENTS", "2000")))
            except ValueError:
                max_events = 2000
            q_opt = queue.Queue(maxsize=max_events)
            _queues[0] = q_opt
        return q_opt


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def enrich_event(
    evt: dict[str, Any],
    *,
    turn_id: str | None = None,
    seq_fn: Callable[[], int] | None = None,
    source: str | None = None,
    call_id: str | None = None,
) -> dict[str, Any]:
    """Single event enricher — adds turn_id/seq/source/call_id if missing."""
    if "turn_id" not in evt and turn_id:
        evt["turn_id"] = turn_id
    if "seq" not in evt and seq_fn is not None:
        try:
            evt["seq"] = seq_fn()
        except Exception:
            pass
    if source is not None:
        evt.setdefault("source", source)
    if call_id is not None:
        evt.setdefault("call_id", call_id)
    return evt


def push_event(evt: dict[str, Any]) -> None:
    """Push event to SSE bus. Logs warning if queue unavailable (no silent drop).

    Safe from sync context (worker thread, FastAPI threadpool, tests).
    """
    evt.setdefault("ts", _now_iso())
    try:
        q = _get_queue()
        try:
            q.put_nowait(evt)
        except queue.Full:
            # TEL-01: bus dibatasi — buang event TERLUKA (terbaik untuk tampilan
            # live), jangan tumbuh tanpa batas saat tak ada konsumen.
            try:
                q.get_nowait()
                q.put_nowait(evt)
            except (queue.Empty, queue.Full):
                pass
            logger.warning("sse_bus: queue penuh — event terluang dibuang %r", evt.get("type"))
    except Exception as exc:  # pragma: no cover — defensive
        logger.warning("sse_bus: push_event failed, dropping event %r: %s", evt.get("type"), exc)
        # Also print to stderr for visibility when no logger handler configured
        import sys

        print(f"[sse_bus] push_event warning: dropping {evt.get('type')!r}: {exc}", file=sys.stderr)

    # A separate bounded queue per live listener prevents one tenant or browser
    # tab from consuming another listener's event. Publish only within scope.
    with _subscriptions_lock:
        for subscriber, tenant in _subscriptions.items():
            if tenant is not None and evt.get('tenant_id') != tenant:
                continue
            try:
                subscriber.put_nowait(evt)
            except queue.Full:
                try:
                    subscriber.get_nowait()
                    subscriber.put_nowait(evt)
                except (queue.Empty, queue.Full):
                    pass
                logger.warning("sse_bus: subscriber queue full; oldest event dropped")


def set_queue_for_context(q: queue.Queue[Any] | None) -> contextvars.Token[queue.Queue[Any] | None]:
    """Test/helper: isolate a queue via ContextVar. Returns token to reset."""
    return _queue_ctx.set(q)


def reset_queue_for_context(token: contextvars.Token[queue.Queue[Any] | None]) -> None:
    """Reset ContextVar after set_queue_for_context."""
    _queue_ctx.reset(token)


def clear_queues() -> None:
    """Drain and clear global queues (test helper)."""
    with _queues_lock:
        for q in _queues.values():
            while True:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break
        _queues.clear()
    # also clear ContextVar isolation
    _queue_ctx.set(None)


def _token_deadline(request: Request) -> float | None:
    """exp of the verified JWT that opened this stream (set by the JWT middleware)."""
    try:
        claims = getattr(request.state, "jwt_claims", None)
    except Exception:
        return None
    exp = claims.get("exp") if isinstance(claims, dict) else None
    return float(exp) if isinstance(exp, (int, float)) else None


async def _event_stream(request: Request, q: queue.Queue[Any], allowed_tenant: str | None = None) -> AsyncGenerator[str, None]:
    """Poll queue.Queue from asyncio without blocking the loop.

    Review B6: a stream ends when the token that opened it expires, so "sign out
    everywhere" also ends live streams within the token lifetime (a signed-in client
    reconnects with its refreshed token; a signed-out one cannot)."""
    import time as _time

    loop = asyncio.get_running_loop()
    deadline = _token_deadline(request)
    while True:
        if deadline is not None and _time.time() >= deadline:
            return
        try:
            evt = None
            for _ in range(150):  # 150 * 0.1 = 15s
                try:
                    evt = await loop.run_in_executor(None, lambda: q.get(timeout=0.1))
                    break
                except queue.Empty:
                    try:
                        if await asyncio.wait_for(request.is_disconnected(), timeout=0.01):
                            return
                    except asyncio.TimeoutError:
                        pass
                    continue
            if evt is None:
                yield ": heartbeat\n\n"
                continue
        except asyncio.CancelledError:
            return
        try:
            if await asyncio.wait_for(request.is_disconnected(), timeout=0.01):
                return
        except asyncio.TimeoutError:
            pass
        if allowed_tenant is not None:
            # Never broadcast tenantless/default legacy payloads to a real
            # tenant. They may contain another customer's ticket or transcript.
            if not isinstance(evt, dict) or evt.get("tenant_id") != allowed_tenant:
                continue
        yield f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"


async def _subscription_stream(request: Request, allowed_tenant: str | None = None) -> AsyncGenerator[str, None]:
    try:
        limit = max(10, int(os.environ.get("SSE_BUS_MAX_EVENTS", "2000")))
    except ValueError:
        limit = 2000
    subscriber: queue.Queue[Any] = queue.Queue(maxsize=limit)
    with _subscriptions_lock:
        _subscriptions[subscriber] = allowed_tenant
    try:
        async for chunk in _event_stream(request, subscriber, allowed_tenant=allowed_tenant):
            yield chunk
    finally:
        with _subscriptions_lock:
            _subscriptions.pop(subscriber, None)


def sse_response(request: Request, q: queue.Queue[Any] | None = None, allowed_tenant: str | None = None) -> StreamingResponse:
    """Create StreamingResponse for SSE from the bus."""
    stream = _event_stream(request, q, allowed_tenant=allowed_tenant) if q is not None else _subscription_stream(request, allowed_tenant)
    return StreamingResponse(stream, media_type="text/event-stream")

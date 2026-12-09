"""Server-sent delivery broker for visitors (dulu di :mod:`src.webchat`)."""

from __future__ import annotations

import asyncio
import threading
import time
from collections import deque
from datetime import datetime, timezone
from itertools import count
from typing import Any, AsyncGenerator

from src.webchat.constants import NEUTRAL_REPLY, STREAM_BUFFER_SIZE


# ---------------------------------------------------------------------------
# Server-sent delivery broker
# ---------------------------------------------------------------------------


_SEQ = count(1)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class StreamBroker:
    """Per-conversation fan-out with a short replay buffer.

    The widget opens the stream before it posts a message, but a reconnect or a
    slow subscriber must still see the reply. Every event is therefore kept in
    a bounded buffer, and ``subscribe(since=...)`` replays what was missed.
    """

    def __init__(self, buffer_size: int = STREAM_BUFFER_SIZE) -> None:
        self._buffer_size = buffer_size
        self._lock = threading.Lock()
        self._buffers: dict[str, deque[dict[str, Any]]] = {}
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}

    def publish(
        self,
        conversation: str,
        *,
        sender: str,
        text: str,
        status: str = "sent",
        provider_message_id: str | None = None,
    ) -> dict[str, Any]:
        # Time-based ids stay monotonic across a process restart, so a widget
        # that persisted a Last-Event-ID never skips new events after a deploy.
        event_id = int(time.time() * 1000) * 1000 + (next(_SEQ) % 1000)
        event = {
            "id": event_id,
            "type": "message",
            "conversation_id": conversation,
            "sender": sender,
            "text": text,
            "status": status,
            "provider_message_id": provider_message_id,
            "created_at": _now_iso(),
        }
        with self._lock:
            buffer = self._buffers.setdefault(conversation, deque(maxlen=self._buffer_size))
            buffer.append(event)
            subscribers = list(self._subscribers.get(conversation, ()))
        for subscriber in subscribers:
            try:
                subscriber.put_nowait(event)
            except asyncio.QueueFull:
                try:
                    subscriber.get_nowait()
                    subscriber.put_nowait(event)
                except (asyncio.QueueEmpty, asyncio.QueueFull):  # pragma: no cover
                    pass
            except RuntimeError:  # pragma: no cover - queue bound to another loop
                continue
        return event

    async def subscribe(
        self, conversation: str, *, since: int | None = None
    ) -> AsyncGenerator[dict[str, Any], None]:
        subscriber: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
        with self._lock:
            self._subscribers.setdefault(conversation, set()).add(subscriber)
            replay = list(self._buffers.get(conversation, ()))
        try:
            last = since or 0
            for event in replay:
                if int(event["id"]) > last:
                    yield event
                    last = int(event["id"])
            while True:
                try:
                    event = await asyncio.wait_for(subscriber.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield {"type": "heartbeat"}
                    continue
                if int(event["id"]) <= last:
                    continue
                last = int(event["id"])
                yield event
        finally:
            with self._lock:
                group = self._subscribers.get(conversation)
                if group is not None:
                    group.discard(subscriber)
                    if not group:
                        self._subscribers.pop(conversation, None)

    def reset(self) -> None:
        """Test helper."""
        with self._lock:
            self._buffers.clear()
            for group in self._subscribers.values():
                for subscriber in group:
                    while True:
                        try:
                            subscriber.get_nowait()
                        except asyncio.QueueEmpty:
                            break
            self._subscribers.clear()


BROKER = StreamBroker()


def deliver(
    conversation: str,
    text: str,
    *,
    sender: str = "ai",
    status: str = "sent",
    provider_message_id: str | None = None,
) -> dict[str, Any]:
    """Publish a reply to the visitor stream and return the stored event."""
    return BROKER.publish(
        conversation,
        sender=sender,
        text=text,
        status=status,
        provider_message_id=provider_message_id,
    )


def deliver_blocked(tenant_id: str, conversation: str, event_id: str, reason: str) -> None:
    """Neutral visitor message + a blocked inbox row carrying the handoff reason.

    The visitor never sees the gate reason; staff see it on the thread
    (``handoff_reason``) and on the blocked row (``provider_error``).
    """
    event = deliver(conversation, NEUTRAL_REPLY, sender="ai", status="blocked")
    try:
        from src import inbox_wa

        inbox_wa.record_outbound(
            tenant_id,
            conversation=conversation,
            text=NEUTRAL_REPLY,
            sender="ai",
            idempotency_key=f"blocked:{event_id}",
            status="blocked",
            provider_message_id=f"web-{event['id']}",
            provider_error=str(reason or "handoff")[:200],
            channel="webchat",
        )
    except Exception:  # noqa: BLE001 - delivery must not depend on the inbox row
        import logging

        logging.getLogger(__name__).warning("webchat blocked reply was not persisted")

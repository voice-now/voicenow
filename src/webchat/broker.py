"""Server-sent delivery broker for visitors (dulu di :mod:`src.webchat`).

Delivery is deliberately split in two layers:

* :class:`StreamBroker` is the in-process fan-out (per-conversation replay
  buffer plus one bounded queue per SSE subscriber). It is unchanged for a
  single-worker install.
* A pluggable :class:`BusBackend` carries each event to the *other* workers.
  The default :class:`MemoryBusBackend` is a no-op transport, because the local
  broker already delivered the event. ``SSE_BUS_BACKEND=postgres`` selects
  :class:`PostgresNotifyBackend`, which publishes ``NOTIFY`` on
  ``WEBCHAT_NOTIFY_CHANNEL`` (default ``voicenow_webchat_events``) and LISTENs
  in a daemon thread, so a widget connected to worker A still sees a reply that
  worker B produced.

The Postgres transport fails open: local delivery happens first and a publish
or LISTEN failure only logs a warning, keeps a bounded replay queue, and retries
when the connection returns. No Redis, and no new dependency (``psycopg`` is
already required by the control plane).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from itertools import count
from typing import Any, AsyncGenerator

from src.webchat.constants import NEUTRAL_REPLY, STREAM_BUFFER_SIZE

logger = logging.getLogger(__name__)

#: Selects the cross-worker transport: ``memory`` (default) or ``postgres``.
BUS_BACKEND_ENV_VAR = "SSE_BUS_BACKEND"

#: PostgreSQL DSN for the cross-worker transport.
BUS_DSN_ENV_VAR = "SSE_BUS_DSN"

#: Optional channel name override for the web-chat transport.
BUS_CHANNEL_ENV_VAR = "WEBCHAT_NOTIFY_CHANNEL"

DEFAULT_BUS_CHANNEL = "voicenow_webchat_events"
DEFAULT_BUS_BACKEND = "memory"
BUS_BACKENDS = ("memory", "postgres")

#: ``NOTIFY`` payloads above this stay local (Postgres rejects > 8000 bytes).
MAX_NOTIFY_PAYLOAD_BYTES = 7800

#: How many undeliverable payloads the fallback queue keeps for replay.
DEFAULT_REPLAY_SIZE = 256

_POSTGRES_SCHEMES = ("postgresql://", "postgres://")
_CHANNEL_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


# ---------------------------------------------------------------------------
# Cross-worker transport seam
# ---------------------------------------------------------------------------


def is_postgres_uri(value: Any) -> bool:
    """True when ``value`` is a PostgreSQL connection URI."""
    return str(value or "").strip().lower().startswith(_POSTGRES_SCHEMES)


def notify_channel(value: str | None = None) -> str:
    """A safe ``NOTIFY`` channel identifier; invalid values fall back."""
    raw = (value or os.environ.get(BUS_CHANNEL_ENV_VAR, "") or DEFAULT_BUS_CHANNEL).strip().lower()
    if _CHANNEL_RE.match(raw):
        return raw
    logger.warning(
        "webchat bus: invalid notify channel %r; using %s", raw, DEFAULT_BUS_CHANNEL
    )
    return DEFAULT_BUS_CHANNEL


def encode_notify_payload(event: Mapping[str, Any], *, origin: str) -> str:
    """Frame one event for ``NOTIFY``: ``{"v": 1, "origin": ..., "event": ...}``.

    The origin lets the publishing worker ignore the notification it receives
    on its own LISTEN connection, so a local event is never delivered twice.
    """
    return json.dumps(
        {"v": 1, "origin": origin, "event": dict(event)},
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )


def decode_notify_payload(payload: Any) -> tuple[str, dict[str, Any]]:
    """Decode a framed notification; raises ``ValueError`` for a bad frame."""
    if isinstance(payload, (bytes, bytearray, memoryview)):
        payload = bytes(payload).decode("utf-8")
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError("notification payload is not an object")
    event = data.get("event")
    if not isinstance(event, dict):
        raise ValueError("notification payload has no event object")
    origin = data.get("origin")
    return (origin if isinstance(origin, str) else ""), event


class BusBackend:
    """Transport contract for carrying one event to other workers.

    ``publish`` is called after the local broker already delivered the event,
    so an implementation must not fan out locally. ``subscribe`` handlers are
    called only for events that arrived from another worker.
    """

    name = "memory"

    def start(self) -> None:
        """Start any listener machinery (idempotent)."""

    def stop(self) -> None:
        """Stop listener machinery and release connections."""

    def close(self) -> None:
        """Alias for :meth:`stop`; tests and shutdown use either."""
        self.stop()

    def publish(self, event: Mapping[str, Any]) -> None:
        raise NotImplementedError

    def subscribe(self, handler: Callable[[dict[str, Any]], None]) -> None:
        raise NotImplementedError


class MemoryBusBackend(BusBackend):
    """In-process transport: every worker is the same worker.

    Publishing is intentionally a no-op; :class:`StreamBroker` already wrote to
    its buffer and subscriber queues. The handler list exists so code paths and
    tests can treat both backends the same way.
    """

    name = "memory"

    def __init__(self) -> None:
        self._handlers: list[Callable[[dict[str, Any]], None]] = []
        self._lock = threading.Lock()

    def subscribe(self, handler: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            if handler not in self._handlers:
                self._handlers.append(handler)

    def publish(self, event: Mapping[str, Any]) -> None:
        return None

    def stop(self) -> None:
        with self._lock:
            self._handlers.clear()


class PostgresNotifyBackend(BusBackend):
    """``LISTEN``/``NOTIFY`` transport over psycopg (multi-worker deployments).

    ``publish`` uses a short-lived pinned connection and ``SELECT pg_notify``
    so the channel and payload stay parameters instead of SQL text. ``start``
    runs a daemon listener that reconnects with bounded exponential backoff.
    When the database is unreachable, publishing logs one warning and keeps the
    payload in a bounded replay queue; :meth:`_flush_replay` retries it after
    the next successful LISTEN. Local delivery is never blocked by this class.
    """

    name = "postgres"

    def __init__(
        self,
        dsn: str,
        *,
        channel: str | None = None,
        connect_timeout: float = 5.0,
        replay_size: int = DEFAULT_REPLAY_SIZE,
        poll_timeout: float = 1.0,
    ) -> None:
        if not is_postgres_uri(dsn):
            raise ValueError("PostgresNotifyBackend needs a postgresql:// DSN")
        self.dsn = str(dsn).strip()
        self.channel = notify_channel(channel)
        self.connect_timeout = float(connect_timeout)
        self.poll_timeout = float(poll_timeout)
        self._origin = uuid.uuid4().hex
        self._handlers: list[Callable[[dict[str, Any]], None]] = []
        self._handlers_lock = threading.Lock()
        self._replay: deque[str] = deque(maxlen=max(1, int(replay_size)))
        self._replay_lock = threading.Lock()
        self._notify_conn: Any = None
        self._notify_lock = threading.Lock()
        self._listen_conn: Any = None
        self._listen_lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failure_logged = False

    # -- lifecycle -----------------------------------------------------------

    def start(self) -> None:
        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._listen_loop,
                name="sse-bus-postgres-listen",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._close_listen_conn()
        thread = self._thread
        self._thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        with self._notify_lock:
            conn, self._notify_conn = self._notify_conn, None
        if conn is not None:
            self._quiet_close(conn)
        with self._handlers_lock:
            self._handlers.clear()

    def subscribe(self, handler: Callable[[dict[str, Any]], None]) -> None:
        with self._handlers_lock:
            if handler not in self._handlers:
                self._handlers.append(handler)

    # -- publish -------------------------------------------------------------

    def publish(self, event: Mapping[str, Any]) -> None:
        payload = encode_notify_payload(event, origin=self._origin)
        if len(payload.encode("utf-8")) > MAX_NOTIFY_PAYLOAD_BYTES:
            logger.warning(
                "webchat bus: NOTIFY payload is %d bytes (max %d); event %r stays local",
                len(payload.encode("utf-8")),
                MAX_NOTIFY_PAYLOAD_BYTES,
                event.get("type"),
            )
            return
        try:
            self._notify(payload)
        except Exception as exc:  # noqa: BLE001 - fail open, local delivery is done
            self._degrade("publish", exc)
            with self._replay_lock:
                self._replay.append(payload)

    def _notify(self, payload: str) -> None:
        with self._notify_lock:
            conn = self._notify_conn
            if conn is None:
                conn = self._connect()
                self._notify_conn = conn
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        "select pg_notify(%s, %s)", (self.channel, payload)
                    )
                if not getattr(conn, "autocommit", False):
                    conn.commit()
            except Exception:
                self._notify_conn = None
                self._quiet_close(conn)
                raise
        self._failure_logged = False

    def _flush_replay(self, conn: Any) -> None:
        """Re-publish payloads queued while the database was unreachable."""
        with self._replay_lock:
            pending = list(self._replay)
            self._replay.clear()
        for offset, payload in enumerate(pending):
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        "select pg_notify(%s, %s)", (self.channel, payload)
                    )
            except Exception as exc:  # noqa: BLE001 - keep the rest for next time
                self._degrade("replay", exc)
                with self._replay_lock:
                    self._replay.extendleft(reversed(pending[offset:]))
                return
        if pending:
            self._failure_logged = False

    def _connect(self) -> Any:
        import psycopg  # lazy: tooling without the wheel still imports the broker

        return psycopg.connect(
            self.dsn,
            connect_timeout=self.connect_timeout,
            autocommit=True,
        )

    # -- listen --------------------------------------------------------------

    def _listen_loop(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            try:
                conn = self._connect()
                with self._listen_lock:
                    self._listen_conn = conn
                with conn.cursor() as cursor:
                    cursor.execute(f'listen "{self.channel}"')
                self._failure_logged = False
                backoff = 1.0
                self._flush_replay(conn)
                for notification in conn.notifies(timeout=self.poll_timeout):
                    if self._stop.is_set():
                        break
                    self._dispatch(getattr(notification, "payload", notification))
            except Exception as exc:  # noqa: BLE001 - reconnect until stopped
                if self._stop.is_set():
                    break
                self._degrade("listen", exc)
                self._stop.wait(backoff)
                backoff = min(backoff * 2.0, 30.0)
            finally:
                self._close_listen_conn()

    def _dispatch(self, payload: Any) -> None:
        try:
            origin, event = decode_notify_payload(payload)
        except (TypeError, ValueError) as exc:
            logger.warning("webchat bus: dropping a malformed notification: %s", exc)
            return
        if origin and origin == self._origin:
            return  # our own publish; the local broker already delivered it
        with self._handlers_lock:
            handlers = list(self._handlers)
        for handler in handlers:
            try:
                handler(event)
            except Exception:  # noqa: BLE001 - one bad subscriber must not stop the bus
                logger.warning("webchat bus: remote event handler failed", exc_info=True)

    def _degrade(self, action: str, exc: BaseException) -> None:
        if not self._failure_logged:
            logger.warning(
                "webchat bus: Postgres %s failed (%s); local delivery continues, "
                "the replay queue is bounded",
                action,
                exc,
            )
            self._failure_logged = True

    def _close_listen_conn(self) -> None:
        with self._listen_lock:
            conn, self._listen_conn = self._listen_conn, None
        if conn is not None:
            self._quiet_close(conn)

    @staticmethod
    def _quiet_close(conn: Any) -> None:
        try:
            conn.close()
        except Exception:  # noqa: BLE001 - already broken
            pass


def get_bus_backend(
    *,
    backend: str | None = None,
    dsn: str | None = None,
    channel: str | None = None,
    autostart: bool = True,
) -> BusBackend:
    """Build the transport named by ``SSE_BUS_BACKEND`` (default ``memory``)."""
    name = (
        backend if backend is not None else os.environ.get(BUS_BACKEND_ENV_VAR, "")
    ).strip().lower() or DEFAULT_BUS_BACKEND
    if name in {"memory", "mem", "local"}:
        return MemoryBusBackend()
    if name not in {"postgres", "postgresql", "pg"}:
        logger.warning(
            "webchat bus: unknown %s=%r; using the memory backend",
            BUS_BACKEND_ENV_VAR,
            name,
        )
        return MemoryBusBackend()
    target = (
        (dsn or "").strip()
        or os.environ.get(BUS_DSN_ENV_VAR, "").strip()
        or os.environ.get("DATABASE_URL", "").strip()
    )
    if not target:
        logger.warning(
            "webchat bus: %s=postgres but no %s/DATABASE_URL; using the memory backend",
            BUS_BACKEND_ENV_VAR,
            BUS_DSN_ENV_VAR,
        )
        return MemoryBusBackend()
    if not is_postgres_uri(target):
        logger.warning(
            "webchat bus: %s is not a postgresql:// URI; using the memory backend",
            BUS_DSN_ENV_VAR,
        )
        return MemoryBusBackend()
    bus = PostgresNotifyBackend(target, channel=channel)
    if autostart:
        bus.start()
    return bus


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

    The optional ``backend`` carries each event to other workers; its remote
    handler re-enters :meth:`_deliver_local` without re-publishing, so an event
    crosses the wire exactly once.
    """

    def __init__(
        self,
        buffer_size: int = STREAM_BUFFER_SIZE,
        *,
        backend: BusBackend | None = None,
        autostart: bool = True,
    ) -> None:
        self._buffer_size = buffer_size
        self._lock = threading.Lock()
        self._buffers: dict[str, deque[dict[str, Any]]] = {}
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}
        self._backend: BusBackend = (
            backend if backend is not None else get_bus_backend(autostart=autostart)
        )
        if backend is not None and autostart:
            self._backend.start()
        self._backend.subscribe(self._on_remote_event)

    @property
    def backend(self) -> BusBackend:
        """The transport this broker publishes to."""
        return self._backend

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
        self._deliver_local(conversation, event)
        try:
            self._backend.publish(event)
        except Exception as exc:  # noqa: BLE001 - local delivery already happened
            logger.warning(
                "webchat bus: cross-worker publish failed (%s); local delivery kept",
                exc,
            )
        return event

    def _on_remote_event(self, event: dict[str, Any]) -> None:
        """Handler for events another worker published."""
        if not isinstance(event, dict):
            return
        conversation = event.get("conversation_id")
        if not isinstance(conversation, str) or not conversation:
            return
        self._deliver_local(conversation, event)

    def _deliver_local(self, conversation: str, event: dict[str, Any]) -> None:
        with self._lock:
            buffer = self._buffers.setdefault(
                conversation, deque(maxlen=self._buffer_size)
            )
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
        """Test helper: drop buffers and subscribers, keep the transport."""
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

    def close(self) -> None:
        """Stop the transport and drop local state; the broker is not reusable."""
        try:
            self._backend.close()
        finally:
            self.reset()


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


__all__ = [
    "BROKER",
    "BUS_BACKENDS",
    "BUS_BACKEND_ENV_VAR",
    "BUS_CHANNEL_ENV_VAR",
    "BUS_DSN_ENV_VAR",
    "BusBackend",
    "DEFAULT_BUS_BACKEND",
    "DEFAULT_BUS_CHANNEL",
    "MAX_NOTIFY_PAYLOAD_BYTES",
    "MemoryBusBackend",
    "PostgresNotifyBackend",
    "StreamBroker",
    "decode_notify_payload",
    "deliver",
    "deliver_blocked",
    "encode_notify_payload",
    "get_bus_backend",
    "is_postgres_uri",
    "notify_channel",
]

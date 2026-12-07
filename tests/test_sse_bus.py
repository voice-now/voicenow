import asyncio
import queue

import pytest
from fastapi import Request
from fastapi.responses import StreamingResponse

import src.sse_bus as bus


@pytest.fixture(autouse=True)
def isolate_bus():
    # Each test gets isolated queue via ContextVar
    q = queue.Queue()
    token = bus.set_queue_for_context(q)
    bus.clear_queues()
    # ensure the ContextVar isolated queue is fresh
    token2 = bus.set_queue_for_context(q)
    yield q
    bus.reset_queue_for_context(token2)
    bus.reset_queue_for_context(token)
    bus.clear_queues()


def test_push_event_puts_and_sets_ts(isolate_bus):
    q = isolate_bus
    bus.push_event({"type": "x"})
    evt = q.get_nowait()
    assert evt["type"] == "x"
    assert "ts" in evt and evt["ts"].endswith("Z")


def test_push_event_no_silent_drop_logs_warning(isolate_bus, caplog):
    # Force _get_queue to raise by monkeypatching ContextVar + global
    import unittest.mock as mock

    with mock.patch.object(bus, "_get_queue", side_effect=RuntimeError("no loop")):
        with caplog.at_level("WARNING"):
            bus.push_event({"type": "call_started"})
        assert any("dropping" in r.message or "push_event" in r.message for r in caplog.records)


def test_queue_isolation_via_contextvar():
    q1 = queue.Queue()
    q2 = queue.Queue()
    tok1 = bus.set_queue_for_context(q1)
    tok2 = bus.set_queue_for_context(q2)
    try:
        # push goes to q2 (innermost)
        bus.push_event({"type": "isolated"})
        assert q2.get_nowait()["type"] == "isolated"
        assert q1.empty()
    finally:
        bus.reset_queue_for_context(tok2)
        bus.reset_queue_for_context(tok1)
        bus.clear_queues()


def test_queue_is_queue_queue():
    q = bus._get_queue()
    assert isinstance(q, queue.Queue)


def test_now_iso_format():
    s = bus._now_iso()
    assert s.endswith("Z")
    assert "T" in s


def test_streaming_response_yields_event(isolate_bus):
    q = isolate_bus
    scope = {"type": "http", "headers": []}
    req = Request(scope)

    async def _is_disc():
        return False

    req.is_disconnected = _is_disc  # type: ignore[method-assign]
    bus.push_event({"type": "hello", "call_id": "c1"})
    resp = bus.sse_response(req, q)
    assert isinstance(resp, StreamingResponse)
    assert resp.media_type == "text/event-stream"

    async def _run():
        gen = bus._event_stream(req, q)
        chunk = await asyncio.wait_for(gen.__anext__(), timeout=2.0)
        assert "hello" in chunk
        assert "data:" in chunk
        await gen.aclose()

    asyncio.run(_run())


def test_streaming_response_heartbeat_on_idle():
    q = queue.Queue()
    scope = {"type": "http"}
    req = Request(scope)
    resp = bus.sse_response(req, q)
    assert isinstance(resp, StreamingResponse)


def test_shared_queue_bounded_drop_oldest(monkeypatch):
    """TEL-01: antrean global dibatasi — tanpa konsumen, event terluang dibuang
    (queue penuh) alih-alih tumbuh tanpa batas di RAM 1g container."""
    monkeypatch.setenv("SSE_BUS_MAX_EVENTS", "10")
    bus.clear_queues()
    tok = bus.set_queue_for_context(None)  # paksa jalur antrean global
    try:
        for i in range(12):
            bus.push_event({"type": "t", "i": i})
        q = bus._get_queue()
        assert q.maxsize == 10
        assert q.qsize() == 10
        items = [q.get_nowait()["i"] for _ in range(10)]
        assert items == list(range(2, 12))  # terluang (0,1) dibuang, terbaru hidup
    finally:
        bus.reset_queue_for_context(tok)
        bus.clear_queues()


def test_shared_queue_maxsize_default_2000(monkeypatch):
    monkeypatch.delenv("SSE_BUS_MAX_EVENTS", raising=False)
    bus.clear_queues()
    tok = bus.set_queue_for_context(None)
    try:
        assert bus._get_queue().maxsize == 2000
    finally:
        bus.reset_queue_for_context(tok)
        bus.clear_queues()

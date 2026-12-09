"""In-process sliding-window rate limits (dulu di :mod:`src.webchat`)."""

from __future__ import annotations

import os
import threading
import time
from collections import deque

from src.webchat.constants import (
    DEFAULT_RATE_LIMIT_PER_IP_PER_MINUTE,
    DEFAULT_RATE_LIMIT_PER_MINUTE,
)


# ---------------------------------------------------------------------------
# Rate limits (sliding window, in-process)
# ---------------------------------------------------------------------------


_RATE_LOCK = threading.Lock()
_RATE_HITS: dict[str, deque[float]] = {}


def _limit(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return max(1, int(raw)) if raw else default
    except ValueError:
        return default


def rate_limit_ok(key: str, *, limit: int) -> bool:
    """Record one hit for ``key``; ``False`` when the 60s window is full."""
    now = time.monotonic()
    with _RATE_LOCK:
        hits = _RATE_HITS.get(key)
        if hits is None:
            hits = deque()
            _RATE_HITS[key] = hits
        while hits and now - hits[0] > 60.0:
            hits.popleft()
        if len(hits) >= limit:
            return False
        hits.append(now)
        if len(_RATE_HITS) > 5000:  # bound memory when many one-off sessions exist
            for stale in [k for k, window in _RATE_HITS.items() if not window][:1000]:
                _RATE_HITS.pop(stale, None)
    return True


def session_rate_limit() -> int:
    return _limit("WEBCHAT_RATE_LIMIT_PER_MINUTE", DEFAULT_RATE_LIMIT_PER_MINUTE)


def ip_rate_limit() -> int:
    return _limit("WEBCHAT_RATE_LIMIT_PER_IP_PER_MINUTE", DEFAULT_RATE_LIMIT_PER_IP_PER_MINUTE)


def reset_rate_limits() -> None:
    """Test helper."""
    with _RATE_LOCK:
        _RATE_HITS.clear()

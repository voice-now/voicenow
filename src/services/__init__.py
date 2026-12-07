"""Service-layer shims kept for the legacy import surface.

The provider layer (:mod:`src.providers`) owns all vendor I/O since the Phase 0
provider split. ``_HTTPX`` remains here because older callers and tests patch
this module attribute as the shared HTTP client for the OpenAI-compatible
adapter.
"""

from __future__ import annotations

import httpx

_HTTPX = httpx.Client()

__all__ = ["_HTTPX"]

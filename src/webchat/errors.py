"""Web chat failures (dulu di :mod:`src.webchat`)."""

from __future__ import annotations


class WebchatUnavailable(RuntimeError):
    """Site config or tenant lookup failed; the route answers with a generic error."""

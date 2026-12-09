"""Origin parsing for the public routes (dulu di :mod:`src.webchat`)."""

from __future__ import annotations

from typing import Any, Mapping
from urllib.parse import urlsplit

from src.webchat.constants import _ORIGIN_RE


# ---------------------------------------------------------------------------
# Origins
# ---------------------------------------------------------------------------


def normalize_origin(value: Any) -> str | None:
    """Lower-case ``scheme://host[:port]`` or ``None`` for anything else."""
    text = str(value or "").strip()
    if not text or not _ORIGIN_RE.fullmatch(text):
        return None
    parts = urlsplit(text)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def request_origin(headers: Mapping[str, str]) -> str | None:
    """Verified request origin: ``Origin`` header, else the ``Referer`` origin."""
    origin = normalize_origin(headers.get("origin") or headers.get("Origin"))
    if origin:
        return origin
    referer = headers.get("referer") or headers.get("Referer") or ""
    if not referer:
        return None
    parts = urlsplit(str(referer).strip())
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return None
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"

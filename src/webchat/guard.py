"""Origin allow-list guards (dulu di :mod:`src.webchat`)."""

from __future__ import annotations

from typing import Mapping

from src.webchat.origins import request_origin
from src.webchat.config import SiteConfig, sites


def origin_allowed(site: SiteConfig, origin: str | None) -> bool:
    if not origin:
        return False
    return origin.lower() in {o.lower() for o in site.allowed_origins}


def any_origin_allowed(origin: str | None) -> bool:
    """CORS preflight helper: the origin may belong to any configured site."""
    if not origin:
        return False
    return any(origin_allowed(site, origin) for site in sites().values())


def allowed_origin_header(headers: Mapping[str, str]) -> str | None:
    origin = request_origin(headers)
    return origin if any_origin_allowed(origin) else None

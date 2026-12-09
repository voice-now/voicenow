"""Embed snippet and request helpers (dulu di :mod:`src.webchat`)."""

from __future__ import annotations

from typing import Any

from src.webchat.config import SiteConfig


# ---------------------------------------------------------------------------
# Misc helpers
# ---------------------------------------------------------------------------


def embed_snippet(site: SiteConfig, *, base_url: str = "") -> str:
    """Copy-paste snippet for the dashboard console."""
    prefix = base_url.rstrip("/")
    script = f"{prefix}/webchat.js" if prefix else "/webchat.js"
    return (
        f'<script src="{script}" data-site-key="{site.site_key}" defer></script>'
    )


def client_ip(request: Any) -> str:
    try:
        client = getattr(request, "client", None)
        return str(getattr(client, "host", "") or "unknown")
    except Exception:  # pragma: no cover - defensive
        return "unknown"

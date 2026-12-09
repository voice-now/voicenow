"""Site configuration and tenant binding (dulu di :mod:`src.webchat`)."""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Mapping

from src.webchat.constants import (
    DEFAULT_DISPLAY_NAME,
    DEFAULT_GREETING,
    DEFAULT_SITE_KEY,
    _SITE_KEY_RE,
    _UUID_RE,
)
from src.webchat.identity import max_message_chars
from src.webchat.origins import normalize_origin


# ---------------------------------------------------------------------------
# Site configuration
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SiteConfig:
    site_key: str
    display_name: str
    greeting: str
    tenant_id: str | None
    allowed_origins: tuple[str, ...]

    def public_payload(self) -> dict[str, Any]:
        """What the widget may know: no tenant, no internal settings."""
        return {
            "site_key": self.site_key,
            "display_name": self.display_name,
            "greeting": self.greeting,
            "max_message_chars": max_message_chars(),
        }


def _split_origins(raw: str) -> tuple[str, ...]:
    cleaned: list[str] = []
    for part in str(raw or "").split(","):
        origin = normalize_origin(part.strip())
        if origin and origin not in cleaned:
            cleaned.append(origin)
    return tuple(cleaned)


def _default_origins() -> tuple[str, ...]:
    """Local dashboard origins for a zero-config install."""
    ports: list[str] = []
    for name in ("WEB_PORT", "WEBCHAT_PORT"):
        value = os.environ.get(name, "").strip()
        if value.isdigit() and value not in ports:
            ports.append(value)
    if "3001" not in ports:
        ports.append("3001")
    origins: list[str] = []
    for port in ports:
        origins.extend([f"http://localhost:{port}", f"http://127.0.0.1:{port}"])
    return tuple(origins)


def _site_row(key: str, raw: Any) -> SiteConfig | None:
    if not _SITE_KEY_RE.fullmatch(str(key or "")):
        return None
    row = raw if isinstance(raw, Mapping) else {}
    configured = row.get("allowed_origins")
    if isinstance(configured, (list, tuple)):
        origins = tuple(
            dict.fromkeys(
                origin
                for origin in (normalize_origin(item) for item in configured)
                if origin
            )
        )
    else:
        origins = _split_origins(str(configured or ""))
    if not origins:
        origins = _default_origins()
    tenant = str(row.get("tenant_id") or "").strip() or None
    if tenant is not None and not _UUID_RE.fullmatch(tenant):
        return None
    return SiteConfig(
        site_key=str(key),
        display_name=str(row.get("display_name") or DEFAULT_DISPLAY_NAME)[:120],
        greeting=str(row.get("greeting") or DEFAULT_GREETING)[:500],
        tenant_id=tenant,
        allowed_origins=origins,
    )


def sites() -> dict[str, SiteConfig]:
    """Configured sites by key: ``WEBCHAT_SITES`` JSON, else one default site."""
    raw = os.environ.get("WEBCHAT_SITES", "").strip()
    if raw:
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = None
        if isinstance(parsed, Mapping):
            rows: dict[str, SiteConfig] = {}
            for key, value in parsed.items():
                site = _site_row(key, value)
                if site is not None:
                    rows[site.site_key] = site
            if rows:
                return rows
    key = os.environ.get("WEBCHAT_SITE_KEY", "").strip() or DEFAULT_SITE_KEY
    site = _site_row(
        key,
        {
            "allowed_origins": os.environ.get("WEBCHAT_ALLOWED_ORIGINS", ""),
            "tenant_id": os.environ.get("WEBCHAT_TENANT_ID", ""),
            "display_name": os.environ.get("WEBCHAT_DISPLAY_NAME", ""),
            "greeting": os.environ.get("WEBCHAT_GREETING", ""),
        },
    )
    if site is None:  # pragma: no cover - only a malformed site key gets here
        site = SiteConfig(
            site_key=DEFAULT_SITE_KEY,
            display_name=DEFAULT_DISPLAY_NAME,
            greeting=DEFAULT_GREETING,
            tenant_id=None,
            allowed_origins=_default_origins(),
        )
    return {site.site_key: site}


def default_site() -> SiteConfig | None:
    rows = sites()
    return next(iter(rows.values()), None)


def site_by_key(site_key: Any) -> SiteConfig | None:
    key = str(site_key or "").strip()
    if not _SITE_KEY_RE.fullmatch(key):
        return None
    return sites().get(key)


def site_for_tenant(tenant_id: str) -> SiteConfig | None:
    """First configured site bound to ``tenant_id`` (adapter binding lookup)."""
    value = str(tenant_id or "").strip()
    if not value:
        return None
    for site in sites().values():
        bound = site.tenant_id or _first_tenant_id()
        if bound and str(bound).lower() == value.lower():
            return site
    return None


def binding_for_tenant(tenant_id: str) -> dict[str, Any] | None:
    """Channel binding shape for the shared runtime (no secrets)."""
    site = site_for_tenant(tenant_id)
    if site is None:
        return None
    return {
        "tenant_id": str(tenant_id),
        "channel": "webchat",
        "external_id": site.site_key,
        "site_key": site.site_key,
    }


_TENANT_CACHE: tuple[float, str | None] = (0.0, None)
_TENANT_LOCK = threading.Lock()


def _first_tenant_id() -> str | None:
    """Single-business default: the oldest active tenant (cached for 5 seconds)."""
    global _TENANT_CACHE
    now = time.monotonic()
    with _TENANT_LOCK:
        cached_at, cached = _TENANT_CACHE
        if cached is not None and now - cached_at < 5.0:
            return cached
    value: str | None = None
    try:
        from src.control_plane import db

        raw = db.psql_service(
            "SELECT id::text FROM public.tenants "
            "WHERE status NOT IN ('suspended','expired','deleted') "
            "ORDER BY created_at ASC LIMIT 1"
        )
        candidate = (raw or "").strip().splitlines()
        if candidate and _UUID_RE.fullmatch(candidate[0].strip()):
            value = candidate[0].strip()
    except Exception:  # noqa: BLE001 - callers map this to a generic 503
        value = None
    with _TENANT_LOCK:
        _TENANT_CACHE = (now, value)
    return value


def tenant_for_site(site: SiteConfig) -> str | None:
    """Tenant bound to a site: explicit config, then ``TENANT_ID``, then the first active."""
    if site.tenant_id:
        return site.tenant_id
    env_tenant = os.environ.get("TENANT_ID", "").strip()
    if _UUID_RE.fullmatch(env_tenant):
        return env_tenant
    return _first_tenant_id()


def channel_ready(tenant_id: str) -> tuple[bool, str]:
    """Readiness for the dashboard: a site is bound and the store is reachable."""
    if site_for_tenant(tenant_id) is None:
        return False, "channel_unbound"
    return True, "ready"

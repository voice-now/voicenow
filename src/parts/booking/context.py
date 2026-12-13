"""Booking — server-side vertical pinning and the per-tenant calendar.

Part of the :mod:`src.booking` split; the facade re-exports every name here.
"""

from __future__ import annotations

import os
from contextvars import ContextVar

vertical_var: ContextVar[str | None] = ContextVar("vertical", default=None)


tenant_calendar_var: ContextVar[dict | None] = ContextVar("tenant_calendar", default=None)


def tenant_calendar_cfg() -> dict | None:
    """Config kalender tenant aktif: contextvar > env TENANT_CALENDAR_* > None.

    Return dict minimal {calendar_id, tz_offset?} atau None bila tidak ada —
    caller fallback ke jalur profil/env lama (GCAL_CALENDAR_ID).
    """
    cfg = tenant_calendar_var.get()
    if isinstance(cfg, dict) and str(cfg.get("calendar_id") or "").strip():
        return cfg
    env_cal = os.environ.get("TENANT_CALENDAR_ID", "").strip()
    if env_cal:
        return {"calendar_id": env_cal, "tz_offset": os.environ.get("TENANT_CALENDAR_TZ", "").strip() or None}
    return None


def _gcal_client(profile: dict):
    """Klien kalender untuk konteks panggilan aktif.

    Urutan: kalender tenant (contextvar/env) > jalur lama make_gcal_from_env()
    (GCAL_* env, byte-perilaku sama). Kredensial OAuth tetap platform-level
    (GCAL_CLIENT_ID/SECRET/REFRESH_TOKEN) — yang per-tenant hanya calendar_id.
    Raise RuntimeError("gcal credentials missing") bila kredensial tak ada.
    """
    from src.gcal import GCalClient, make_gcal_from_env

    cfg = tenant_calendar_cfg()
    if cfg:
        cid = os.environ.get("GCAL_CLIENT_ID")
        secret = os.environ.get("GCAL_CLIENT_SECRET")
        rt = os.environ.get("GCAL_REFRESH_TOKEN")
        if not (cid and secret and rt):
            raise RuntimeError("gcal credentials missing")
        return GCalClient(
            client_id=cid,
            client_secret=secret,
            refresh_token=rt,
            calendar_id=str(cfg["calendar_id"]).strip(),
        )
    return make_gcal_from_env()


def pinned_vertical() -> str | None:
    """Vertical yang di-pin server (contextvar > env). None bila tidak dipin."""
    v = vertical_var.get()
    if v and str(v).strip():
        return str(v).strip()
    env = os.environ.get("TENANT_VERTICAL", "").strip()
    return env or None


def active_vertical(args: dict | None = None) -> str:
    """Resolusi vertical final untuk satu tool call. Selalu return profil yang
    bisa di-load (fallback villa bila nilai tidak dikenal)."""
    v = pinned_vertical()
    if not v and args:
        raw = str(args.get("vertical") or "").strip()
        if raw:
            v = raw
    if not v:
        return "villa"
    try:
        from src.booking import load_profile  # late-bound: callers patch it on the facade

        load_profile(v)
        return v
    except (FileNotFoundError, ValueError):
        return "villa"

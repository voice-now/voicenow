"""B-01 — acceptance test kalender per-tenant.

Kontrak:
- tenant_calendar_cfg(): contextvar > env TENANT_CALENDAR_ID > None.
- _availability_gcal memakai calendar_id & tz tenant bila ada (kredensial
  platform GCAL_* tetap dari env); tanpa config tenant → jalur lama
  make_gcal_from_env() apa adanya.
- Kredensial platform hilang + config tenant ada → error terkontrol
  "gcal credentials missing" (agen meng-escalate, bukan crash).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import booking
from src.booking import (
    _availability_gcal,
    tenant_calendar_cfg,
    tenant_calendar_var,
)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("TENANT_CALENDAR_ID", raising=False)
    monkeypatch.delenv("TENANT_CALENDAR_TZ", raising=False)
    token = tenant_calendar_var.set(None)
    yield
    tenant_calendar_var.reset(token)


PROFILE = {"vertical": "properti", "availability": {"mode": "gcal_freebusy", "tz_offset": "+07:00"}}


def test_cfg_none_without_pin_or_env():
    assert tenant_calendar_cfg() is None


def test_cfg_from_env_container(monkeypatch):
    monkeypatch.setenv("TENANT_CALENDAR_ID", "klinik@group.calendar.google.com")
    monkeypatch.setenv("TENANT_CALENDAR_TZ", "+08:00")
    cfg = tenant_calendar_cfg()
    assert cfg["calendar_id"] == "klinik@group.calendar.google.com"
    assert cfg["tz_offset"] == "+08:00"


def test_cfg_contextvar_beats_env(monkeypatch):
    monkeypatch.setenv("TENANT_CALENDAR_ID", "env@cal")
    token = tenant_calendar_var.set({"enabled": True, "calendar_id": "tenant@cal", "tz_offset": "+07:00"})
    try:
        assert tenant_calendar_cfg()["calendar_id"] == "tenant@cal"
    finally:
        tenant_calendar_var.reset(token)


def test_gcal_uses_tenant_calendar_id(monkeypatch):
    """calendar_id tenant yang sampai ke freebusy, tz tenant dipakai."""
    captured: dict = {}

    class FakeClient:
        def __init__(self, calendar_id):
            captured["calendar_id"] = calendar_id

        def freebusy(self, *, time_min, time_max):
            captured["time_min"] = time_min
            return []

    def fake_client(profile):
        cfg = booking.tenant_calendar_cfg()
        return FakeClient(calendar_id=cfg["calendar_id"])

    monkeypatch.setattr(booking, "_gcal_client", fake_client)
    token = tenant_calendar_var.set({"enabled": True, "calendar_id": "budi@gmail.com", "tz_offset": "+08:00"})
    try:
        r = _availability_gcal({"tanggal": "2026-09-20", "jam": "14.00"}, PROFILE, "properti")
    finally:
        tenant_calendar_var.reset(token)
    assert r["ok"] is True and r["available"] is True
    assert captured["calendar_id"] == "budi@gmail.com"
    assert captured["time_min"] == "2026-09-20T14:00:00+08:00"


def test_gcal_fallback_env_without_tenant_cfg(monkeypatch):
    """Tanpa config tenant → make_gcal_from_env (jalur lama) yang dipanggil."""
    calls: list[str] = []

    def fake_make():
        calls.append("make_gcal_from_env")

        class C:
            def freebusy(self, *, time_min, time_max):
                return [{"start": time_min, "end": time_max}]

        return C()

    monkeypatch.setattr("src.gcal.make_gcal_from_env", fake_make)
    r = _availability_gcal({"tanggal": "2026-09-20", "jam": "14.00"}, PROFILE, "properti")
    assert calls == ["make_gcal_from_env"]
    assert r["ok"] is True and r["available"] is False  # busy interval → tidak tersedia


def test_tenant_cfg_without_platform_creds_is_controlled(monkeypatch):
    monkeypatch.delenv("GCAL_CLIENT_ID", raising=False)
    monkeypatch.delenv("GCAL_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("GCAL_REFRESH_TOKEN", raising=False)
    token = tenant_calendar_var.set({"enabled": True, "calendar_id": "budi@gmail.com"})
    try:
        r = _availability_gcal({"tanggal": "2026-09-20", "jam": "14.00"}, PROFILE, "properti")
    finally:
        tenant_calendar_var.reset(token)
    assert r["ok"] is False
    assert r["error"] == "gcal credentials missing"

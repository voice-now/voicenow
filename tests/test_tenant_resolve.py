"""FIX-01 — resolve_tenant retry + PostgREST fallback + strict errors.

Latar: pooler Supabase menggugurkan koneksi psql sekali-tembak
("server closed the connection unexpectedly") → resolve_tenant lama
menelan exception menjadi None → route 403 "no tenant" yang menyesatkan.
Strict resolver membedakan infra vs benar-benar tanpa tenant.
"""
from __future__ import annotations

import pytest

SUB = "55555555-5555-5555-8555-555555555555"
TENANT_ID = "66666666-6666-6666-8666-666666666666"


def _req(monkeypatch, token="tok"):
    import src.tenant_scope as ts
    from starlette.requests import Request

    monkeypatch.setenv("SUPABASE_URL", "http://stub-supabase")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "stub-service-key")
    monkeypatch.setattr("src.auth.verify_jwt", lambda tok: {"sub": SUB})
    monkeypatch.setattr(ts, "_psql", lambda *a, **k: (_ for _ in ()).throw(AssertionError("patch me")))

    scope = {
        "type": "http",
        "headers": [(b"authorization", f"Bearer {token}".encode())],
        "query_string": b"",
    }
    return Request(scope), ts


def test_strict_psql_ok_returns_id_without_fallback(monkeypatch):
    req, ts = _req(monkeypatch)
    calls = []
    monkeypatch.setattr(ts, "_psql", lambda *a, **k: TENANT_ID + "\n")
    monkeypatch.setattr("httpx.get", lambda *a, **k: calls.append(1) or (_ for _ in ()).throw(AssertionError("no fallback expected")))
    assert ts.resolve_tenant_strict(req) == TENANT_ID
    assert calls == []


def test_strict_psql_transient_then_fallback(monkeypatch):
    req, ts = _req(monkeypatch)
    attempts = []

    def flaky(*a, **k):
        attempts.append(1)
        raise RuntimeError('psql failed: server closed the connection unexpectedly')

    class Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return [{"id": TENANT_ID}]

    monkeypatch.setattr(ts, "_psql", flaky)
    monkeypatch.setattr("httpx.get", lambda *a, **k: Resp())
    assert ts.resolve_tenant_strict(req) == TENANT_ID
    assert len(attempts) == 3  # retry penuh sebelum fallback


def test_strict_genuine_empty_raises_no_tenant(monkeypatch):
    req, ts = _req(monkeypatch)
    monkeypatch.setattr(ts, "_psql", lambda *a, **k: "\n")

    class Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return []

    monkeypatch.setattr("httpx.get", lambda *a, **k: Resp())
    with pytest.raises(ts.TenantResolutionError) as ei:
        ts.resolve_tenant_strict(req)
    assert ei.value.kind == "no_tenant"


def test_strict_double_failure_raises_infra(monkeypatch):
    req, ts = _req(monkeypatch)
    monkeypatch.setattr(ts, "_psql", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("server closed the connection unexpectedly")))
    monkeypatch.setattr("httpx.get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(ts.TenantResolutionError) as ei:
        ts.resolve_tenant_strict(req)
    assert ei.value.kind == "infra"


def test_legacy_unchanged_returns_none_on_psql_fail(monkeypatch):
    req, ts = _req(monkeypatch)
    monkeypatch.setattr(ts, "_psql", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("server closed the connection unexpectedly")))
    assert ts.resolve_tenant(req) is None  # kontrak lama dipertahankan untuk ops_routes

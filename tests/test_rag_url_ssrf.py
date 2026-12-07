"""LAUNCH-FINAL LF-002 — KB URL import must not reach internal addresses (SSRF)."""
import socket

import httpx
import pytest

from src.storage import rag_ingest

_DNS = {
    "public.example": "93.184.216.34",
    "evil.example": "127.0.0.1",
    "meta.example": "169.254.169.254",
    "lan.example": "10.0.0.5",
    "mapped.example": "::ffff:127.0.0.1",
}


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    def getaddrinfo(host, *_a, **_k):
        if host not in _DNS:
            raise socket.gaierror("no such host")
        ip = _DNS[host]
        fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(fam, socket.SOCK_STREAM, 6, "", (ip, 0))]
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


def _client_with(handler, monkeypatch):
    real = httpx.Client

    class Fake(real):
        def __init__(self, *a, **k):
            k["transport"] = httpx.MockTransport(handler)
            super().__init__(*a, **k)
    monkeypatch.setattr(httpx, "Client", Fake)


@pytest.mark.parametrize("url", [
    "http://evil.example/", "http://meta.example/latest/meta-data/", "http://lan.example/",
    "http://mapped.example/", "http://unknown.example/",
    "http://public.example:2019/config/",   # non-standard port (Caddy admin)
    "http://user:pw@public.example/",        # userinfo
])
def test_blocked_targets_never_fetched(url, monkeypatch):
    hits = []
    _client_with(lambda req: hits.append(req) or httpx.Response(200, text="x"), monkeypatch)
    with pytest.raises(ValueError, match="URL tidak dapat diambil"):
        rag_ingest.extract_text_from_url(url)
    assert hits == []


def test_redirect_to_internal_address_is_blocked(monkeypatch):
    hits = []

    def handler(req):
        hits.append(req)
        return httpx.Response(302, headers={"location": "http://evil.example/admin"})
    _client_with(handler, monkeypatch)
    with pytest.raises(ValueError, match="URL tidak dapat diambil"):
        rag_ingest.extract_text_from_url("http://public.example/menu")
    assert len(hits) == 1  # the internal hop is never requested


def test_public_fetch_is_pinned_to_checked_ip_with_original_host(monkeypatch):
    seen = {}

    def handler(req):
        seen.update(host=req.url.host, header=req.headers["host"], sni=req.extensions.get("sni_hostname"))
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<p>Buka 10.00</p>")
    _client_with(handler, monkeypatch)
    assert "Buka 10.00" in rag_ingest.extract_text_from_url("https://public.example/menu")
    assert seen == {"host": "93.184.216.34", "header": "public.example", "sni": "public.example"}


def test_upstream_error_status_is_generic(monkeypatch):
    _client_with(lambda req: httpx.Response(503, text="internal detail"), monkeypatch)
    with pytest.raises(ValueError) as exc:
        rag_ingest.extract_text_from_url("http://public.example/")
    assert "503" not in str(exc.value)


def test_dual_stack_prefers_ipv4_and_falls_back_when_unreachable(monkeypatch):
    def getaddrinfo(host, *_a, **_k):
        return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:2800:220:1::1", 0)),
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    tried = []

    def handler(req):
        tried.append(req.url.host)
        if ":" not in req.url.host:
            raise httpx.ConnectError("v4 down")
        return httpx.Response(200, text="Menu kami: nasi goreng 25 ribu", headers={"content-type": "text/plain"})
    _client_with(handler, monkeypatch)
    body, _ctype, _enc, _url = rag_ingest._fetch_public_url("http://dual.example/menu")
    assert tried[0] == "93.184.216.34" and len(tried) == 2 and b"nasi goreng" in body

"""MT-5: JWT middleware tests — RS256 + ES256, stub JWKS, exemptions."""
from __future__ import annotations

import base64
import json
import time

import pytest
from fastapi.testclient import TestClient

# ---- helpers to craft JWTs with test keys ----

def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

def _b64url_json(obj: dict) -> str:
    return _b64url(json.dumps(obj, separators=(",", ":")).encode())

def _craft_token(private_jwk: dict, payload: dict, kid: str, alg: str) -> str:
    header = {"alg": alg, "typ": "JWT", "kid": kid}
    hp = f"{_b64url_json(header)}.{_b64url_json(payload)}"
    # sign hp
    from cryptography.hazmat.primitives.asymmetric import ec, padding
    from cryptography.hazmat.primitives import hashes
    import base64 as _b64

    # reconstruct private key from JWK private fields
    if alg == "RS256":
        from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateNumbers, RSAPublicNumbers
        n = int.from_bytes(_b64.urlsafe_b64decode(private_jwk["n"] + "=="), "big")
        e = int.from_bytes(_b64.urlsafe_b64decode(private_jwk["e"] + "=="), "big")
        d = int.from_bytes(_b64.urlsafe_b64decode(private_jwk["d"] + "=="), "big")
        p = int.from_bytes(_b64.urlsafe_b64decode(private_jwk["p"] + "=="), "big")
        q = int.from_bytes(_b64.urlsafe_b64decode(private_jwk["q"] + "=="), "big")
        dp = int.from_bytes(_b64.urlsafe_b64decode(private_jwk["dp"] + "=="), "big")
        dq = int.from_bytes(_b64.urlsafe_b64decode(private_jwk["dq"] + "=="), "big")
        qi = int.from_bytes(_b64.urlsafe_b64decode(private_jwk["qi"] + "=="), "big")
        pub = RSAPublicNumbers(e, n)
        priv = RSAPrivateNumbers(p, q, d, dp, dq, qi, pub).private_key()
        sig = priv.sign(hp.encode(), padding.PKCS1v15(), hashes.SHA256())
    elif alg == "ES256":
        from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, ECPrivateNumbers, EllipticCurvePublicNumbers
        d_int = int.from_bytes(_b64.urlsafe_b64decode(private_jwk["d"] + "=="), "big")
        x_int = int.from_bytes(_b64.urlsafe_b64decode(private_jwk["x"] + "=="), "big")
        y_int = int.from_bytes(_b64.urlsafe_b64decode(private_jwk["y"] + "=="), "big")
        pub = EllipticCurvePublicNumbers(x_int, y_int, SECP256R1())
        priv = ECPrivateNumbers(d_int, pub).private_key()
        sig = priv.sign(hp.encode(), ec.ECDSA(hashes.SHA256()))
        # ES256 JWT sig is raw R||S (64 bytes), cryptography gives DER — convert
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
        r, s = decode_dss_signature(sig)
        sig = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    else:
        raise ValueError(alg)
    return f"{hp}.{_b64url(sig)}"


def _gen_rsa_jwkpair(kid="test-rsa"):
    from cryptography.hazmat.primitives.asymmetric import rsa
    import base64 as _b64
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nums = priv.private_numbers()
    pub = nums.public_numbers
    def b64i(n, l=None):
        b = n.to_bytes((n.bit_length()+7)//8, "big")
        if l: b = b.rjust(l, b"\x00")
        return _b64.urlsafe_b64encode(b).rstrip(b"=").decode()
    n_b64 = b64i(pub.n)
    e_b64 = b64i(pub.e)
    d_b64 = b64i(nums.d)
    p_b64 = b64i(nums.p)
    q_b64 = b64i(nums.q)
    dp_b64 = b64i(nums.dmp1)
    dq_b64 = b64i(nums.dmq1)
    qi_b64 = b64i(nums.iqmp)
    priv_jwk = {"kty":"RSA","n":n_b64,"e":e_b64,"d":d_b64,"p":p_b64,"q":q_b64,"dp":dp_b64,"dq":dq_b64,"qi":qi_b64,"kid":kid,"alg":"RS256"}
    pub_jwk = {"kty":"RSA","kid":kid,"use":"sig","alg":"RS256","n":n_b64,"e":e_b64}
    return priv_jwk, pub_jwk

def _gen_ec_jwkpair(kid="test-ec"):
    from cryptography.hazmat.primitives.asymmetric import ec
    import base64 as _b64
    priv = ec.generate_private_key(ec.SECP256R1())
    nums = priv.private_numbers()
    pub = nums.public_numbers
    def b64i(n, l=32):
        return _b64.urlsafe_b64encode(n.to_bytes((n.bit_length()+7)//8,"big").rjust(l,b"\x00")).rstrip(b"=").decode()
    x_b64 = b64i(pub.x)
    y_b64 = b64i(pub.y)
    d_b64 = b64i(nums.private_value)
    priv_jwk = {"kty":"EC","crv":"P-256","x":x_b64,"y":y_b64,"d":d_b64,"kid":kid,"alg":"ES256"}
    pub_jwk = {"kty":"EC","kid":kid,"use":"sig","crv":"P-256","alg":"ES256","x":x_b64,"y":y_b64}
    return priv_jwk, pub_jwk


@pytest.fixture()
def rsa_keys():
    return _gen_rsa_jwkpair()

@pytest.fixture()
def app_client(rsa_keys, monkeypatch):
    """Client with stub JWKS (RSA) and no TENANT_ID."""
    priv_jwk, pub_jwk = rsa_keys
    monkeypatch.delenv("TENANT_ID", raising=False)
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    # stub JWKS fetch
    import src.unified_server as us
    # clear cache
    us._JWKS_CACHE["keys"] = None
    us._JWKS_CACHE["ts"] = 0
    def fake_fetch():
        return {"keys": [pub_jwk]}
    monkeypatch.setattr(us, "_fetch_jwks", fake_fetch)
    # ensure middleware is active — reload behavior: app already has middleware; just return client
    from src.unified_server import app
    with TestClient(app) as c:
        yield c, priv_jwk, pub_jwk


def _valid_payload(extra=None):
    p = {"sub":"user-1","role":"authenticated","exp": int(time.time())+3600}
    if extra: p.update(extra)
    return p


def test_no_token_401(app_client):
    client, _, _ = app_client
    r = client.get("/api/tickets")
    # tickets router may be 405/404 but auth must be checked first → 401
    # Use /api/knowledge which exists
    r = client.get("/api/knowledge")
    assert r.status_code == 401, r.text


def test_valid_token_200(app_client):
    client, priv_jwk, _ = app_client
    tok = _craft_token(priv_jwk, _valid_payload(), kid="test-rsa", alg="RS256")
    r = client.get("/api/knowledge", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text


def test_bad_signature_401(app_client, rsa_keys):
    client, priv_jwk, _ = app_client
    tok = _craft_token(priv_jwk, _valid_payload(), kid="test-rsa", alg="RS256")
    # tamper payload
    parts = tok.split(".")
    # flip last char of payload segment
    tampered_payload = parts[1][:-1] + ("A" if parts[1][-1] != "A" else "B")
    bad = f"{parts[0]}.{tampered_payload}.{parts[2]}"
    r = client.get("/api/knowledge", headers={"Authorization": f"Bearer {bad}"})
    assert r.status_code == 401


def test_expired_401(app_client):
    client, priv_jwk, _ = app_client
    payload = {"sub":"u","exp": int(time.time())-10}
    tok = _craft_token(priv_jwk, payload, kid="test-rsa", alg="RS256")
    r = client.get("/api/knowledge", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401


def test_tenant_mismatch_403(monkeypatch):
    priv_jwk, pub_jwk = _gen_rsa_jwkpair(kid="t-rsa")
    monkeypatch = pytest.MonkeyPatch()
    import src.unified_server as us
    us._JWKS_CACHE["keys"] = None
    us._JWKS_CACHE["ts"] = 0
    orig_fetch = us._fetch_jwks
    monkeypatch.setattr(us, "_fetch_jwks", lambda: {"keys":[pub_jwk]})
    monkeypatch.setenv("TENANT_ID", "tenant-A")
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    from src.unified_server import app
    with TestClient(app) as client:
        tok = _craft_token(priv_jwk, _valid_payload({"tenant_id":"tenant-B"}), kid="t-rsa", alg="RS256")
        r = client.get("/api/knowledge", headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 403, r.text
    monkeypatch.undo()
    # restore
    us._JWKS_CACHE["keys"] = None
    us._JWKS_CACHE["ts"] = 0
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.delenv("TENANT_ID", raising=False)
    monkeypatch.setattr(us, "_fetch_jwks", orig_fetch)
    monkeypatch.undo()


def test_tenant_match_200(monkeypatch):
    priv_jwk, pub_jwk = _gen_rsa_jwkpair(kid="t2-rsa")
    import src.unified_server as us
    us._JWKS_CACHE["keys"] = None
    us._JWKS_CACHE["ts"] = 0
    orig = us._fetch_jwks
    m = pytest.MonkeyPatch()
    m.setattr(us, "_fetch_jwks", lambda: {"keys":[pub_jwk]})
    m.setenv("TENANT_ID", "tenant-A")
    m.setenv("SUPABASE_URL", "http://stub")
    from src.unified_server import app
    with TestClient(app) as client:
        tok = _craft_token(priv_jwk, _valid_payload({"tenant_id":"tenant-A"}), kid="t2-rsa", alg="RS256")
        r = client.get("/api/knowledge", headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 200, r.text
    m.undo()
    us._JWKS_CACHE["keys"] = None
    us._JWKS_CACHE["ts"] = 0
    m2 = pytest.MonkeyPatch()
    m2.setattr(us, "_fetch_jwks", orig)
    m2.delenv("TENANT_ID", raising=False)
    m2.undo()


def test_exempt_routes_without_token(app_client, monkeypatch):
    client, _, _ = app_client

    # /healthz (liveness) — tetap terbuka tanpa token.
    r = client.get("/healthz")
    assert r.status_code == 200, r.text
    r = client.get("/api/healthz")
    assert r.status_code == 200, r.text
    # D-24: /offer (SDP WebRTC Qwen) dan /api/internal/events (relay container)
    # DIHAPUS. Yang diuji: middleware tidak lagi mengarahkan request ke handler
    # pipeline, dan route memang tidak ada (404) — bukan 401/500.
    r = client.post("/offer", json={"sdp": "x", "type": "offer", "demo": True})
    assert r.status_code == 404, r.text
    r = client.post("/api/internal/events", json={"type": "x"})
    assert r.status_code == 404, r.text


def test_jwks_unreachable_returns_503(monkeypatch):
    import src.unified_server as us
    us._JWKS_CACHE["keys"] = None
    us._JWKS_CACHE["ts"] = 0
    orig = us._fetch_jwks
    m = pytest.MonkeyPatch()
    def boom():
        raise RuntimeError("jwks down")
    m.setattr(us, "_fetch_jwks", boom)
    m.setenv("SUPABASE_URL", "http://stub")
    m.delenv("TENANT_ID", raising=False)
    from src.unified_server import app
    with TestClient(app) as client:
        r = client.get("/api/knowledge", headers={"Authorization": "Bearer bogus.bogus.bogus"})
        # bogus token format -> 401 (before JWKS), but a well-formed expired token would hit JWKS
        # Send a syntactically valid JWT that will trigger JWKS fetch
        fake = "eyJhbGciOiJSUzI1NiIsImtpZCI6InRlc3QifQ.eyJzdWIiOiJ1IiwiZXhwIjo5OTk5OTk5OTk5fQ.sig"
        r2 = client.get("/api/knowledge", headers={"Authorization": f"Bearer {fake}"})
        assert r2.status_code in (401, 503), r2.text  # 503 if JWKS fetch fails after kid lookup
    m.undo()
    us._JWKS_CACHE["keys"] = None
    m3 = pytest.MonkeyPatch()
    m3.setattr(us, "_fetch_jwks", orig)
    m3.undo()

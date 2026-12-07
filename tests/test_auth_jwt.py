"""Task-13: verify_jwt via PyJWKClient — stubbed, no network."""
from __future__ import annotations

import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.exceptions import PyJWKClientError

import src.auth as auth_mod


def _gen_rsa():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_pem = priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    priv_pem = priv.private_bytes(serialization.Encoding.PrivateFormat.PKCS8, serialization.EncryptionAlgorithm.NoEncryption(), serialization.PrivateFormat.PKCS8 if False else serialization.PrivateFormat.TraditionalOpenSSL).decode() if False else priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    # simpler: PEM PKCS8
    priv_pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return priv, priv_pem, pub_pem


def _gen_ec():
    priv = ec.generate_private_key(ec.SECP256R1())
    pub_pem = priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    priv_pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return priv, priv_pem, pub_pem


_RSA_PRIV, RSA_PRIV_PEM, RSA_PUB_PEM = _gen_rsa()
_EC_PRIV, EC_PRIV_PEM, EC_PUB_PEM = _gen_ec()


class _FakeKey:
    def __init__(self, key_pem: str):
        self.key = key_pem


class _FakeClient:
    def __init__(self, mapping: dict, exc: Exception | None = None):
        self._mapping = mapping
        self._exc = exc

    def get_signing_key_from_jwt(self, token: str):
        if self._exc:
            raise self._exc
        hdr = jwt.get_unverified_header(token)
        kid = hdr.get("kid")
        if kid in self._mapping:
            return _FakeKey(self._mapping[kid])
        raise PyJWKClientError(f'Unable to find a signing key that matches: "{kid}"')


def _payload(extra=None, exp_offset=3600):
    # LR-08: kontrak baru — token sah wajib role=authenticated (meniru Supabase asli)
    p = {"sub": "user-1", "role": "authenticated", "exp": int(time.time()) + exp_offset}
    if extra:
        p.update(extra)
    return p


def _reset_singleton(monkeypatch):
    monkeypatch.setattr(auth_mod, "_jwk_client", None, raising=False)
    monkeypatch.setattr(auth_mod, "_jwks_uri", None, raising=False)


def test_valid_rs256(monkeypatch):
    _reset_singleton(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    monkeypatch.delenv("TENANT_ID", raising=False)
    fake = _FakeClient({"rs-kid": RSA_PUB_PEM})
    monkeypatch.setattr(auth_mod, "_get_jwk_client", lambda uri: fake)
    tok = jwt.encode(_payload(), RSA_PRIV_PEM, algorithm="RS256", headers={"kid": "rs-kid"})
    out = auth_mod.verify_jwt(tok)
    assert out["sub"] == "user-1"


def test_valid_es256(monkeypatch):
    _reset_singleton(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    monkeypatch.delenv("TENANT_ID", raising=False)
    fake = _FakeClient({"ec-kid": EC_PUB_PEM})
    monkeypatch.setattr(auth_mod, "_get_jwk_client", lambda uri: fake)
    tok = jwt.encode(_payload(), EC_PRIV_PEM, algorithm="ES256", headers={"kid": "ec-kid"})
    out = auth_mod.verify_jwt(tok)
    assert out["sub"] == "user-1"


def test_kid_unknown_401(monkeypatch):
    _reset_singleton(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    monkeypatch.delenv("TENANT_ID", raising=False)
    fake = _FakeClient({"rs-kid": RSA_PUB_PEM})
    monkeypatch.setattr(auth_mod, "_get_jwk_client", lambda uri: fake)
    tok = jwt.encode(_payload(), RSA_PRIV_PEM, algorithm="RS256", headers={"kid": "unknown-kid"})
    with pytest.raises(ValueError, match="kid not found"):
        auth_mod.verify_jwt(tok)


def test_expired_401(monkeypatch):
    _reset_singleton(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    monkeypatch.delenv("TENANT_ID", raising=False)
    fake = _FakeClient({"rs-kid": RSA_PUB_PEM})
    monkeypatch.setattr(auth_mod, "_get_jwk_client", lambda uri: fake)
    tok = jwt.encode(_payload(exp_offset=-10), RSA_PRIV_PEM, algorithm="RS256", headers={"kid": "rs-kid"})
    with pytest.raises(ValueError, match="token expired"):
        auth_mod.verify_jwt(tok)


def test_tenant_mismatch_403(monkeypatch):
    _reset_singleton(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    monkeypatch.setenv("TENANT_ID", "tenant-A")
    fake = _FakeClient({"rs-kid": RSA_PUB_PEM})
    monkeypatch.setattr(auth_mod, "_get_jwk_client", lambda uri: fake)
    tok = jwt.encode(_payload({"tenant_id": "tenant-B"}), RSA_PRIV_PEM, algorithm="RS256", headers={"kid": "rs-kid"})
    with pytest.raises(PermissionError, match="tenant mismatch"):
        auth_mod.verify_jwt(tok)


def test_tenant_runtime_rejects_token_without_tenant_claim(monkeypatch):
    """LF-007: any signed-up user's token (no tenant claim) must not reach a tenant container."""
    _reset_singleton(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    monkeypatch.setenv("TENANT_ID", "tenant-A")
    fake = _FakeClient({"rs-kid": RSA_PUB_PEM})
    monkeypatch.setattr(auth_mod, "_get_jwk_client", lambda uri: fake)
    tok = jwt.encode(_payload(), RSA_PRIV_PEM, algorithm="RS256", headers={"kid": "rs-kid"})
    with pytest.raises(PermissionError, match="no tenant claim"):
        auth_mod.verify_jwt(tok)


def test_tenant_match_ok(monkeypatch):
    _reset_singleton(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    monkeypatch.setenv("TENANT_ID", "tenant-A")
    fake = _FakeClient({"rs-kid": RSA_PUB_PEM})
    monkeypatch.setattr(auth_mod, "_get_jwk_client", lambda uri: fake)
    tok = jwt.encode(_payload({"tenant_id": "tenant-A"}), RSA_PRIV_PEM, algorithm="RS256", headers={"kid": "rs-kid"})
    out = auth_mod.verify_jwt(tok)
    assert out["tenant_id"] == "tenant-A"


def test_fetch_failed_503(monkeypatch):
    _reset_singleton(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    monkeypatch.delenv("TENANT_ID", raising=False)
    fake = _FakeClient({}, exc=PyJWKClientError("Failed to fetch JWKS: connection failed"))
    monkeypatch.setattr(auth_mod, "_get_jwk_client", lambda uri: fake)
    tok = jwt.encode(_payload(), RSA_PRIV_PEM, algorithm="RS256", headers={"kid": "rs-kid"})
    with pytest.raises(RuntimeError, match="jwks unavailable"):
        auth_mod.verify_jwt(tok)


def test_supabase_url_missing_503(monkeypatch):
    _reset_singleton(monkeypatch)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    tok = jwt.encode(_payload(), RSA_PRIV_PEM, algorithm="RS256", headers={"kid": "rs-kid"})
    with pytest.raises(RuntimeError, match="SUPABASE_URL not set"):
        auth_mod.verify_jwt(tok)


@pytest.mark.parametrize("nested_payload", [False, True])
def test_malformed_token_key_resolution_is_auth_failure(monkeypatch, nested_payload):
    """Untrusted token parsing must fail as 401 without fetching JWKS."""
    import base64
    import src.unified_server as server

    monkeypatch.setenv("SUPABASE_URL", "https://stub.invalid")
    monkeypatch.delenv("TENANT_ID", raising=False)
    monkeypatch.setattr(server, "_fetch_jwks", lambda: None)
    monkeypatch.setattr(server, "_verify_jwt", auth_mod.verify_jwt)
    client = jwt.PyJWKClient("https://stub.invalid/jwks")

    def unexpected_fetch(*args, **kwargs):
        pytest.fail("Malformed token must be rejected before any JWKS request")

    monkeypatch.setattr(client, "fetch_data", unexpected_fetch)
    monkeypatch.setattr(auth_mod, "_get_jwk_client", lambda uri: client)
    token = "not-a-jwt"
    if nested_payload:
        encode = lambda data: base64.urlsafe_b64encode(data).rstrip(b"=").decode()
        header = encode(b'{"alg":"RS256","kid":"unknown"}')
        payload = encode(b"[" * 2000 + b"0" + b"]" * 2000)
        token = f"{header}.{payload}.AA"
    with pytest.raises(ValueError):
        auth_mod.verify_jwt(token)

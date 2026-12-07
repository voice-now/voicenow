"""Helper get_bearer_token + get_ws_token — single source for token extraction.

Semantics (verbatim 8 situs):
- query `?token=` prioritas
- lalu header `Authorization: Bearer `, strip
- None bila kosong
WS variant via websocket.query_params + sec-websocket-protocol.
"""

from __future__ import annotations

from fastapi import Request, WebSocket

# ---------- JWT verification via PyJWKClient (lifespan 600) ------------------
import os as _os
import math
import time

_jwk_client = None
_jwks_uri: str | None = None


def current_project_session(claims: dict) -> bool:
    """Validate project, role, and mandatory expiry after JWT signature verification."""
    base = _os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    expiry = claims.get("exp")
    valid_expiry = type(expiry) is int or (type(expiry) is float and math.isfinite(expiry))
    return bool(base and claims.get("iss") == f"{base}/auth/v1"
                and claims.get("role") == "authenticated" and valid_expiry and expiry > time.time())


def _require_authenticated_role(payload: dict) -> None:
    """LR-08: tolak token yang bukan role=authenticated (anon key, service key,
    atau token tanpa claim role). PermissionError → middleware balas 403."""
    role = payload.get("role")
    if role != "authenticated":
        raise PermissionError(f"token role '{role or 'missing'}' bukan authenticated (LR-08)")


def _get_jwk_client(uri: str):
    global _jwk_client, _jwks_uri
    if _jwk_client is None or _jwks_uri != uri:
        import ssl

        import certifi
        from jwt import PyJWKClient

        ctx = ssl.create_default_context(cafile=certifi.where())
        _jwk_client = PyJWKClient(uri, lifespan=600, ssl_context=ctx)
        _jwks_uri = uri
    return _jwk_client


def _require_container_access(payload: dict) -> None:
    expected = _os.environ.get("TENANT_ID")
    if not expected:
        return
    claimed = payload.get("tenant_id") or (payload.get("app_metadata") or {}).get("tenant_id")
    if claimed == expected:
        return
    from src.tenant_staff_access import runtime_staff_allowed

    if runtime_staff_allowed(str(payload.get("sub") or ""), expected):
        return
    if claimed:
        raise PermissionError("tenant mismatch")
    raise PermissionError("token has no tenant claim for this tenant runtime")


def verify_jwt(token: str) -> dict:
    try:
        import src.unified_server as _us_compat  # type: ignore

        _patched = _us_compat.__dict__.get("_verify_jwt")
        if callable(_patched) and _patched is not verify_jwt and getattr(_patched, "__name__", "") != "_verify_jwt":
            try:
                return _patched(token)  # type: ignore
            except Exception as e:
                if isinstance(e, (ValueError, PermissionError, RuntimeError)):
                    raise
                try:
                    from fastapi import HTTPException as _HTTPExc  # type: ignore

                    if isinstance(e, _HTTPExc):
                        raise
                except ImportError:
                    pass
                raise ValueError(str(e)) from e
        _fj = getattr(_us_compat, "_fetch_jwks", None)
        if callable(_fj):
            jwks = _fj()
            if jwks and isinstance(jwks, dict) and jwks.get("keys"):
                import jwt as _jwt_compat  # type: ignore
                from jwt.algorithms import RSAAlgorithm  # type: ignore

                last_exc: Exception | None = None
                for k in jwks["keys"]:
                    try:
                        key = RSAAlgorithm.from_jwk(k)
                        payload = _jwt_compat.decode(token, key, algorithms=["RS256", "ES256"], options={"verify_aud": False})
                        _require_authenticated_role(payload)
                        _require_container_access(payload)
                        return payload
                    except PermissionError:
                        raise
                    except _jwt_compat.ExpiredSignatureError as e:
                        raise ValueError("token expired") from e
                    except _jwt_compat.InvalidTokenError as e:
                        last_exc = e
                        continue
                    except Exception as e:
                        last_exc = e
                        continue
                if last_exc is not None and isinstance(last_exc, _jwt_compat.InvalidTokenError):
                    raise ValueError(str(last_exc)) from last_exc
                raise ValueError("kid not found")
    except (ValueError, PermissionError):
        raise
    except Exception:
        pass
    """Verify JWT via Supabase JWKS.

    - PyJWKClient singleton lifespan 600
    - algorithms RS256 + ES256
    - exp verified by jwt.decode
    - tenant check verbatim (including pre-provisioning warning), no aud check
    """
    url = _os.environ.get("SUPABASE_URL", "").rstrip("/") + "/auth/v1/.well-known/jwks.json"
    if not url.startswith("http"):
        raise RuntimeError("SUPABASE_URL not set")
    client = _get_jwk_client(url)
    try:
        signing_key = client.get_signing_key_from_jwt(token)
    except Exception as e:
        # PyJWKClientError covers both kid-not-found and fetch failures — distinguish by message.
        # InvalidTokenError (e.g. DecodeError from deeply-nested payload/header, PYSEC-2026-4141/4142)
        # is an auth failure (401), never a raw traceback: map it to ValueError explicitly.
        try:
            import jwt as _jwt_err  # type: ignore

            if isinstance(e, _jwt_err.InvalidTokenError):
                raise ValueError(str(e)) from e
        except ImportError:
            pass
        try:
            from jwt.exceptions import PyJWKClientError

            if isinstance(e, PyJWKClientError):
                msg = str(e).lower()
                if "unable to find" in msg:
                    raise ValueError(f"kid not found: {e}") from e
                raise RuntimeError(f"jwks unavailable: {e}") from e  # noqa: TRY004
        except ImportError:
            pass
        # fallback: treat as invalid token if message hints kid, else jwks error
        msg = str(e).lower()
        if "kid" in msg or "unable to find" in msg:
            raise ValueError(f"kid not found: {e}") from e
        if "jwks" in msg or "url" in msg or "connection" in msg or "timeout" in msg:
            raise RuntimeError(f"jwks unavailable: {e}") from e
        raise
    import jwt

    try:
        payload = jwt.decode(token, signing_key.key, algorithms=["RS256", "ES256"], options={"verify_aud": False})
    except jwt.ExpiredSignatureError as e:
        raise ValueError("token expired") from e
    except jwt.InvalidTokenError as e:
        raise ValueError(str(e)) from e
    _require_authenticated_role(payload)
    _require_container_access(payload)
    return payload


def get_bearer_token(request: Request) -> str | None:
    """Extract bearer token: ?token= first, then Authorization: Bearer <token>.

    Returns stripped token or None if missing/empty — salin semantik 8 situs.
    """
    auth = request.headers.get("authorization", "")
    token = request.query_params.get("token") or (auth[7:].strip() if auth.startswith("Bearer ") else "")
    if not token:
        return None
    # query token may carry surrounding spaces (?token=  abc ) — normalize
    token = token.strip()
    return token or None


def get_ws_token(websocket: WebSocket) -> str | None:
    """WS variant: ?token= then Sec-WebSocket-Protocol: Bearer <token>."""
    token = websocket.query_params.get("token") or ""
    if token:
        token = token.strip()
        if token:
            return token
    proto = websocket.headers.get("sec-websocket-protocol", "")
    if proto.startswith("Bearer "):
        t = proto[7:].strip()
        return t or None
    return None

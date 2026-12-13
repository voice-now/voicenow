"""Server-only encryption for the in-app model credential.

The owner can save an API key for an OpenAI-compatible destination from the
first-run form. That key is never stored in plaintext, never returned and never
kept in the browser. It is Fernet-encrypted here and only the ciphertext reaches
Postgres (``public.tenant_model_config.api_key_ciphertext``).

Key material is deliberately **independent of Meta**: ``META_TOKEN_ENCRYPTION_KEY``
still protects WhatsApp credentials only, and rotating one must not break the
other. Resolution order:

1. ``MODEL_CONFIG_ENCRYPTION_KEY`` — a 32-byte url-safe Base64 Fernet key. Use
   this in production for domain separation.
2. ``JWT_SECRET`` — already a stable server-only secret in every documented
   deployment. A Fernet key is derived with HKDF-SHA256, a fixed application
   salt and a distinct ``info`` label, so the same bytes are never used for JWT
   signing and for this ciphertext.

The default Compose path therefore stores keys without asking the person for a
new secret, and no key is ever hardcoded in source. When neither variable is
available the storage fails closed with a typed error: the route reports that
secure storage is unavailable instead of falling back to plaintext.

Nothing in this module logs a secret or its ciphertext.
"""

from __future__ import annotations

import base64
import os
from collections.abc import Mapping

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ENV_KEY = "MODEL_CONFIG_ENCRYPTION_KEY"
#: Existing, stable server secret used only when no dedicated key was supplied.
_FALLBACK_SECRET_ENV = "JWT_SECRET"
_HKDF_SALT = b"voicenow.tenant-model-config.v1"
_HKDF_INFO = b"aead:model-api-key"


class CredentialStorageError(RuntimeError):
    """Secure model-credential storage is not available. Safe for a boundary."""


def _env(environ: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def _derived_cipher_key(secret: str) -> bytes:
    raw = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_HKDF_SALT,
        info=_HKDF_INFO,
    ).derive(secret.encode("utf-8"))
    return base64.urlsafe_b64encode(raw)


def storage_key_source(environ: Mapping[str, str] | None = None) -> str:
    """Which secret protects saved keys: ``dedicated``, ``derived`` or ``missing``.

    Non-secret by construction: it never returns the key itself.
    """
    source = _env(environ)
    if (source.get(ENV_KEY) or "").strip():
        return "dedicated"
    if (source.get(_FALLBACK_SECRET_ENV) or "").strip():
        return "derived"
    return "missing"


def _cipher(environ: Mapping[str, str] | None = None) -> Fernet:
    source = _env(environ)
    dedicated = (source.get(ENV_KEY) or "").strip()
    if dedicated:
        try:
            return Fernet(dedicated.encode("ascii"))
        except (ValueError, TypeError, UnicodeEncodeError) as exc:
            raise CredentialStorageError("model credential encryption key is invalid") from exc
    secret = (source.get(_FALLBACK_SECRET_ENV) or "").strip()
    if not secret:
        raise CredentialStorageError("model credential encryption is not configured")
    return Fernet(_derived_cipher_key(secret))


def storage_ready(environ: Mapping[str, str] | None = None) -> bool:
    """True when a valid cipher can be built; never raises."""
    try:
        _cipher(environ)
        return True
    except CredentialStorageError:
        return False


def encrypt_secret(value: str, environ: Mapping[str, str] | None = None) -> str:
    """Encrypt one API key. The caller owns validation; this only protects bytes."""
    if not value:
        raise CredentialStorageError("refusing to encrypt an empty secret")
    return _cipher(environ).encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(value: str, environ: Mapping[str, str] | None = None) -> str:
    """Decrypt a value produced by :func:`encrypt_secret`."""
    try:
        return _cipher(environ).decrypt(str(value).encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise CredentialStorageError("stored model credential could not be read") from exc


def key_hint(value: str) -> str:
    """Masked form for the owner: the last four characters, never the prefix."""
    text = (value or "").strip()
    return f"…{text[-4:]}" if len(text) >= 8 else ""


__all__ = [
    "ENV_KEY",
    "CredentialStorageError",
    "decrypt_secret",
    "encrypt_secret",
    "key_hint",
    "storage_key_source",
    "storage_ready",
]

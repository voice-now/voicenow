"""Tanda tangan plugin + SSRF guard.

Wire protocol (adopsi pola ``src/automation/webhook.py``):

* ``X-VoiceNow-Signature`` = hex ``HMAC-SHA256(secret, f"{timestamp}.".encode() + raw_body)``
* ``X-VoiceNow-Timestamp`` = unix seconds; selisih > 300 detik ditolak (anti-replay).

Guard SSRF memakai ulang implementasi yang sudah terbukti di
``src.automation.webhook`` (``url_is_allowed`` + ``resolve_public``): hanya
``https`` publik, resolve DNS dan tolak IP privat/loopback/link-local/reserved,
redirect mati. Satu sumber kebijakan, bukan salinan kedua yang bisa menyimpang.
"""

from __future__ import annotations

import hashlib
import hmac
import time

from src.automation.webhook import (  # noqa: F401 — re-export kebijakan SSRF
    SIGNATURE_HEADER,
    TIMEOUT_SECONDS,
    resolve_public,
    url_is_allowed,
)

TIMESTAMP_HEADER = "X-VoiceNow-Timestamp"
MAX_CLOCK_SKEW_S = 300.0


def sign_payload(secret: str, timestamp: str | int, body: bytes) -> str:
    """Tanda tangan hex atas ``timestamp.raw_body``."""
    message = f"{timestamp}.".encode() + body
    return hmac.new(str(secret).encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_payload(
    secret: str,
    timestamp: str | int,
    body: bytes,
    signature: str,
    *,
    max_skew_s: float = MAX_CLOCK_SKEW_S,
    now: float | None = None,
) -> bool:
    """``True`` bila signature cocok DAN timestamp masih dalam toleransi.

    Timestamp non-numerik, kosong, atau di masa depan lebih dari ``max_skew_s``
    diperlakukan sebagai tidak sah.
    """
    current = time.time() if now is None else now
    try:
        stamp = float(str(timestamp).strip())
    except (TypeError, ValueError):
        return False
    if abs(current - stamp) > max_skew_s:
        return False
    expected = sign_payload(secret, timestamp, body)
    return hmac.compare_digest(expected, str(signature or ""))


__all__ = [
    "MAX_CLOCK_SKEW_S",
    "SIGNATURE_HEADER",
    "TIMESTAMP_HEADER",
    "resolve_public",
    "sign_payload",
    "url_is_allowed",
    "verify_payload",
]

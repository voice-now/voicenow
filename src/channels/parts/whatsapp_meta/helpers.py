"""WhatsApp Cloud API — pure parse/format helpers and the network primitives.

Imported by ``src.channels.whatsapp_meta``; see the package docstring of
``src.channels.parts.whatsapp_meta``.
"""
from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime, timezone
from typing import Any, Mapping
from urllib.parse import urlsplit

from src.channels.base import media_kind_of
from src.contracts.d24 import MediaRef

from src.channels.whatsapp_meta import (
    DEFAULT_GRAPH_VERSION,
    MAX_BODY_CHARS,
    SERVICE_WINDOW,
    _DIGITS,
    _MEDIA_HOST_SUFFIXES,
)

def _audio_mime(value: str) -> str:
    """MIME audio dasar tanpa parameter; nilai asing diamankan ke ``audio/ogg``."""
    base = str(value or "").split(";")[0].strip().lower()
    return base if base.startswith("audio/") else "audio/ogg"


def _callback_of(idempotency_key: str) -> str:
    """Meta has no idempotency key; an opaque 64-hex callback ties the receipt to the intent."""
    return hashlib.sha256(str(idempotency_key).encode("utf-8")).hexdigest()


def graph_version() -> str:
    """Versi Graph API aktif; dikunci ke pola ``vNN.N`` supaya env tidak menyuntik URL."""
    version = os.environ.get("META_GRAPH_VERSION", DEFAULT_GRAPH_VERSION).strip()
    return version if re.fullmatch(r"v[0-9]{1,3}\.[0-9]{1,2}", version) else DEFAULT_GRAPH_VERSION


def calls_enabled() -> bool:
    """Kendali panggilan Meta hanya aktif bila diaktifkan eksplisit."""
    return os.environ.get("META_CALLING_ENABLED", "0").strip() == "1"


def normalize_recipient(to: str) -> str | None:
    """Nomor tujuan Graph API: digit saja, tanpa ``+``/spasi. ``None`` = tidak valid."""
    digits = re.sub(r"[^0-9]", "", str(to or ""))
    return digits if _DIGITS.fullmatch(digits) else None


def service_window_open(last_inbound_at: datetime | None, *, now: datetime | None = None) -> bool:
    """Jendela layanan pelanggan 24 jam masih terbuka?"""
    if last_inbound_at is None:
        return False
    current = now or datetime.now(timezone.utc)
    if last_inbound_at.tzinfo is None:
        last_inbound_at = last_inbound_at.replace(tzinfo=timezone.utc)
    return (current - last_inbound_at) <= SERVICE_WINDOW


def window_expires_at(last_inbound_at: datetime | None) -> datetime | None:
    if last_inbound_at is None:
        return None
    if last_inbound_at.tzinfo is None:
        last_inbound_at = last_inbound_at.replace(tzinfo=timezone.utc)
    return last_inbound_at + SERVICE_WINDOW


def _epoch(value: Any) -> datetime | None:
    """Timestamp provider (detik, string) → datetime UTC; tidak masuk akal → None."""
    try:
        stamp = int(str(value))
    except (TypeError, ValueError):
        return None
    # 0 = tidak ada; masa depan > 5 menit = jam provider menyimpang.
    if stamp <= 0 or stamp > int(datetime.now(timezone.utc).timestamp()) + 300:
        return None
    return datetime.fromtimestamp(stamp, tz=timezone.utc)


def _text(value: Any, limit: int = 256) -> str | None:
    return value if isinstance(value, str) and 0 < len(value) <= limit else None


def _rows(value: Mapping[str, Any], *names: str) -> list[dict[str, Any]]:
    for name in names:
        rows = value.get(name)
        if isinstance(rows, list):
            return [row for row in rows if isinstance(row, dict)]
    return []


def _media_of(message: Mapping[str, Any], kind: str) -> tuple[MediaRef, ...]:
    if kind not in ("image", "audio", "video", "document", "sticker"):
        return ()
    nested = message.get(kind)
    if not isinstance(nested, dict):
        return (MediaRef(kind=media_kind_of(kind)),)  # type: ignore[arg-type]
    return (
        MediaRef(
            kind=media_kind_of(kind),  # type: ignore[arg-type]
            mime_type=_text(nested.get("mime_type"), 120),
            provider_id=_text(nested.get("id"), 256),
            caption=_text(nested.get("caption"), MAX_BODY_CHARS),
        ),
    )


def _post_json(url: str, token: str, payload: Mapping[str, Any], *, timeout: float = 7.0) -> tuple[int, dict[str, Any]]:
    """POST Graph API. Titik jaringan — unit test mem-patch ini."""
    import httpx

    response = httpx.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json=dict(payload),
        timeout=timeout,
        follow_redirects=False,
    )
    try:
        body = response.json() if response.content else {}
    except ValueError:
        body = {}
    return response.status_code, body if isinstance(body, dict) else {}


def _post_multipart(
    url: str,
    token: str,
    *,
    files: Mapping[str, tuple[str, bytes, str]],
    data: Mapping[str, str],
    timeout: float = 20.0,
) -> tuple[int, dict[str, Any]]:
    """POST multipart ke Graph (unggah media). Titik jaringan kedua — test mem-patch ini."""
    import httpx

    response = httpx.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        files=dict(files),
        data=dict(data),
        timeout=timeout,
        follow_redirects=False,
    )
    try:
        body = response.json() if response.content else {}
    except ValueError:
        body = {}
    return response.status_code, body if isinstance(body, dict) else {}


def _get_bytes(
    url: str, token: str, *, max_bytes: int, timeout: float = 15.0
) -> tuple[int, str, bytes]:
    """GET Graph/CDN media with a size cap. Third network point — tests patch this.

    Raises ``ValueError`` when the body exceeds ``max_bytes`` (it is not read fully).
    """
    import httpx

    with httpx.stream(
        "GET",
        url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=timeout,
        follow_redirects=False,
    ) as response:
        chunks: list[bytes] = []
        size = 0
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > max_bytes:
                raise ValueError("media too large")
            chunks.append(chunk)
        return response.status_code, response.headers.get("content-type", ""), b"".join(chunks)


def _media_url_allowed(url: Any) -> bool:
    """Only an https URL on a Meta host may receive the Graph token."""
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port  # a malformed port raises ValueError
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and not parts.username
        and not parts.password
        and port in (None, 443)
        and any(host.endswith(suffix) for suffix in _MEDIA_HOST_SUFFIXES)
    )


def _error_of(body: Mapping[str, Any]) -> tuple[str | None, str]:
    """Ambil (code, detail aman) dari envelope error Graph; tidak memuat token."""
    error = body.get("error")
    if not isinstance(error, dict):
        return None, ""
    code = error.get("code")
    detail = _text(error.get("message"), 300) or ""
    subcode = error.get("error_subcode")
    if subcode:
        detail = f"{detail} (subcode {subcode})" if detail else f"subcode {subcode}"
    return (str(code) if code is not None else None), detail

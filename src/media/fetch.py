"""Ambil bytes media Meta (voice note) dengan pagar SSRF dan batas ukuran.

Alur satu unduhan:

1. ``GET {graph_base}/{version}/{media_id}`` (Bearer access token) → JSON
   ``{"url", "mime_type", "file_size"}``.
2. URL unduhan divalidasi: HTTPS wajib, host harus publik (bukan loopback,
   privat, link-local, atau nama lokal), redirect dimatikan.
3. ``GET`` bytes dengan batas ``max_bytes`` — diperiksa dari ``Content-Length``
   *dan* dari byte yang benar-benar mengalir, sehingga server tanpa header pun
   tetap tidak bisa membanjiri memori.

Token akses tidak dikirim ke URL unduhan: alamat itu sudah bertanda tangan
sendiri (query token milik Meta), dan menambahkan Bearer hanya akan membocorkan
kredensial ke CDN. Tidak ada token maupun URL penuh yang masuk log/exception.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from src.automation.webhook import url_is_allowed
from src.channels.whatsapp_meta import DEFAULT_GRAPH_VERSION, GRAPH_BASE

MAX_BYTES = 16 * 1024 * 1024
"""Batas default 16 MiB: cukup untuk voice note, jauh di bawah memori proses."""

TIMEOUT_S = 15.0

_MEDIA_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_VERSION = re.compile(r"^v[0-9]{1,3}\.[0-9]{1,2}$")


class MediaFetchError(RuntimeError):
    """Unduhan media gagal untuk alasan yang aman dilaporkan ke pemanggil.

    ``reason`` adalah kode pendek (``ssrf_blocked``, ``media_too_large``, ...)
    yang bisa dipetakan ke hasil webhook tanpa memuat URL/token.
    """

    def __init__(self, detail: str, *, reason: str = "media_unavailable") -> None:
        super().__init__(detail or "media fetch failed")
        self.reason = reason


@dataclass(frozen=True, slots=True)
class FetchedMedia:
    """Bytes media yang sudah diunduh beserta MIME-nya (asli dari Meta)."""

    data: bytes
    mime_type: str
    media_id: str

    @property
    def size(self) -> int:
        return len(self.data)


def _validated_media_id(media_id: str) -> str:
    value = str(media_id or "").strip()
    if not _MEDIA_ID.fullmatch(value):
        raise MediaFetchError("media_id tidak valid", reason="invalid_media_id")
    return value


def _validated_token(access_token: str) -> str:
    value = str(access_token or "").strip()
    if not value:
        raise MediaFetchError("access_token kosong", reason="missing_token")
    return value


def _validated_graph_base(graph_base: str) -> str:
    base = str(graph_base or "").strip().rstrip("/")
    try:
        parts = urlsplit(base)
    except ValueError as exc:
        raise MediaFetchError("graph_base tidak terbaca", reason="invalid_graph_base") from exc
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise MediaFetchError(
            "graph_base harus HTTPS tanpa kredensial", reason="invalid_graph_base"
        )
    return base


def _validated_version(graph_version: str) -> str:
    value = str(graph_version or "").strip()
    if not _VERSION.fullmatch(value):
        raise MediaFetchError("graph_version tidak valid", reason="invalid_graph_version")
    return value


def validate_download_url(url: str, *, allow_http: bool = False) -> str:
    """Kembalikan URL yang lolos kebijakan; SSRF/skema asing = :class:`MediaFetchError`.

    ``allow_http`` hanya untuk test lokal eksplisit: pemeriksaan host tetap
    dijalankan (loopback/privat tetap ditolak).
    """
    raw = str(url or "").strip()
    if not raw:
        raise MediaFetchError("URL media kosong", reason="invalid_url")
    try:
        parts = urlsplit(raw)
        port = parts.port  # noqa: B018 — port tidak sah melempar ValueError
    except ValueError as exc:
        raise MediaFetchError("URL media tidak terbaca", reason="invalid_url") from exc
    if parts.username or parts.password:
        raise MediaFetchError("URL media tidak boleh memuat kredensial", reason="url_not_allowed")
    if parts.scheme == "https":
        allowed, reason = url_is_allowed(raw)
    elif parts.scheme == "http" and allow_http:
        # Kebijakan host sama dengan webhook: periksa sebagai HTTPS agar nama
        # lokal/IP privat tetap tertolak meski skemanya di-override test.
        probe = f"https://{parts.hostname}" + (f":{port}" if port else "") + "/"
        allowed, reason = url_is_allowed(probe)
    else:
        raise MediaFetchError("URL media harus HTTPS", reason="insecure_url")
    if not allowed:
        raise MediaFetchError(reason or "URL media tidak diizinkan", reason="ssrf_blocked")
    return raw


def _error_for_status(status: int, *, scope: str) -> MediaFetchError:
    if status in (401, 403):
        return MediaFetchError(f"{scope} menolak kredensial (HTTP {status})", reason="graph_auth")
    if status == 404:
        return MediaFetchError(f"{scope}: media tidak ditemukan", reason="media_not_found")
    if status == 429:
        return MediaFetchError(f"{scope}: rate limited (HTTP 429)", reason="graph_rate_limited")
    if status >= 500:
        return MediaFetchError(f"{scope} tidak tersedia (HTTP {status})", reason="graph_unavailable")
    return MediaFetchError(f"{scope} menolak permintaan (HTTP {status})", reason="graph_error")


async def _metadata(
    client: httpx.AsyncClient,
    url: str,
    token: str,
    *,
    timeout: httpx.Timeout,
) -> dict[str, Any]:
    try:
        response = await client.get(
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout,
            follow_redirects=False,
        )
    except httpx.TimeoutException as exc:
        raise MediaFetchError("Graph timeout saat membaca metadata", reason="graph_timeout") from exc
    except httpx.HTTPError as exc:
        raise MediaFetchError(
            f"Graph transport error: {type(exc).__name__}", reason="graph_unavailable"
        ) from exc
    if not 200 <= response.status_code < 300:
        raise _error_for_status(response.status_code, scope="Graph metadata")
    try:
        body = response.json()
    except ValueError as exc:
        raise MediaFetchError("Graph metadata bukan JSON", reason="graph_invalid") from exc
    if not isinstance(body, dict):
        raise MediaFetchError("Graph metadata bukan objek JSON", reason="graph_invalid")
    return body


def _declared_size(value: Any) -> int | None:
    try:
        size = int(value)
    except (TypeError, ValueError):
        return None
    return size if size >= 0 else None


async def _download(
    client: httpx.AsyncClient,
    url: str,
    *,
    max_bytes: int,
    timeout: httpx.Timeout,
) -> tuple[bytes, str]:
    try:
        async with client.stream(
            "GET", url, timeout=timeout, follow_redirects=False
        ) as response:
            if 300 <= response.status_code < 400:
                raise MediaFetchError(
                    "redirect URL media ditolak", reason="redirect_blocked"
                )
            if not 200 <= response.status_code < 300:
                raise _error_for_status(response.status_code, scope="Graph media")
            declared = _declared_size(response.headers.get("content-length"))
            if declared is not None and declared > max_bytes:
                raise MediaFetchError(
                    f"media melebihi batas {max_bytes} byte", reason="media_too_large"
                )
            content_type = str(response.headers.get("content-type", "")).split(";")[0].strip()
            chunks: list[bytes] = []
            total = 0
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise MediaFetchError(
                        f"media melebihi batas {max_bytes} byte", reason="media_too_large"
                    )
                chunks.append(chunk)
    except httpx.TimeoutException as exc:
        raise MediaFetchError("timeout saat mengunduh media", reason="download_timeout") from exc
    except httpx.HTTPError as exc:
        raise MediaFetchError(
            f"transport error saat mengunduh media: {type(exc).__name__}",
            reason="download_unavailable",
        ) from exc
    return b"".join(chunks), content_type


async def fetch_meta_media(
    media_id: str,
    access_token: str,
    *,
    graph_base: str = GRAPH_BASE,
    graph_version: str = DEFAULT_GRAPH_VERSION,
    max_bytes: int = MAX_BYTES,
    timeout_s: float = TIMEOUT_S,
    client: httpx.AsyncClient | None = None,
    allow_http: bool = False,
) -> FetchedMedia:
    """Unduh bytes satu media Meta (voice note) dengan pagar SSRF dan ukuran.

    ``client`` boleh diinjek (test/transport bersama); tanpa injeksi klien
    sementara dibuat dan ditutup di dalam fungsi. ``allow_http`` hanya untuk
    test lokal eksplisit — produksi selalu HTTPS.
    """
    media = _validated_media_id(media_id)
    token = _validated_token(access_token)
    base = _validated_graph_base(graph_base)
    version = _validated_version(graph_version)
    if max_bytes <= 0:
        raise MediaFetchError("max_bytes harus positif", reason="invalid_max_bytes")
    timeout = httpx.Timeout(max(float(timeout_s or TIMEOUT_S), 0.1), connect=5.0)

    owns_client = client is None
    http = client or httpx.AsyncClient(follow_redirects=False)
    try:
        metadata = await _metadata(http, f"{base}/{version}/{media}", token, timeout=timeout)
        download_url = validate_download_url(str(metadata.get("url") or ""), allow_http=allow_http)
        declared_size = _declared_size(metadata.get("file_size"))
        if declared_size is not None and declared_size > max_bytes:
            raise MediaFetchError(
                f"media melebihi batas {max_bytes} byte", reason="media_too_large"
            )
        data, content_type = await _download(
            http, download_url, max_bytes=max_bytes, timeout=timeout
        )
    finally:
        if owns_client:
            await http.aclose()

    if not data:
        raise MediaFetchError("media kosong", reason="media_empty")
    mime_type = str(metadata.get("mime_type") or "").strip() or content_type
    return FetchedMedia(
        data=data,
        mime_type=mime_type or "application/octet-stream",
        media_id=media,
    )


__all__ = [
    "MAX_BYTES",
    "TIMEOUT_S",
    "FetchedMedia",
    "MediaFetchError",
    "fetch_meta_media",
    "validate_download_url",
]

"""Webhook otomasi: hanya https publik, tanpa alamat privat/lokal (SSRF), HMAC.

Dua lapis pemeriksaan:

1. `url_is_allowed()` — murah, tanpa jaringan: skema https, host bukan nama lokal,
   IP literal tidak boleh privat.
2. `resolve_public()` — dipanggil SAAT MENGIRIM: resolve DNS lalu tolak bila **salah
   satu** alamatnya privat, loopback, link-local, reserved, atau multicast. Ini
   menutup celah DNS yang menunjuk ke jaringan dalam (nama publik, IP privat).

Kiriman dilakukan ke IP yang sudah diperiksa, dengan SNI dan header Host tetap
nama aslinya, dan **redirect dimatikan** supaya server tidak bisa mengalihkan ke
alamat lain. Tanda tangan memakai HMAC-SHA256 atas body mentah dengan rahasia per
tenant; rahasia tidak pernah masuk log atau respons API.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
from urllib.parse import urlsplit

ALLOWED_SCHEMES = ("https",)
BLOCKED_HOST_SUFFIXES = (".internal", ".local", ".localhost", ".localdomain", ".home.arpa")
BLOCKED_HOSTS = ("localhost", "metadata.google.internal", "instance-data")
SIGNATURE_HEADER = "X-VoiceNow-Signature"
TIMEOUT_SECONDS = 10.0
DEFAULT_PORT = 443


def _host_allowed(host: str) -> tuple[bool, str]:
    lowered = host.lower().strip("[]")
    if not lowered:
        return False, "Alamat web belum diisi."
    if lowered in BLOCKED_HOSTS or any(lowered.endswith(s) for s in BLOCKED_HOST_SUFFIXES):
        return False, "Alamat web harus alamat publik, bukan alamat lokal."
    try:
        ip = ipaddress.ip_address(lowered)
    except ValueError:
        return True, ""
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
        return False, "Alamat web harus alamat publik, bukan alamat lokal."
    return True, ""


def url_is_allowed(url: str) -> tuple[bool, str]:
    """(boleh, alasan). Alasan sudah berupa kalimat yang bisa ditampilkan di UI."""
    raw = str(url or "").strip()
    if not raw:
        return False, "Isi alamat web yang diawali https://"
    try:
        parts = urlsplit(raw)
    except ValueError:
        return False, "Alamat web tidak terbaca."
    if parts.scheme not in ALLOWED_SCHEMES:
        return False, "Alamat web harus diawali https://"
    if not parts.hostname:
        return False, "Alamat web harus memuat nama host."
    try:
        parts.port  # noqa: B018 — port tidak sah melempar ValueError
    except ValueError:
        return False, "Port alamat web tidak sah."
    return _host_allowed(parts.hostname)


def _public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified)


def resolve_public(url: str, *, resolver=None) -> tuple[bool, str, list[str]]:
    """(boleh, alasan, daftar IP). Resolve DNS dan periksa SEMUA alamatnya.

    `resolver` bisa diinjek untuk pengujian: callable(host, port) -> list[str].
    Tanpa resolver, memakai `socket.getaddrinfo`.
    """
    import socket

    allowed, reason = url_is_allowed(url)
    if not allowed:
        return False, reason, []
    parts = urlsplit(str(url).strip())
    host = str(parts.hostname or "")
    port = parts.port or DEFAULT_PORT
    try:
        if resolver is not None:
            addresses = [str(a) for a in resolver(host, port)]
        else:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = [str(info[4][0]) for info in infos]
    except Exception:
        return False, "Alamat web tidak bisa dihubungi dari server.", []
    if not addresses:
        return False, "Alamat web tidak bisa dihubungi dari server.", []
    for raw in addresses:
        try:
            ip = ipaddress.ip_address(raw.split("%")[0])
        except ValueError:
            return False, "Alamat web tidak bisa dihubungi dari server.", []
        if not _public_ip(ip):
            # DNS menunjuk ke jaringan dalam: tolak, jangan kirim.
            return False, "Alamat web harus alamat publik, bukan alamat lokal.", []
    return True, "", addresses


def sign_payload(secret: str, body: bytes) -> str:
    """Tanda tangan hex HMAC-SHA256 atas body mentah."""
    return hmac.new(str(secret).encode("utf-8"), body, hashlib.sha256).hexdigest()


def verify_payload(secret: str, body: bytes, signature: str) -> bool:
    expected = sign_payload(secret, body)
    return hmac.compare_digest(expected, str(signature or ""))


def headers_for(secret: str, body: bytes) -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        SIGNATURE_HEADER: sign_payload(secret, body),
        "User-Agent": "VoiceNow-Automation/1",
    }


def redact(url: str) -> str:
    """Alamat untuk log: buang query dan fragmen (bisa memuat token)."""
    try:
        parts = urlsplit(str(url or ""))
    except ValueError:
        return ""
    if not parts.hostname:
        return ""
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{parts.hostname}{port}{parts.path}"


_TEMPLATE_IP = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def looks_like_template_placeholder(url: str) -> bool:
    """Isian `[...]` belum diganti; pemeriksaan otomasi sudah menolaknya lebih dulu."""
    return bool(re.search(r"\[[^\]]+\]", str(url or "")))


_ = _TEMPLATE_IP  # dipertahankan untuk pemanggil historis

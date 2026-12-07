"""Transport efek otomasi di host (D-24) — tanpa container tenant.

Pengganti ``src/automation/container.py`` (dihapus bersama model container
per-tenant). Yang dipindahkan ke sini hanya bagian yang memang berjalan di host:

* :meth:`HostTransport.webhook` — POST keluar ke sistem pelanggan dengan
  perlindungan SSRF (resolve dulu, kunci ke IP, SNI + Host asli, redirect
  ditolak) dan tanda tangan HMAC per tenant.

Pengiriman WhatsApp ke pelanggan TIDAK lagi lewat sini; kanal resmi Meta
(``src/channels/whatsapp_meta.py``) adalah jalur tunggal egress.
"""

from __future__ import annotations

import json
import sys
from typing import Any

__all__ = ["HostTransport"]


class HostTransport:
    """Transport untuk satu otomasi pada satu tenant (sisi host)."""

    def __init__(self, tenant_id: str, *, secret: str | None = None, webhook_fn=None) -> None:
        self.tenant_id = str(tenant_id)
        self._secret = secret
        self._webhook_fn = webhook_fn

    def webhook(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Kirim ke sistem lain: DNS diperiksa saat mengirim, wajib berkunci.

        Tanpa kunci per tenant kiriman DITOLAK dan alasannya dicatat (D-19 §5.4):
        tanda tangan HMAC dengan kunci kosong tidak melindungi apa pun.
        """
        from src.automation.webhook import headers_for, redact, resolve_public

        allowed, reason, addresses = resolve_public(url)
        if not allowed:
            return {"status": "failed", "reason": reason}
        secret = str(self._secret or "").strip()
        if not secret:
            print(
                f"[automation] webhook ditolak tanpa kunci tenant: {redact(url)}",
                file=sys.stderr,
            )
            return {"status": "failed", "reason": "kunci_webhook_belum_disiapkan"}

        body = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
        headers = headers_for(secret, body)
        if self._webhook_fn is not None:
            try:
                return self._webhook_fn(url, payload or {}) or {"status": "failed"}
            except Exception as e:  # noqa: BLE001 - pengirim tidak boleh menjatuhkan job
                return {"status": "failed", "reason": f"webhook_error:{type(e).__name__}"}
        return _post_webhook(url, addresses[0], body, headers)


def _post_webhook(url: str, address: str, body: bytes, headers: dict[str, str]) -> dict[str, Any]:
    """POST ke IP yang sudah diperiksa, dengan SNI + Host nama aslinya.

    Redirect dimatikan: server penerima tidak boleh mengalihkan kiriman ke alamat
    yang belum diperiksa (celah SSRF tidak berujung).
    """
    import httpx

    from src.automation.webhook import DEFAULT_PORT, TIMEOUT_SECONDS

    parts = httpx.URL(url)
    host = parts.host
    port = parts.port or DEFAULT_PORT
    literal = f"[{address}]" if ":" in address else address
    target = parts.copy_with(scheme="https", host=literal, port=port)
    headers = {**headers, "Host": f"{host}:{port}" if port != DEFAULT_PORT else host}
    try:
        with httpx.Client() as client:
            response = client.post(
                target,
                content=body,
                headers=headers,
                timeout=TIMEOUT_SECONDS,
                follow_redirects=False,
                extensions={"sni_hostname": host},
            )
    except Exception as e:  # noqa: BLE001
        return {"status": "failed", "reason": f"webhook_error:{type(e).__name__}"}
    if 300 <= response.status_code < 400:
        return {"status": "failed", "reason": "webhook_redirect_ditolak"}
    if response.status_code >= 400:
        return {"status": "failed", "reason": f"http_{response.status_code}"}
    return {"status": "sent"}

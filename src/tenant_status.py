"""Status kanal tenant — **stateless** (D-24), dibaca dari ``public.channel_bindings``.

D-24 menghapus profil WhatsApp Web/QR per container, tunnel SSH, dan volume host. Karena
itu tidak ada lagi ``.wa_session/wa_status.json``, ``/api/tenant/wa-status`` di dalam
container, atau fallback file global host (sumber bug 27 Sep: file basi membuat UI
"Waiting QR" abadi dan halaman integrasi salah tenant).

Sumber kebenaran sekarang **satu**: baris ``public.channel_bindings`` untuk kanal
``whatsapp`` (status ``pending | active | revoked | error``). Status Meta adalah fakta
server-side, jadi **tidak** menjadi basi karena waktu seperti sesi QR — hanya binding
``pending`` yang dianggap terbengkalai setelah :data:`WA_STATUS_STALE_S`.

Kosakata lama (``logged_in`` | ``qr_pending`` | ``offline``) **dipertahankan** karena
masih dipakai UI dan route lain; pemetaannya:

* ``logged_in``  ← binding ``active`` (nomor terhubung, Meta Cloud API)
* ``qr_pending`` ← binding ``pending`` (Embedded Signup belum selesai / menunggu review)
* ``offline``    ← belum ada binding, ``revoked``, ``error``, atau binding pending basi
* ``unknown``    ← DB tak terjangkau (fail-open: jangan mengklaim status apa pun)

Tidak pernah ada klaim "QR" di jalur D-24: ``qr_pending`` di sini berarti *binding
pending*, bukan kode QR yang menunggu dipindai.
"""

from __future__ import annotations

import re
import sys

# Binding ``pending`` lebih tua dari ini dianggap terbengkalai (Embedded Signup tidak
# selesai). Nilai sama dengan ambang "file status basi" era container supaya UI tidak
# berubah perilaku; status ``active`` tidak pernah basi karena ia fakta server-side.
WA_STATUS_STALE_S = 600.0

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

#: Status binding → kosakata status kanal yang dipakai UI/route lama.
_BINDING_STATUS_MAP = {
    "active": "logged_in",
    "pending": "qr_pending",
    "error": "offline",
    "revoked": "offline",
}


def _psql(sql: str, tuples_only: bool = True) -> str:
    """Indirection kecil supaya test bisa mem-patch tanpa DB."""
    from src.control_plane import db

    return db.psql(sql, tuples_only)


def _binding_row(tenant_id: str) -> list[str] | None:
    """Baris binding WhatsApp tenant: ``[status, age_seconds, mode, external_id]``."""
    if not _UUID_RE.match((tenant_id or "").strip()):
        return None
    esc = tenant_id.replace("'", "''")
    out = _psql(
        "SELECT status, coalesce(extract(epoch from (now() - updated_at))::text, ''), mode, "
        "coalesce(external_id, '') FROM public.channel_bindings "
        f"WHERE tenant_id = '{esc}' AND channel = 'whatsapp' "
        "ORDER BY (status = 'active') DESC, updated_at DESC LIMIT 1"
    )
    for line in out.splitlines():
        if line.strip():
            return [part.strip() for part in line.split("|")]
    return None


def channel_status_for_tenant(tenant_id: str) -> str:
    """Status kanal WhatsApp tenant: ``active|pending|revoked|error|missing|unknown``.

    ``unknown`` = DB tidak terjangkau (fail-open; jangan mengklaim apa pun).
    """
    try:
        row = _binding_row(tenant_id)
    except Exception as e:  # noqa: BLE001 - status kanal tidak boleh mematikan halaman
        print(f"[channel-status] baca channel_bindings gagal: {e}", file=sys.stderr)
        return "unknown"
    if not row:
        return "missing"
    return row[0] if row[0] in ("active", "pending", "revoked", "error") else "unknown"


def wa_status_for_tenant(tenant_id: str, log_prefix: str = "[wa-status]") -> str:
    """Kosakata status kanal lama untuk satu tenant (``logged_in|qr_pending|offline``)."""
    try:
        row = _binding_row(tenant_id)
    except Exception as e:  # noqa: BLE001
        print(f"{log_prefix} channel_bindings tak terbaca ({e}) — unknown", file=sys.stderr)
        return "unknown"
    if not row:
        return "offline"
    status = row[0]
    if status == "pending":
        try:
            age = float(row[1]) if len(row) > 1 and row[1] else 0.0
        except ValueError:
            age = 0.0
        if age > WA_STATUS_STALE_S:
            print(f"{log_prefix} binding pending basi ({int(age)}s) — offline")
            return "offline"
    return _BINDING_STATUS_MAP.get(status, "offline")


def wa_status_for_token(token: str | None, log_prefix: str = "[wa-status]") -> str:
    """Status kanal WhatsApp pemilik token JWT (kontrak lama, sumber baru).

    1) sub JWT → tenant milik sub → ``channel_bindings``.
    2) Tanpa/rusak token, bukan UUID, atau DB gagal → ``offline`` / ``unknown``
       (fail-open: tidak pernah mengklaim terhubung, tidak pernah mengklaim QR).
    """
    sub = None
    if token:
        try:
            from src.auth import verify_jwt

            sub = str(verify_jwt(token).get("sub") or "").strip() or None
        except Exception:
            sub = None
    if not sub or not _UUID_RE.match(sub):
        return "offline"
    try:
        tenant_id = _tenant_for_owner(sub)
    except Exception as e:  # noqa: BLE001
        print(f"{log_prefix} tenant owner tak terbaca ({e}) — unknown", file=sys.stderr)
        return "unknown"
    if not tenant_id:
        return "offline"
    return wa_status_for_tenant(tenant_id, log_prefix)


def _tenant_for_owner(owner_id: str) -> str:
    """Tenant terbaru milik ``owner_id`` (pola sama dengan route status lain)."""
    esc = owner_id.replace("'", "''")
    out = _psql(
        "SELECT id::text FROM public.tenants "
        f"WHERE owner_id = '{esc}' ORDER BY created_at DESC LIMIT 1"
    )
    for line in out.splitlines():
        value = line.strip()
        if _UUID_RE.match(value):
            return value
    return ""


def channel_status_payload(tenant_id: str) -> dict:
    """Payload status kanal untuk API: status + mode + nomor tampilan (tanpa secret)."""
    status = channel_status_for_tenant(tenant_id)
    row: list[str] | None = None
    try:
        row = _binding_row(tenant_id)
    except Exception:  # noqa: BLE001 - payload hiasan, status sudah dihitung
        row = None
    return {
        "channel": "whatsapp",
        "status": status,
        "binding_status": row[0] if row else None,
        "mode": row[2] if row and len(row) > 2 else None,
        "phone_number_id": row[3] if row and len(row) > 3 else None,
        "qr": False,  # D-24: tidak ada jalur QR/WhatsApp Web
        "source": "channel_bindings",
    }


__all__ = [
    "WA_STATUS_STALE_S",
    "channel_status_for_tenant",
    "channel_status_payload",
    "wa_status_for_tenant",
    "wa_status_for_token",
]

"""Adapter WhatsApp — Meta Cloud API (Messaging + Coexistence + Calling).

Ini satu-satunya kanal yang **aktif** pada D-24 v1. Semua ingress/egress WhatsApp
melewati kelas di modul ini supaya sisa control plane tidak pernah menyentuh
Graph API secara langsung.

Batas bukti (28 November 2026):

* Messaging standar (teks, status, media) sudah terbukti di staging.
* Tiga field Coexistence (``history``, ``smb_app_state_sync``,
  ``smb_message_echoes``) masih menunggu izin Tech Provider/App Review Meta
  (subcode 1929002) — di sini diparse *defensif* dan dikembalikan sebagai
  ``PendingField``, bukan crash dan bukan klaim berhasil.
* **Calling API belum terbukti**: nomor staging masih ``TIER_250`` sehingga Meta
  menolak ``code=138015 / subcode=2593145``; panggilan Cloud API baru tersedia
  pada messaging limit ``>= 2.000``. Setiap bentuk payload panggilan ditandai
  ``TODO(verify)`` dan kendali panggilan digerbangi env ``META_CALLING_ENABLED``.

Keamanan: token akses tidak pernah dicetak/log. Dekripsi kredensial memakai jalur
tunggal :mod:`src.meta_channel` (Fernet dengan ``META_TOKEN_ENCRYPTION_KEY``) —
modul ini tidak membuka jalur kripto kedua.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping
from urllib.parse import urlsplit

from src.channels.base import (
    ChannelAdapter,
    ChannelSendError,
    ChannelSendResult,
    ContactRef,
    InboundParse,
    PendingField,
    header_value,
    media_kind_of,
)
from src.contracts.d24 import (
    CHANNEL_CAPABILITIES,
    ChannelCapability,
    ChannelInboundEvent,
    MediaRef,
)

GRAPH_BASE = "https://graph.facebook.com"
DEFAULT_GRAPH_VERSION = "v27.0"
SERVICE_WINDOW = timedelta(hours=24)
MAX_BODY_CHARS = 4096

# TODO(verify): not in docs/03-verified-api-reference.md yet. Media audio list
# from the public Cloud API docs (AAC/AMR/MP3/MP4/OGG-Opus, max 16 MB).
AUDIO_MIME_TYPES: frozenset[str] = frozenset(
    {"audio/aac", "audio/amr", "audio/mpeg", "audio/mp4", "audio/ogg"}
)
MAX_AUDIO_BYTES = 16 * 1024 * 1024
# Media-download hosts that may receive the Graph token.
_MEDIA_HOST_SUFFIXES = (".fbsbx.com", ".facebook.com", ".whatsapp.net")

# Field Coexistence yang sudah dipetakan tetapi masih menunggu izin Meta.
PENDING_COEXISTENCE_FIELDS: tuple[str, ...] = (
    "history",
    "smb_app_state_sync",
    "smb_message_echoes",
)

# Tolak pesan karena jendela 24 jam habis: Meta memakai 131047 (dan 470 pada
# jalur lama). Angka lain sengaja TIDAK dianggap kebutuhan template.
TEMPLATE_REQUIRED_CODES = frozenset({"131047", "470"})
RETRYABLE_CODES = frozenset({"131016", "131056", "1", "2"})

# Riwayat ditolak pelanggan saat share chat (bukti 27 Nov 2026).
HISTORY_DECLINED_CODE = "2593109"

CALL_EVENTS = {
    "connect": "call_started",
    "call_started": "call_started",
    "terminate": "call_ended",
    "call_ended": "call_ended",
    "ended": "call_ended",
}

_DIGITS = re.compile(r"^[0-9]{7,20}$")

_AUDIO_EXTENSIONS: Mapping[str, str] = {
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/aac": "aac",
    "audio/amr": "amr",
}
"""MIME audio yang didukung Meta → ekstensi berkas unggahan."""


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


class WhatsAppMetaAdapter(ChannelAdapter):
    """Implementasi penuh WhatsApp Cloud API di atas :class:`ChannelAdapter`."""

    kind = "whatsapp"
    display_name = "WhatsApp"

    # -- kapabilitas ------------------------------------------------------
    def capabilities(self) -> ChannelCapability:
        """Kapabilitas kanal dari katalog beku Wave 0.

        ``voice=True`` berarti kanal *mendukung* panggilan; apakah panggilan
        benar-benar bisa dipakai saat ini dibaca terpisah dari :func:`calls_enabled`
        (nomor staging masih TIER_250 sehingga Calling API belum terbukti).
        """
        return CHANNEL_CAPABILITIES[self.kind]

    # -- verifikasi webhook ----------------------------------------------
    def verify_signature(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        """``X-Hub-Signature-256: sha256=<hex>`` = HMAC-SHA256(raw body, META_APP_SECRET).

        Fail closed: secret kosong, header hilang/salah bentuk, atau body bukan
        bytes → False. Perbandingan constant-time.
        """
        secret = os.environ.get("META_APP_SECRET", "")
        signature = header_value(headers, "X-Hub-Signature-256").strip()
        if not secret or not signature or not isinstance(raw_body, (bytes, bytearray)):
            return False
        if len(signature) != 71 or not signature.startswith("sha256="):
            return False
        expected = "sha256=" + hmac.new(
            secret.encode("utf-8"), bytes(raw_body), hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(signature.encode("utf-8"), expected.encode("utf-8"))

    # -- ingress ----------------------------------------------------------
    def parse(self, payload: Mapping[str, Any], *, tenant_id: str) -> InboundParse:
        """Normalisasi webhook WhatsApp (messages/statuses/calls + Coexistence).

        Tidak pernah melempar untuk bentuk payload yang belum terbukti; field yang
        belum boleh diproses dilaporkan di ``pending`` dan bentuk asing di
        ``unsupported``.
        """
        if not isinstance(payload, Mapping):
            return InboundParse(unsupported=("payload:bukan-object",))
        if payload.get("object") != "whatsapp_business_account":
            return InboundParse(unsupported=(f"object:{payload.get('object')}",))
        entries = payload.get("entry")
        if not isinstance(entries, list):
            return InboundParse(unsupported=("entry:bukan-list",))

        events: list[ChannelInboundEvent] = []
        pending: list[PendingField] = []
        unsupported: list[str] = []
        contacts: list[ContactRef] = []

        for entry in entries:
            if not isinstance(entry, Mapping):
                unsupported.append("entry:bukan-object")
                continue
            changes = entry.get("changes")
            if not isinstance(changes, list):
                unsupported.append("changes:bukan-list")
                continue
            for change in changes:
                if not isinstance(change, Mapping):
                    unsupported.append("change:bukan-object")
                    continue
                field = str(change.get("field") or "")
                value = change.get("value")
                if not isinstance(value, Mapping):
                    continue
                # TODO(verify): envelope `account_update` belum ada di referensi
                # terverifikasi; hanya marker reconnect yang dipetakan.
                if field == "account_update":
                    events.extend(self._parse_account_update(value, tenant_id=tenant_id))
                    continue
                phone = _text((value.get("metadata") or {}).get("phone_number_id"), 32) if isinstance(value.get("metadata"), Mapping) else None
                if field in ("messages", "calls"):
                    contacts.extend(self._parse_contacts(value))
                    events.extend(self._parse_messages(value, tenant_id=tenant_id, phone=phone))
                    events.extend(self._parse_statuses(value, tenant_id=tenant_id, phone=phone))
                    events.extend(self._parse_calls(value, tenant_id=tenant_id, phone=phone))
                    continue
                if field in PENDING_COEXISTENCE_FIELDS:
                    pending.append(self._pending_field(field, value))
                    continue
                unsupported.append(f"field:{field or 'kosong'}")

        return InboundParse(
            events=tuple(events),
            pending=tuple(pending),
            unsupported=tuple(unsupported),
            contacts=tuple(contacts),
            provider={"channel": self.kind, "tenant_id": tenant_id},
        )

    # -- ingress: kontak ---------------------------------------------------
    def _parse_contacts(self, value: Mapping[str, Any]) -> list[ContactRef]:
        out: list[ContactRef] = []
        for row in _rows(value, "contacts"):
            wa_id = _text(row.get("wa_id"), 64) or _text(row.get("user_id"), 64)
            if not wa_id:
                continue
            profile = row.get("profile") if isinstance(row.get("profile"), Mapping) else {}
            out.append(ContactRef(wa_id=wa_id, name=_text(profile.get("name") if profile else None, 200)))
        return out

    # -- ingress: pesan ----------------------------------------------------
    def _parse_messages(
        self, value: Mapping[str, Any], *, tenant_id: str, phone: str | None
    ) -> list[ChannelInboundEvent]:
        events: list[ChannelInboundEvent] = []
        for message in _rows(value, "messages"):
            event_id = _text(message.get("id"), 256)
            sender = _text(message.get("from"), 64)
            if not event_id or not sender:
                continue
            occurred = _epoch(message.get("timestamp")) or datetime.now(timezone.utc)
            kind = str(message.get("type") or "unknown")[:40]
            body: str | None = None
            media: tuple[MediaRef, ...] = ()
            if kind == "text":
                text = message.get("text")
                if isinstance(text, Mapping):
                    raw = text.get("body")
                    body = raw[:MAX_BODY_CHARS] if isinstance(raw, str) and raw.strip() else None
            elif kind == "button":
                button = message.get("button")
                if isinstance(button, Mapping):
                    body = _text(button.get("text"), MAX_BODY_CHARS)
            elif kind == "interactive":
                interactive = message.get("interactive")
                if isinstance(interactive, Mapping):
                    reply = interactive.get("button_reply") or interactive.get("list_reply")
                    if isinstance(reply, Mapping):
                        body = _text(reply.get("title"), MAX_BODY_CHARS)
            else:
                media = _media_of(message, kind)
                body = next((ref.caption for ref in media if ref.caption), None)
            events.append(
                ChannelInboundEvent(
                    channel=self.kind,
                    tenant_id=tenant_id,
                    event_id=event_id,
                    kind="message",
                    sender=sender,
                    recipient=phone or "",
                    occurred_at=occurred,
                    text=body,
                    media=media,
                    provider_thread_id=sender,
                    raw={"type": kind, "message_type": kind},
                )
            )
        return events

    # -- ingress: status ---------------------------------------------------
    def _parse_statuses(
        self, value: Mapping[str, Any], *, tenant_id: str, phone: str | None
    ) -> list[ChannelInboundEvent]:
        events: list[ChannelInboundEvent] = []
        for status in _rows(value, "statuses"):
            provider_id = _text(status.get("id"), 256)
            peer = _text(status.get("recipient_id"), 64)
            state = status.get("status")
            if not provider_id or state not in ("sent", "delivered", "read", "failed"):
                continue
            callback = _text(status.get("biz_opaque_callback_data"), 512) or ""
            events.append(
                ChannelInboundEvent(
                    channel=self.kind,
                    tenant_id=tenant_id,
                    event_id=f"{provider_id}:{state}",
                    kind="status",
                    sender=phone or "",
                    recipient=peer or "",
                    occurred_at=_epoch(status.get("timestamp")) or datetime.now(timezone.utc),
                    text=str(state),
                    provider_thread_id=peer,
                    raw={"provider_id": provider_id, "status": state, "callback": callback},
                )
            )
        return events

    # -- ingress: panggilan (TODO(verify) — belum terbukti) ----------------
    def _parse_calls(
        self, value: Mapping[str, Any], *, tenant_id: str, phone: str | None
    ) -> list[ChannelInboundEvent]:
        """TODO(verify) 28 Nov 2026: bentuk payload ``calls`` belum terverifikasi.

        Asumsi yang dipakai (dari referensi Calling API + jejak implementasi lama):
        item berisi ``id``, ``from``, ``event`` (``connect``/``terminate``),
        opsional ``direction`` dan ``session.sdp``. Nomor staging masih TIER_250
        sehingga tidak ada panggilan Cloud API nyata yang bisa dijadikan bukti.
        Bentuk yang tidak dikenal diabaikan, bukan ditebak.
        """
        events: list[ChannelInboundEvent] = []
        for call in _rows(value, "calls"):
            call_id = _text(call.get("id"), 256) or _text(call.get("call_id"), 256)
            peer = _text(call.get("from"), 64)
            marker = str(call.get("event") or "").strip().lower()
            kind = CALL_EVENTS.get(marker)
            if not call_id or not peer or not kind:
                continue
            if call.get("direction") == "BUSINESS_INITIATED":
                continue  # hanya panggilan masuk pelanggan yang dilayani agen
            session = call.get("session") if isinstance(call.get("session"), Mapping) else {}
            events.append(
                ChannelInboundEvent(
                    channel=self.kind,
                    tenant_id=tenant_id,
                    event_id=f"{call_id}:{marker}",
                    kind=kind,  # type: ignore[arg-type]
                    sender=peer,
                    recipient=phone or "",
                    occurred_at=_epoch(call.get("timestamp")) or datetime.now(timezone.utc),
                    text=None,
                    provider_thread_id=peer,
                    raw={
                        "call_id": call_id,
                        "event": marker,
                        "sdp_type": session.get("sdp_type") if session else None,
                        "unverified_shape": True,
                    },
                )
            )
        return events

    # -- ingress: account_update / reconnect -------------------------------
    def _parse_account_update(
        self, value: Mapping[str, Any], *, tenant_id: str
    ) -> list[ChannelInboundEvent]:
        marker = None
        for source in (value.get("account_update"), value.get("waba_info"), value):
            if isinstance(source, Mapping):
                candidate = _text(source.get("event"), 40)
                if candidate in ("PARTNER_REMOVED", "ACCOUNT_OFFBOARDED"):
                    marker = candidate
                    break
        if not marker:
            return []
        metadata = value.get("metadata") if isinstance(value.get("metadata"), Mapping) else {}
        waba = _text(value.get("waba_id"), 32) or _text(metadata.get("waba_id"), 32) or ""
        phone = _text(metadata.get("phone_number_id"), 32) or ""
        return [
            ChannelInboundEvent(
                channel=self.kind,
                tenant_id=tenant_id,
                event_id=f"account_update:{marker}:{phone or waba}",
                kind="unknown",
                sender=waba,
                recipient=phone,
                occurred_at=_epoch(value.get("timestamp")) or datetime.now(timezone.utc),
                text=marker,
                provider_thread_id=phone or waba or None,
                raw={"field": "account_update", "event": marker, "waba_id": waba},
            )
        ]

    # -- ingress: coexistence yang masih menunggu --------------------------
    def _pending_field(self, field: str, value: Mapping[str, Any]) -> PendingField:
        """Laporkan field Coexistence sebagai *pending*, bukan diproses.

        TODO(verify): aktifkan pemrosesan setelah Tech Provider/App Review
        menyetujui ketiga field ini (subcode 1929002). Penolakan share riwayat
        (kode 2593109) dicatat sebagai alasan yang bisa ditampilkan ke owner.
        """
        detail = "menunggu izin Tech Provider/App Review Meta (subcode 1929002)"
        if field == "history" and self._history_declined(value):
            detail = f"pelanggan menolak berbagi riwayat (kode {HISTORY_DECLINED_CODE})"
        return PendingField(field=field, reason="tech_provider_review", detail=detail)

    @staticmethod
    def _history_declined(value: Mapping[str, Any]) -> bool:
        candidates: list[Any] = []
        top = value.get("errors")
        if isinstance(top, list):
            candidates.extend(top)
        for name in ("history", "messages"):
            for row in _rows(value, name):
                if isinstance(row.get("errors"), list):
                    candidates.extend(row["errors"])
        return any(
            isinstance(entry, Mapping) and str(entry.get("code")) == HISTORY_DECLINED_CODE
            for entry in candidates
        )

    # -- tenant resolution -------------------------------------------------
    def resolve_tenant(self, binding_hint: Any) -> str | None:
        """Petakan ``phone_number_id``/baris binding ke tenant (DB read, lazy)."""
        if isinstance(binding_hint, Mapping):
            tenant = binding_hint.get("tenant_id")
            if tenant:
                return str(tenant)
            external = binding_hint.get("external_id") or binding_hint.get("phone_number_id")
        else:
            external = binding_hint
        if not isinstance(external, str) or not re.fullmatch(r"[0-9]{1,32}", external):
            return None
        try:
            from src import meta_channel

            return meta_channel.tenant_for_phone_number_id(external)
        except Exception:  # noqa: BLE001 — lookup opsional; webhook tetap 403/200 sesuai signature
            return None

    # -- kredensial -------------------------------------------------------
    def _resolve_token(self, binding: Mapping[str, Any], phone_id: str) -> str:
        """Token akses: dari binding (sudah didekripsi) atau vault :mod:`src.meta_channel`."""
        token = binding.get("access_token")
        if isinstance(token, str) and token.strip():
            return token.strip()
        tenant = binding.get("tenant_id")
        if not isinstance(tenant, str) or not tenant.strip():
            raise ChannelSendError(
                "channel credentials are not available yet", code="credentials_missing"
            )
        try:
            from src import meta_channel

            waba, phone, decrypted = meta_channel.channel_credentials(tenant)
        except Exception as exc:  # noqa: BLE001 — dipetakan ke hasil kirim bertipe
            raise ChannelSendError(
                "channel credentials could not be decrypted", code="credentials_unavailable"
            ) from exc
        expected_waba = binding.get("waba_id")
        if phone != phone_id or (expected_waba and expected_waba != waba):
            raise ChannelSendError("binding kanal berubah", code="credentials_binding_changed")
        if not decrypted:
            raise ChannelSendError(
                "kredensial kanal kosong", code="credentials_missing"
            )
        return decrypted

    def _phone_number_id(self, binding: Mapping[str, Any]) -> str | None:
        value = binding.get("phone_number_id") or binding.get("external_id")
        if isinstance(value, str) and re.fullmatch(r"[0-9]{1,32}", value):
            return value
        tenant = binding.get("tenant_id")
        if isinstance(tenant, str) and tenant.strip():
            try:
                from src import meta_channel

                _waba, phone, _token = meta_channel.channel_credentials(tenant)
                return phone
            except Exception:  # noqa: BLE001
                return None
        return None

    # -- egress -----------------------------------------------------------
    async def send_text(
        self,
        binding: Mapping[str, Any],
        to: str,
        text: str,
        *,
        last_inbound_at: datetime | None = None,
        idempotency_key: str | None = None,
    ) -> ChannelSendResult:
        """Kirim teks bebas. Di luar jendela 24 jam → ``template_required``.

        ``last_inbound_at`` wajib diberikan pemanggil yang punya riwayat Human
        Inbox; tanpa itu jendela tidak bisa dibuktikan dan pemanggil harus
        mengirim template lebih dulu.
        """
        if not text or not str(text).strip():
            return ChannelSendResult.failed("isi pesan kosong", error_code="empty_text")
        recipient = normalize_recipient(to)
        if not recipient:
            return ChannelSendResult.failed(
                "nomor tujuan tidak valid", error_code="invalid_recipient"
            )
        if not service_window_open(last_inbound_at):
            return ChannelSendResult.template_required(
                "jendela layanan 24 jam tertutup: kirim template yang disetujui Meta"
            )
        phone_id = self._phone_number_id(binding)
        if not phone_id:
            return ChannelSendResult.not_enabled(
                "binding WhatsApp belum siap (phone_number_id/kredensial tidak ditemukan)"
            )
        try:
            token = self._resolve_token(binding, phone_id)
        except ChannelSendError as exc:
            return ChannelSendResult.not_enabled(str(exc))
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient,
            "type": "text",
            "text": {"body": str(text)[:MAX_BODY_CHARS], "preview_url": False},
        }
        if idempotency_key:
            # Meta tidak punya idempotency key untuk pesan; callback opaque 64 hex
            # dipakai untuk mengikat receipt ke intent lokal (sama seperti meta_actions).
            payload["biz_opaque_callback_data"] = _callback_of(idempotency_key)
        url = f"{GRAPH_BASE}/{graph_version()}/{phone_id}/messages"
        return self._send(url, token, payload, action="messages")

    async def send_audio(
        self,
        binding: Mapping[str, Any],
        to: str,
        audio: bytes,
        *,
        mime_type: str = "audio/ogg",
        voice_note: bool = True,
        last_inbound_at: datetime | None = None,
        idempotency_key: str | None = None,
    ) -> ChannelSendResult:
        """Kirim voice note: unggah media ke Graph lalu kirim ``type=audio``.

        Dua langkah sesuai Cloud API: ``POST /{phone_id}/media`` (multipart)
        menghasilkan ``media_id``, lalu ``POST /{phone_id}/messages`` dengan
        ``audio={"id": media_id, "voice": voice_note}``. Jendela 24 jam dan
        kredensial ditegakkan sama dengan :meth:`send_text`; token tidak masuk log.
        """
        if not isinstance(audio, (bytes, bytearray)) or not audio:
            return ChannelSendResult.failed("empty audio", error_code="empty_audio")
        if len(audio) > MAX_AUDIO_BYTES:
            return ChannelSendResult.failed("audio exceeds 16 MB", error_code="audio_too_large")
        if str(mime_type or "").split(";", 1)[0].strip().lower() not in AUDIO_MIME_TYPES:
            return ChannelSendResult.failed(
                "unsupported audio format for WhatsApp", error_code="unsupported_audio_mime"
            )
        media_type = _audio_mime(mime_type)
        recipient = normalize_recipient(to)
        if not recipient:
            return ChannelSendResult.failed(
                "nomor tujuan tidak valid", error_code="invalid_recipient"
            )
        if not service_window_open(last_inbound_at):
            return ChannelSendResult.template_required(
                "jendela layanan 24 jam tertutup: kirim template yang disetujui Meta"
            )
        phone_id = self._phone_number_id(binding)
        if not phone_id:
            return ChannelSendResult.not_enabled(
                "binding WhatsApp belum siap (phone_number_id/kredensial tidak ditemukan)"
            )
        try:
            token = self._resolve_token(binding, phone_id)
        except ChannelSendError as exc:
            return ChannelSendResult.not_enabled(str(exc))
        base = f"{GRAPH_BASE}/{graph_version()}/{phone_id}"
        filename = f"voice.{_AUDIO_EXTENSIONS.get(media_type, 'ogg')}"
        try:
            status, body = _post_multipart(
                f"{base}/media",
                token,
                files={"file": (filename, bytes(audio), media_type)},
                data={"messaging_product": "whatsapp", "type": media_type},
            )
        except Exception as exc:  # noqa: BLE001 — jaringan tidak boleh melempar ke webhook
            return ChannelSendResult.failed(
                f"unggah media Graph gagal: {type(exc).__name__}",
                error_code="network",
                retryable=True,
            )
        if not 200 <= status < 300:
            code, detail = _error_of(body)
            retryable = status >= 500 or status == 429 or (code in RETRYABLE_CODES)
            return ChannelSendResult.failed(
                detail or f"Graph menolak unggahan media (HTTP {status})",
                error_code=code or f"http_{status}",
                retryable=retryable,
            )
        media_id = _text(body.get("id"), 256)
        if not media_id:
            return ChannelSendResult.failed(
                "Graph menerima unggahan tanpa media id", error_code="no_media_id"
            )
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient,
            "type": "audio",
            "audio": {"id": media_id, "voice": bool(voice_note)},
        }
        if idempotency_key:
            payload["biz_opaque_callback_data"] = _callback_of(idempotency_key)
        return self._send(f"{base}/messages", token, payload, action="messages")

    async def download_media(
        self,
        binding: Mapping[str, Any],
        media_id: str,
        *,
        max_bytes: int = MAX_AUDIO_BYTES,
    ) -> tuple[bytes, str]:
        """Download inbound media (e.g. a voice note) → ``(bytes, mime)``.

        ``GET /{media_id}`` returns a temporary URL; that URL is fetched with the
        same token. Failures raise a typed :class:`ChannelSendError` without the
        URL or token in the message. TODO(verify): the response shape has not
        been probed on the staging number.
        """
        media = _text(media_id, 128)
        if not media or not re.fullmatch(r"[0-9A-Za-z_-]{1,128}", media):
            raise ChannelSendError("invalid media id", code="invalid_media")
        phone_id = self._phone_number_id(binding)
        if not phone_id:
            raise ChannelSendError("WhatsApp binding is not ready", code="not_enabled")
        token = self._resolve_token(binding, phone_id)
        try:
            status, _ctype, raw = await asyncio.to_thread(
                _get_bytes, f"{GRAPH_BASE}/{graph_version()}/{media}", token, max_bytes=64_000
            )
        except Exception as exc:
            raise ChannelSendError("media info could not be read", code="media_lookup_failed") from exc
        if not (200 <= status < 300):
            raise ChannelSendError("media info could not be read", code="media_lookup_failed")
        try:
            info = json.loads(raw or b"{}")
        except ValueError:
            info = {}
        url = info.get("url") if isinstance(info, dict) else None
        if not _media_url_allowed(url):
            raise ChannelSendError("media URL is not allowed", code="media_url_invalid")
        try:
            status, ctype, data = await asyncio.to_thread(
                _get_bytes, url, token, max_bytes=max_bytes
            )
        except ValueError as exc:
            raise ChannelSendError("media too large", code="media_too_large") from exc
        except Exception as exc:
            raise ChannelSendError("media download failed", code="media_download_failed") from exc
        if not (200 <= status < 300) or not data:
            raise ChannelSendError("media download failed", code="media_download_failed")
        mime = _text(info.get("mime_type"), 120) or ctype.split(";", 1)[0].strip()
        return data, mime or "application/octet-stream"

    async def answer_call(
        self,
        binding: Mapping[str, Any],
        call_id: str,
        *,
        sdp_answer: str | None = None,
        action: str = "accept",
    ) -> ChannelSendResult:
        """Kendali panggilan Meta (accept/pre_accept/reject/terminate).

        TODO(verify) 28 Nov 2026: **belum terbukti**. Nomor staging masih
        ``TIER_250``; Meta menolak pembuatan panggilan Cloud API dengan
        ``code=138015 / subcode=2593145`` dan mensyaratkan messaging limit
        ``>= 2.000``. Karena itu jalur ini fail-closed di balik
        ``META_CALLING_ENABLED=1`` dan tidak boleh diklaim berfungsi.
        """
        if binding.get("mode") == "coexistence":
            return ChannelSendResult.failed("Coexistence hanya untuk pesan", error_code="calling_requires_standard")
        if not calls_enabled():
            return ChannelSendResult.failed(
                "Meta Calling API belum diaktifkan (butuh messaging limit >= TIER_2000)",
                error_code="calling_not_enabled",
            )
        if action not in ("accept", "pre_accept", "reject", "terminate"):
            return ChannelSendResult.failed("aksi panggilan tidak dikenal", error_code="invalid_action")
        call = _text(call_id, 256)
        if not call:
            return ChannelSendResult.failed("call_id tidak valid", error_code="invalid_call")
        if action in ("accept", "pre_accept") and not _text(sdp_answer, 100_000):
            return ChannelSendResult.failed("SDP answer wajib untuk accept", error_code="invalid_sdp")
        phone_id = self._phone_number_id(binding)
        if not phone_id:
            return ChannelSendResult.not_enabled("binding WhatsApp belum siap")
        try:
            token = self._resolve_token(binding, phone_id)
        except ChannelSendError as exc:
            return ChannelSendResult.not_enabled(str(exc))
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "call_id": call,
            "action": action,
        }
        if action in ("accept", "pre_accept"):
            payload["session"] = {"sdp_type": "answer", "sdp": sdp_answer}
        url = f"{GRAPH_BASE}/{graph_version()}/{phone_id}/calls"
        return self._send(url, token, payload, action="calls")

    # -- transport --------------------------------------------------------
    def _send(
        self, url: str, token: str, payload: Mapping[str, Any], *, action: str
    ) -> ChannelSendResult:
        """Eksekusi POST Graph dan petakan hasil ke :class:`ChannelSendResult`.

        Log hanya kode error — body/token tidak pernah ditulis ke log/exception.
        """
        try:
            status, body = _post_json(url, token, payload)
        except Exception as exc:  # noqa: BLE001 — jaringan tidak boleh melempar ke webhook
            return ChannelSendResult.failed(
                f"permintaan Graph gagal: {type(exc).__name__}", error_code="network", retryable=True
            )
        if 200 <= status < 300:
            if action == "messages":
                messages = body.get("messages")
                provider_id = None
                if isinstance(messages, list) and messages and isinstance(messages[0], Mapping):
                    provider_id = _text(messages[0].get("id"), 256)
                if not provider_id:
                    return ChannelSendResult.failed(
                        "Graph menerima permintaan tanpa message id", error_code="no_message_id"
                    )
                return ChannelSendResult.sent(provider_id)
            if body.get("success") is True:
                return ChannelSendResult.sent(_text(payload.get("call_id"), 256))
            return ChannelSendResult.failed(
                "Graph tidak mengonfirmasi aksi panggilan", error_code="call_unconfirmed"
            )
        code, detail = _error_of(body)
        if code in TEMPLATE_REQUIRED_CODES:
            return ChannelSendResult.template_required(
                detail or "di luar jendela 24 jam: kirim template yang disetujui",
                error_code=code,
            )
        retryable = status >= 500 or status == 429 or (code in RETRYABLE_CODES)
        return ChannelSendResult.failed(
            detail or f"Graph menolak permintaan (HTTP {status})",
            error_code=code or f"http_{status}",
            retryable=retryable,
        )


ADAPTER = WhatsAppMetaAdapter()
"""Instance adapter proses-tunggal (stateless; aman dipakai bersama antar request)."""


def adapter() -> WhatsAppMetaAdapter:
    """Adapter WhatsApp untuk proses ini (alias :data:`ADAPTER`)."""
    return ADAPTER


def verify_webhook(headers: Mapping[str, str], raw_body: bytes) -> bool:
    """Helper router: verifikasi tanda tangan webhook WhatsApp."""
    return ADAPTER.verify_signature(headers, raw_body)


def parse_webhook(payload: Mapping[str, Any], *, tenant_id: str) -> InboundParse:
    """Helper router: normalisasi webhook WhatsApp untuk satu tenant."""
    return ADAPTER.parse(payload, tenant_id=tenant_id)


async def send_text(
    binding: Mapping[str, Any],
    to: str,
    text: str,
    *,
    last_inbound_at: datetime | None = None,
    idempotency_key: str | None = None,
) -> ChannelSendResult:
    """Kirim teks lewat adapter aktif (dipakai Human Inbox dan notifikasi staff)."""
    return await ADAPTER.send_text(
        binding, to, text, last_inbound_at=last_inbound_at, idempotency_key=idempotency_key
    )


async def send_audio(
    binding: Mapping[str, Any],
    to: str,
    audio: bytes,
    *,
    mime_type: str = "audio/ogg",
    voice_note: bool = True,
    last_inbound_at: datetime | None = None,
    idempotency_key: str | None = None,
) -> ChannelSendResult:
    """Kirim voice note lewat adapter aktif (dipakai pipeline giliran)."""
    return await ADAPTER.send_audio(
        binding,
        to,
        audio,
        mime_type=mime_type,
        voice_note=voice_note,
        last_inbound_at=last_inbound_at,
        idempotency_key=idempotency_key,
    )


def sort_key(event: ChannelInboundEvent) -> tuple[int, datetime]:
    """Urutan proses: panggilan (dering) dulu, lalu pesan; waktu sebagai tie-break."""
    return (0 if event.kind in ("call_started", "call_ended") else 1, event.occurred_at)


__all__ = [
    "ADAPTER",
    "AUDIO_MIME_TYPES",
    "DEFAULT_GRAPH_VERSION",
    "GRAPH_BASE",
    "MAX_AUDIO_BYTES",
    "PENDING_COEXISTENCE_FIELDS",
    "SERVICE_WINDOW",
    "WhatsAppMetaAdapter",
    "adapter",
    "calls_enabled",
    "graph_version",
    "normalize_recipient",
    "parse_webhook",
    "send_audio",
    "send_text",
    "service_window_open",
    "sort_key",
    "verify_webhook",
    "window_expires_at",
]

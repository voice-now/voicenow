"""WhatsApp Cloud API — tenant/credential resolution, sending and Graph transport.

Imported by ``src.channels.whatsapp_meta``; see the package docstring of
``src.channels.parts.whatsapp_meta``.
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from typing import Any, Mapping

import src.channels.whatsapp_meta as _facade  # late-bound patch seam
from src.channels.base import ChannelSendError, ChannelSendResult
from src.channels.parts.whatsapp_meta.helpers import (
    _audio_mime,
    _callback_of,
    _error_of,
    _media_url_allowed,
    _text,
    calls_enabled,
    graph_version,
    normalize_recipient,
    service_window_open,
)
from src.channels.whatsapp_meta import (
    AUDIO_MIME_TYPES,
    GRAPH_BASE,
    MAX_AUDIO_BYTES,
    MAX_BODY_CHARS,
    RETRYABLE_CODES,
    TEMPLATE_REQUIRED_CODES,
    _AUDIO_EXTENSIONS,
)


class _EgressMixin:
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
            status, body = _facade._post_multipart(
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
                _facade._get_bytes, f"{GRAPH_BASE}/{graph_version()}/{media}", token, max_bytes=64_000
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
                _facade._get_bytes, url, token, max_bytes=max_bytes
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
            status, body = _facade._post_json(url, token, payload)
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

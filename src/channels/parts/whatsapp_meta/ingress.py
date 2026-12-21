"""WhatsApp Cloud API — webhook verification and ingress parsing.

Imported by ``src.channels.whatsapp_meta``; see the package docstring of
``src.channels.parts.whatsapp_meta``.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timezone
from typing import Any, Mapping

from src.channels.base import (
    ContactRef,
    InboundParse,
    PendingField,
    header_value,
)
from src.contracts.d24 import (
    CHANNEL_CAPABILITIES,
    ChannelCapability,
    ChannelInboundEvent,
    MediaRef,
)

from src.channels.whatsapp_meta import (
    CALL_EVENTS,
    HISTORY_DECLINED_CODE,
    MAX_BODY_CHARS,
    PENDING_COEXISTENCE_FIELDS,
)
from src.channels.parts.whatsapp_meta.helpers import _epoch, _media_of, _rows, _text
from src.provider_errors import provider_error_summary


class _IngressMixin:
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
            raw: dict[str, Any] = {
                "provider_id": provider_id,
                "status": state,
                "callback": callback,
            }
            if state == "failed":
                error = provider_error_summary(status.get("errors"))
                if error:
                    raw["provider_error"] = error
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
                    raw=raw,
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

"""Kontrak `ChannelAdapter` — seam omnichannel D-24 (WhatsApp aktif, kanal lain menyusul).

Lapisan ini **tidak boleh** mengimpor vendor apa pun (Meta/Graph, TikTok, ...).
Adapter konkret yang memegang detail protokol; sisa control plane hanya melihat
tipe di bawah ini. Semua fungsi murni kecuali `send_*`/`*_call` yang boleh I/O
lewat implementasi adapter.

Alur baku satu event masuk::

    adapter.parse(...)  ->  gate.preflight(...)  ->  meta_voice / inbox

`ChannelInboundEvent`, `ChannelCapability`, dan `ChannelKind` adalah kontrak beku
Wave 0 (`src/contracts/d24.py`); modul ini hanya membungkusnya dengan hasil
pengiriman/parse yang bertipe supaya pemanggil tidak menebak isi dict.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Any, Iterable, Literal, Mapping

from src.contracts.d24 import (
    CHANNEL_CAPABILITIES,
    ChannelCapability,
    ChannelInboundEvent,
    ChannelKind,
)

# ---------------------------------------------------------------------------
# Status hasil kirim (bukan exception untuk kasus yang wajar terjadi)
# ---------------------------------------------------------------------------

SendStatus = Literal[
    "sent",  # diterima provider, ada provider_message_id
    "template_required",  # di luar jendela 24 jam → butuh template yang disetujui
    "not_enabled",  # kanal belum aktif (Segera Hadir) atau kredensial belum siap
    "failed",  # provider menolak / jaringan gagal
]

CallAction = Literal["accept", "pre_accept", "reject", "terminate"]


class ChannelError(RuntimeError):
    """Kesalahan kanal yang bisa dipetakan ke HTTP 4xx/5xx oleh router."""


class ChannelNotEnabled(ChannelError):
    """Kanal dikenal tetapi belum diintegrasikan (Messenger/Instagram/TikTok)."""

    def __init__(self, kind: str, *, detail: str = "") -> None:
        self.kind = kind
        self.detail = detail or "kanal belum aktif (Segera Hadir)"
        super().__init__(f"{kind}: {self.detail}")


class SignatureVerificationFailed(ChannelError):
    """Tanda tangan webhook tidak valid — pemanggil WAJIB membalas 403."""


class ChannelSendError(ChannelError):
    """Provider menolak permintaan dengan kode yang bisa ditindaklanjuti."""

    def __init__(self, detail: str, *, code: str | None = None, retryable: bool = False) -> None:
        self.code = code
        self.retryable = retryable
        super().__init__(detail or "channel send failed")


# ---------------------------------------------------------------------------
# Hasil kirim
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ChannelSendResult:
    """Hasil satu operasi kirim/kendali panggilan.

    ``ok`` hanya True untuk ``status == "sent"`` (atau aksi panggilan diterima).
    ``template_required`` bukan kegagalan: pemanggil harus mengirim template yang
    sudah disetujui Meta, bukan mengulang pesan teks biasa.
    """

    ok: bool
    status: SendStatus
    provider_message_id: str | None = None
    error_code: str | None = None
    detail: str = ""
    retryable: bool = False

    @classmethod
    def sent(cls, provider_message_id: str | None = None, *, detail: str = "") -> "ChannelSendResult":
        return cls(True, "sent", provider_message_id=provider_message_id, detail=detail)

    @classmethod
    def template_required(
        cls, detail: str = "", *, error_code: str = "template_required"
    ) -> "ChannelSendResult":
        return cls(
            False,
            "template_required",
            error_code=error_code,
            detail=detail or "di luar jendela layanan 24 jam: kirim template yang disetujui",
        )

    @classmethod
    def not_enabled(cls, detail: str = "") -> "ChannelSendResult":
        return cls(False, "not_enabled", error_code="not_enabled", detail=detail)

    @classmethod
    def failed(
        cls, detail: str, *, error_code: str | None = None, retryable: bool = False
    ) -> "ChannelSendResult":
        return cls(False, "failed", error_code=error_code, detail=detail, retryable=retryable)

    def to_payload(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "status": self.status,
            "provider_message_id": self.provider_message_id,
            "error_code": self.error_code,
            "detail": self.detail,
            "retryable": self.retryable,
        }


# ---------------------------------------------------------------------------
# Hasil parse (event + field yang masih menunggu izin Meta)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PendingField:
    """Field webhook yang dikenali tetapi belum boleh diproses.

    Tiga field Coexistence (``history``, ``smb_app_state_sync``,
    ``smb_message_echoes``) masih menunggu Tech Provider/App Review Meta
    (subcode 1929002). Adapter mengembalikannya di sini supaya pemanggil bisa
    mencatat status "menunggu izin" tanpa crash dan tanpa mengklaim berhasil.
    """

    field: str
    reason: str
    detail: str = ""


@dataclass(frozen=True, slots=True)
class ContactRef:
    """Profil kontak dari `value.contacts[]` (hanya nama tampilan, bukan identitas)."""

    wa_id: str
    name: str | None = None


@dataclass(frozen=True, slots=True)
class InboundParse:
    """Hasil normalisasi satu batch webhook provider."""

    events: tuple[ChannelInboundEvent, ...] = ()
    pending: tuple[PendingField, ...] = ()
    unsupported: tuple[str, ...] = ()
    contacts: tuple[ContactRef, ...] = ()
    provider: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    def __bool__(self) -> bool:
        return bool(self.events)

    def event_list(self) -> list[ChannelInboundEvent]:
        return list(self.events)

    def pending_payload(self) -> list[dict[str, str]]:
        return [{"field": p.field, "reason": p.reason, "detail": p.detail} for p in self.pending]


# ---------------------------------------------------------------------------
# Binding hint & adapter
# ---------------------------------------------------------------------------

BindingHint = Mapping[str, Any] | str | None
"""Petunjuk binding: dict baris `channel_bindings`, atau `external_id` mentah."""


class ChannelAdapter(ABC):
    """Antarmuka minimal satu kanal omnichannel.

    Implementasi konkret: :class:`src.channels.whatsapp_meta.WhatsAppMetaAdapter`
    (aktif) dan stub Messenger/Instagram/TikTok yang selalu menaikkan
    :class:`ChannelNotEnabled`.
    """

    kind: ChannelKind
    display_name: str = ""

    # -- kapabilitas ------------------------------------------------------
    def capabilities(self) -> ChannelCapability:
        """Kapabilitas kanal; default dari katalog beku Wave 0."""
        return CHANNEL_CAPABILITIES[self.kind]

    @property
    def active(self) -> bool:
        return bool(self.capabilities().active)

    # -- tanda tangan webhook --------------------------------------------
    @abstractmethod
    def verify_signature(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        """True hanya bila HMAC/verifikasi provider cocok dengan **raw body**.

        Implementasi wajib *fail closed*: secret kosong, header hilang, atau body
        bukan bytes → False (bukan exception) agar router bisa membalas 403.
        """

    # -- ingress ----------------------------------------------------------
    @abstractmethod
    def parse(self, payload: Mapping[str, Any], *, tenant_id: str) -> InboundParse:
        """Normalisasi payload webhook menjadi event bertipe (tanpa I/O jaringan)."""

    def parse_inbound(
        self, payload: Mapping[str, Any], *, tenant_id: str
    ) -> list[ChannelInboundEvent]:
        """Kontrak ringkas: hanya daftar event (field pending diabaikan)."""
        return self.parse(payload, tenant_id=tenant_id).event_list()

    # -- egress -----------------------------------------------------------
    @abstractmethod
    async def send_text(
        self,
        binding: Mapping[str, Any],
        to: str,
        text: str,
        *,
        last_inbound_at: datetime | None = None,
        idempotency_key: str | None = None,
    ) -> ChannelSendResult:
        """Kirim satu pesan teks. ``last_inbound_at`` menentukan jendela 24 jam."""

    # -- kendali panggilan (default: tidak didukung kanal ini) ------------
    async def answer_call(
        self,
        binding: Mapping[str, Any],
        call_id: str,
        *,
        sdp_answer: str | None = None,
        action: CallAction = "accept",
    ) -> ChannelSendResult:
        """Jawab/tolak panggilan masuk. Default: kanal tanpa panggilan."""
        return ChannelSendResult.failed(
            f"{self.kind}: kendali panggilan tidak didukung", error_code="call_unsupported"
        )

    async def end_call(
        self, binding: Mapping[str, Any], call_id: str, *, duration_seconds: int | None = None
    ) -> ChannelSendResult:
        return await self.answer_call(binding, call_id, action="terminate")

    # -- resolusi tenant --------------------------------------------------
    def resolve_tenant(self, binding_hint: BindingHint) -> str | None:
        """Petakan binding/identitas eksternal ke tenant. Default: tidak tahu."""
        if isinstance(binding_hint, Mapping):
            tenant = binding_hint.get("tenant_id")
            return str(tenant) if tenant else None
        return None


def header_value(headers: Mapping[str, str], name: str) -> str:
    """Ambil header secara case-insensitive (Starlette `Headers` maupun dict)."""
    if not headers:
        return ""
    direct = headers.get(name)
    if isinstance(direct, str):
        return direct
    lowered = name.lower()
    for key, value in headers.items():
        if isinstance(key, str) and key.lower() == lowered:
            return value if isinstance(value, str) else ""
    return ""


def media_kind_of(message_type: str | None) -> str:
    """Map tipe pesan provider ke `MediaRef.kind` yang dikenal kontrak."""
    value = str(message_type or "").strip().lower()
    return value if value in ("image", "audio", "video", "document", "sticker") else "unknown"


def dedupe_events(events: Iterable[ChannelInboundEvent]) -> list[ChannelInboundEvent]:
    """Buang event dengan `event_id` ganda dalam satu batch (retry provider)."""
    seen: set[tuple[str, str]] = set()
    out: list[ChannelInboundEvent] = []
    for event in events:
        key = (event.channel, event.event_id)
        if key in seen:
            continue
        seen.add(key)
        out.append(event)
    return out


__all__ = [
    "BindingHint",
    "CallAction",
    "ChannelAdapter",
    "ChannelError",
    "ChannelNotEnabled",
    "ChannelSendError",
    "ChannelSendResult",
    "ContactRef",
    "InboundParse",
    "PendingField",
    "SendStatus",
    "SignatureVerificationFailed",
    "dedupe_events",
    "header_value",
    "media_kind_of",
]

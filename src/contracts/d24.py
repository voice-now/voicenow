"""Kontrak data D-24: agent ElevenLabs, event kanal, dan delta kredit.

Kontrak ini adalah *bahasa bersama* antara tiga lapisan yang didekomposisi pada
sprint `feat/elevenlabs-pivot`:

* ``src/elevenlabs/`` — provisioning & webhook ElevenLabs ElevenAgents.
* ``src/channels/`` — ingress/egress omnichannel (Meta WhatsApp aktif, kanal lain
  sebagai *seam*).
* ``src/billing/`` + ``src/control_plane/`` — pooled credit ledger & quota.

Semuanya murni (tanpa I/O) kecuali dinyatakan lain, supaya mudah diuji dan tidak
menarik dependensi jaringan ke unit test.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any, Final, Literal, Mapping, Sequence

# Neutral agent defaults live here so the shared contract has no vendor import.
# Concrete adapters (providers/*) may override them per deployment; the values
# below are opaque placeholders, not credentials or account identifiers.
DEFAULT_REALTIME_MODEL: Final = "realtime-v1"
DEFAULT_TTS_MODEL: Final = "tts-v1"
DEFAULT_DEMO_VOICE_ID: Final = "demo-voice"
LLM_MODEL_FAST: Final = "qwen36-35b-a3b"
LLM_MODEL_DEEP_DEFAULT: Final = "gemini-3-flash-preview"
LLM_DEEP_CANDIDATES: Final = (
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gpt-5.1",
    "gemini-3-pro-preview",
)

ChannelKind = Literal["whatsapp", "messenger", "instagram", "tiktok"]
"""Kanal yang dikenal. Hanya ``whatsapp`` yang aktif pada D-24 v1."""

InboundKind = Literal["message", "call_started", "call_ended", "status", "unknown"]

CreditKind = Literal[
    "plan_cycle",  # grant kredit paket per siklus 30 hari
    "trial",  # grant trial one-time 300 kredit
    "topup",  # grant top-up 800/3.000/6.500 kredit
    "voice_call",  # konsumsi panggilan voice (ceil(detik/3))
    "chat_reply",  # konsumsi 1 balasan chat AI
    "adjustment",  # koreksi manual/admin (+/-)
    "expiry",  # kredit hangus
]

# ---------------------------------------------------------------------------
# Privasi v1.7 — WAJIB pada setiap agent tenant (D-24)
# ---------------------------------------------------------------------------

PRIVACY_V17: Final = MappingProxyType(
    {
        "record_voice": False,
        # Probe 29 Nov 2026: API MENGABAIKAN delete_audio/delete_transcript_and_pii
        # selama retention_days masih -1 (retensi tak terbatas). retention_days=0
        # membuat kedua flag itu benar-benar berlaku (diverifikasi via GET agent).
        "retention_days": 0,
        "delete_audio": True,
        "delete_transcript_and_pii": True,
    }
)
"""Setelan privasi yang wajib dikirim pada setiap create/update agent tenant.

Voice Now tidak menyimpan audio atau transkrip percakapan; hanya metadata,
metering kredit, tiket/booking, dan ``data_collection`` terstruktur.
"""


def privacy_v17() -> dict[str, Any]:
    """Salinan mutable setelan privasi v1.7 (payload HTTP ElevenLabs)."""
    return dict(PRIVACY_V17)


@dataclass(frozen=True, slots=True)
class AgentPrivacy:
    """Objek privasi agent; default aman dan tidak bisa diubah ke longgar."""

    record_voice: bool = False
    retention_days: int = 0
    delete_audio: bool = True
    delete_transcript_and_pii: bool = True

    def __post_init__(self) -> None:
        if self.record_voice or not self.delete_audio or not self.delete_transcript_and_pii:
            raise ValueError("privasi v1.7 D-24: record_voice=false & delete_*=true wajib")
        if self.retention_days != 0:
            raise ValueError("privasi v1.7 D-24: retention_days wajib 0")

    def to_payload(self) -> dict[str, Any]:
        return {
            "record_voice": self.record_voice,
            "retention_days": self.retention_days,
            "delete_audio": self.delete_audio,
            "delete_transcript_and_pii": self.delete_transcript_and_pii,
        }


# ---------------------------------------------------------------------------
# Data collection (Pro+ · Bisnis) — hasil terstruktur post-call
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DataCollectionField:
    """Satu field ``data_collection`` yang diekstrak ElevenLabs pasca-panggilan."""

    key: str
    type: Literal["string", "number", "boolean", "enum"] = "string"
    description: str = ""
    required: bool = False
    values: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_text(self.key, "Nama field data", max_len=60)
        if self.type not in ("string", "number", "boolean", "enum"):
            raise ValueError("Jenis field data tidak dikenal")
        if len(self.description or "") > 200:
            raise ValueError("Penjelasan field data maksimal 200 karakter")
        if len(self.values) > 20:
            raise ValueError("Pilihan field data maksimal 20")
        for item in self.values:
            _require_text(item, "Pilihan field data", max_len=80)

    def to_payload(self) -> dict[str, Any]:
        """Nilai ``platform_settings.data_collection[<key>]`` (``AnalysisProperty``).

        OpenAPI 29 Nov 2026: ``data_collection`` adalah objek berkunci ID field
        (bukan ``{"fields": [...]}``), dan tiap nilai hanya menerima
        ``type`` ∈ boolean/string/integer/number, ``description``, ``enum``.
        Tipe blueprint ``enum`` dikirim sebagai ``string`` + daftar ``enum``;
        ``key`` menjadi kunci objek sehingga tidak diulang di nilai, dan
        ``required`` tidak punya padanan di ``AnalysisProperty``.
        """
        field_type = "string" if self.type == "enum" else self.type
        row: dict[str, Any] = {
            "type": field_type,
            "description": self.description,
        }
        if self.values and field_type == "string":
            row["enum"] = list(self.values)
        return row

    def to_dict(self) -> dict[str, Any]:
        """Bentuk blueprint UI (``values`` + ``required`` selalu ada, §4.8)."""
        return {
            "key": self.key,
            "type": self.type,
            "description": self.description,
            "required": bool(self.required),
            "values": list(self.values),
        }


# ---------------------------------------------------------------------------
# Konfigurasi agent ElevenLabs per tenant
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ElevenLabsAgentConfig:
    """Kontrak 1 Tenant = 1 ElevenLabs Agent (``eleven_realtime_v1_mini``).

    ``privacy`` selalu :class:`AgentPrivacy` default sehingga pemanggil tidak bisa
    membuat agent tanpa privasi v1.7. Voice cloning hanya untuk paket ``business``
    dan harus digerbangi pemanggil lewat :meth:`voice_cloning_allowed`.
    """

    tenant_id: str
    agent_name: str
    voice_id: str
    plan_code: str = "trial"
    language: str = "id"  # id | en | multi
    first_message: str | None = None
    system_prompt: str | None = None
    kb_limit: int | None = None
    concurrency_cap: int = 2
    data_collection: tuple[DataCollectionField, ...] = ()
    privacy: AgentPrivacy = field(default_factory=AgentPrivacy)
    realtime_model: str = DEFAULT_REALTIME_MODEL
    tts_model: str = DEFAULT_TTS_MODEL
    llm: str = "qwen36-35b-a3b"
    enable_booking: bool = False
    enable_voice_cloning: bool = False
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.tenant_id.strip():
            raise ValueError("tenant_id wajib")
        if not self.agent_name.strip():
            raise ValueError("agent_name wajib")
        if not self.voice_id.strip():
            raise ValueError("voice_id wajib")
        if self.enable_voice_cloning and self.plan_code != "business":
            raise ValueError("Voice Cloning hanya untuk paket business (D-24)")

    # -- gerbang fitur ----------------------------------------------------
    def voice_cloning_allowed(self) -> bool:
        return self.plan_code == "business"

    def kb_documents_allowed(self, current: int = 0) -> int:
        """Sisa slot dokumen KB; ``None`` = tanpa cap (Bisnis "KB lanjutan")."""
        if self.kb_limit is None:
            return 2_147_483_647
        return max(0, int(self.kb_limit) - int(current))

    # -- payload API ------------------------------------------------------
    def to_agent_payload(self) -> dict[str, Any]:
        """Payload ``POST/PATCH /v1/convai/agents`` (tanpa API key, tanpa secret)."""
        payload: dict[str, Any] = {
            "name": self.agent_name,
            "conversation_config": {
                "agent": {
                    "first_message": self.first_message or "",
                    "language": self.language,
                    "prompt": {"prompt": self.system_prompt or ""},
                },
                "tts": {"voice_id": self.voice_id, "model_id": self.tts_model},
                "asr": {"user_input_audio_format": "pcm_16000"},
                "turn": {"turn_timeout": 7},
            },
            "platform_settings": {
                "privacy": self.privacy.to_payload(),
                # OpenAPI 29 Nov 2026: ``overrides.conversation_config_override``
                # adalah objek (ConversationConfigClientOverrideConfig), bukan
                # boolean. Objek kosong = tidak ada override dari klien.
                # ``text_behavior_overrides`` bukan milik platform_settings
                # (letaknya di conversation_config.agent), jadi tidak dikirim.
                "overrides": {"conversation_config_override": {}},
            },
            "tags": list(self.tags) or [f"tenant:{self.tenant_id}"],
        }
        if self.data_collection:
            payload["platform_settings"]["data_collection"] = {
                field.key: field.to_payload() for field in self.data_collection
            }
        return payload


# ---------------------------------------------------------------------------
# Event kanal masuk (normalisasi lintas kanal)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MediaRef:
    """Referensi media tanpa mengunduh isinya (privacy-first)."""

    kind: Literal["image", "audio", "video", "document", "sticker", "unknown"] = "unknown"
    mime_type: str | None = None
    provider_id: str | None = None
    caption: str | None = None


@dataclass(frozen=True, slots=True)
class ChannelInboundEvent:
    """Event masuk yang sudah dinormalisasi dari webhook provider mana pun.

    ``event_id`` adalah kunci idempotensi provider (mis. ``messages[].id`` WhatsApp)
    sehingga retry webhook tidak menggandakan balasan atau kredit.
    """

    channel: ChannelKind
    tenant_id: str
    event_id: str
    kind: InboundKind
    sender: str
    recipient: str
    occurred_at: datetime
    text: str | None = None
    media: tuple[MediaRef, ...] = ()
    provider_thread_id: str | None = None
    raw: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        if not self.tenant_id.strip():
            raise ValueError("tenant_id wajib")
        if not self.event_id.strip():
            raise ValueError("event_id wajib (idempotensi)")

    @property
    def is_message(self) -> bool:
        return self.kind == "message"

    @property
    def has_text(self) -> bool:
        return bool(self.text and self.text.strip())


# ---------------------------------------------------------------------------
# Delta credit ledger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CreditLedgerDelta:
    """Satu baris ledger kredit terpadu.

    ``credits`` positif = grant, negatif = konsumsi. ``source_ref`` adalah kunci
    idempotensi (conversation id ElevenLabs, invoice id, atau ``cycle:<n>``) —
    konsumsi dengan ``source_ref`` yang sama tidak boleh dicatat dua kali.
    """

    tenant_id: str
    credits: int
    kind: CreditKind
    source_ref: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    lot_expires_at: datetime | None = None
    metadata: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        if not self.tenant_id.strip():
            raise ValueError("tenant_id wajib")
        if not self.source_ref.strip():
            raise ValueError("source_ref wajib (idempotensi)")
        if self.credits == 0:
            raise ValueError("credits tidak boleh 0")
        if self.kind in ("voice_call", "chat_reply") and self.credits > 0:
            raise ValueError("kind konsumsi harus bernilai negatif")
        if self.kind in ("plan_cycle", "trial", "topup") and self.credits < 0:
            raise ValueError("kind grant harus bernilai positif")

    @property
    def is_grant(self) -> bool:
        return self.credits > 0


# ---------------------------------------------------------------------------
# Status kuota (dipakai Credit Gate & UI)
# ---------------------------------------------------------------------------

_QUOTA_PAUSED: Final = "ai_paused_quota"


@dataclass(frozen=True, slots=True)
class QuotaState:
    """Snapshot kuota tenant untuk pre-flight gate dan meter UI.

    ``ai_paused`` True ketika kredit ``<= 0``: AI berhenti, pesan masuk tetap
    disimpan ke Human Inbox (``human_inbox_fallback``).
    """

    tenant_id: str
    balance: int
    plan_credits: int
    used_credits: int
    concurrency_active: int = 0
    concurrency_cap: int = 2

    @property
    def ai_paused(self) -> bool:
        return self.balance <= 0

    @property
    def pause_reason(self) -> str | None:
        return _QUOTA_PAUSED if self.ai_paused else None

    @property
    def used_percent(self) -> int:
        if self.plan_credits <= 0:
            return 100 if self.balance <= 0 else 0
        pct = round(self.used_credits * 100 / self.plan_credits)
        return max(0, min(100, int(pct)))

    def alerts_due(self, thresholds: tuple[int, ...] = (80, 100)) -> tuple[int, ...]:
        """Ambang yang sudah terlampaui (dipakai untuk dedup notifikasi owner)."""
        pct = self.used_percent
        return tuple(t for t in thresholds if pct >= t)

    @property
    def concurrency_available(self) -> bool:
        return self.concurrency_active < self.concurrency_cap

    def to_payload(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "balance": self.balance,
            "plan_credits": self.plan_credits,
            "used_credits": self.used_credits,
            "used_percent": self.used_percent,
            "ai_paused": self.ai_paused,
            "pause_reason": self.pause_reason,
            "concurrency_active": self.concurrency_active,
            "concurrency_cap": self.concurrency_cap,
            "concurrency_available": self.concurrency_available,
        }


# ---------------------------------------------------------------------------
# Laporan pasca-panggilan (webhook ElevenLabs → ledger)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PostCallReport:
    """Ringkasan pasca-panggilan dari ElevenLabs (tanpa audio/transkrip)."""

    tenant_id: str
    conversation_id: str
    duration_seconds: int
    answered: bool = True
    channel: ChannelKind = "whatsapp"
    call_charge: int | None = None
    llm_charge: int | None = None
    dev_discount: bool | None = None
    data_collection: Mapping[str, Any] = field(
        default_factory=lambda: MappingProxyType({})
    )

    def credits(self) -> int:
        """Credits to debit: ``ceil(seconds / 3)`` with a 1-credit floor."""
        if not self.answered:
            return 0
        seconds = max(0, int(self.duration_seconds))
        return max(1, math.ceil(seconds / 3)) if seconds else 0

    def charging_metadata(self) -> dict[str, Any]:
        return {
            "call_charge": self.call_charge,
            "llm_charge": self.llm_charge,
            "dev_discount": self.dev_discount,
        }


# ---------------------------------------------------------------------------
# Kapabilitas kanal (seam omnichannel)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChannelCapability:
    """Kemampuan satu kanal. Kanal non-aktif tampil "Segera Hadir" di UI."""

    kind: ChannelKind
    label: str
    active: bool
    voice: bool = False
    messaging: bool = True
    coexistence: bool = False
    notes: str = ""


CHANNEL_CAPABILITIES: Final = MappingProxyType(
    {
        "whatsapp": ChannelCapability(
            kind="whatsapp",
            label="WhatsApp",
            active=True,
            voice=True,
            messaging=True,
            coexistence=True,
            notes="Meta Cloud API: Calling API (Standard) + Messaging/Coexistence.",
        ),
        "messenger": ChannelCapability(
            kind="messenger",
            label="Messenger",
            active=False,
            voice=False,
            messaging=True,
            notes="Segera Hadir — seam ChannelAdapter, belum diintegrasikan.",
        ),
        "instagram": ChannelCapability(
            kind="instagram",
            label="Instagram DM",
            active=False,
            voice=False,
            messaging=True,
            notes="Segera Hadir — seam ChannelAdapter, belum diintegrasikan.",
        ),
        "tiktok": ChannelCapability(
            kind="tiktok",
            label="TikTok",
            active=False,
            voice=False,
            messaging=True,
            notes="Segera Hadir — seam ChannelAdapter, belum diintegrasikan.",
        ),
    }
)


# ===========================================================================
# Adopsi 13 fitur ElevenAgents (ELEVENAGENTS-13-ADOPTION — 29 November 2026)
#
# Kontrak "Full Guided": pemilik bisnis mengisi form/kartu bahasa Indonesia,
# backend mengompilasi ke payload resmi ElevenLabs. Semua tipe di bawah murni
# (tanpa I/O) dan tidak pernah memuat nilai secret.
#
# Sumber kebenaran perilaku: runs/ELEVENAGENTS-13-ADOPTION/CONTRACTS.md.
# ===========================================================================

WORKFLOW_NODE_TYPES: Final = ("converse", "tool", "transfer", "end")
WORKFLOW_MAX_NODES: Final = 20
WORKFLOW_MAX_EDGES: Final = 30
PROCEDURE_MAX_STEPS: Final = 8
EVALUATION_MAX_CRITERIA: Final = 8
GUARDRAIL_CUSTOM_MAX: Final = 5
GUARDRAIL_CUSTOM_MAX_CHARS: Final = 200
TOOL_WEBHOOK_TIMEOUT_S: Final = 15
# LLM_MODEL_FAST / LLM_MODEL_DEEP_DEFAULT / LLM_DEEP_CANDIDATES didefinisikan
# di bagian atas modul ini (kontrak netral, tanpa impor vendor).
TESTING_QUOTA_D24: Final = MappingProxyType(
    {"starter": 5, "pro": 25, "business": 100, "trial": 5}
)
TESTING_CREDIT_FEE: Final = 5
# DEFAULT_DEMO_VOICE_ID juga didefinisikan di atas (placeholder netral).
KB_CRAWL_MAX_PAGES: Final = 10

ManagedToolKind = Literal["handoff", "note", "booking", "notify", "webhook"]
"""Aksi terkelola yang boleh dipilih pemilik bisnis (bukan tool bebas)."""

MANAGED_TOOL_KINDS: Final = ("handoff", "note", "booking", "notify", "webhook")
"""Urutan katalog aksi; dipakai validasi langkah ``type="tool"`` dan aksi tenant."""

_SLUG_RE = re.compile(r"^[a-z0-9_]{1,40}$")
"""Slug internal untuk ``node_id`` (kontrak §2.3: hanya huruf kecil/angka/_)."""

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
"""Identifier katalog (template/SOP/kriteria/skenario) — boleh bertanda hubung.

CONTRACTS §3.2/§4.1/§4.3/§4.7 memakai id seperti ``klinik-kesehatan``,
``sop-komplain``, dan ``tanya-jam``; menolak tanda hubung akan membuat katalog
beku tidak bisa dimuat.
"""


def _require_slug(value: Any, field_name: str) -> str:
    text = str(value or "").strip()
    if not _SLUG_RE.match(text):
        raise ValueError(
            f"{field_name} harus memakai huruf kecil, angka, atau garis bawah (maks 40 karakter)"
        )
    return text


def _require_identifier(value: Any, field_name: str) -> str:
    text = str(value or "").strip()
    if not _ID_RE.match(text):
        raise ValueError(
            f"{field_name} harus memakai huruf kecil, angka, garis bawah, atau "
            "tanda hubung (maks 64 karakter)"
        )
    return text


def _slugify(value: Any, *, fallback: str = "langkah") -> str:
    text = re.sub(r"[^a-z0-9]+", "_", str(value or "").lower()).strip("_")[:40]
    return text or fallback


def _normalize_identifier(value: Any, *, fallback: str) -> str:
    """Pertahankan id yang sudah valid apa adanya; selain itu slugify.

    Dipakai ``from_dict`` supaya ``sop-komplain`` tetap ``sop-komplain``
    (bukan diam-diam menjadi ``sop_komplain``).
    """
    text = str(value or "").strip()
    if _ID_RE.match(text):
        return text
    return _slugify(text, fallback=fallback)


def _require_text(value: Any, field_name: str, *, min_len: int = 1, max_len: int = 200) -> str:
    text = str(value or "").strip()
    if len(text) < min_len:
        raise ValueError(f"{field_name} wajib diisi")
    if len(text) > max_len:
        raise ValueError(f"{field_name} maksimal {max_len} karakter")
    return text


def _reject_unknown(data: Mapping[str, Any], allowed: set[str], *, prefix: str = "") -> None:
    unknown = sorted(set(data) - allowed)
    if unknown:
        label = f"{prefix}: " if prefix else ""
        raise ValueError(f"{label}pengaturan tidak dikenal: {', '.join(unknown)}")


def _optional_mapping(value: Any, label: str) -> Mapping[str, Any]:
    """Bagian opsional blueprint: absen → ``{}``, bukan objek → ValueError Indonesia."""
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} harus berupa objek")
    return value


def _mapping_row(row: Any, label: str) -> Mapping[str, Any]:
    """Satu baris daftar (langkah, SOP, aksi) wajib berupa objek."""
    if not isinstance(row, Mapping):
        raise ValueError(f"{label} harus berupa objek")
    return row


def _rows(value: Any, label: str) -> tuple[Any, ...]:
    """Daftar baris dari JSON; string bukan daftar (jangan dipecah per karakter)."""
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ValueError(f"{label} harus berupa daftar")
    return tuple(value)


def _id_number(value: float) -> str:
    """Format angka gaya Indonesia untuk pesan validasi (0,7 bukan 0.7)."""
    return f"{value:g}".replace(".", ",")


def _number(
    value: Any,
    field_name: str,
    *,
    low: float,
    high: float,
    unit: str = "",
) -> float:
    """Konversi angka dari JSON/form dengan pesan ValueError bahasa Indonesia."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} harus berupa angka") from None
    if not math.isfinite(number):
        raise ValueError(f"{field_name} harus berupa angka")
    if not low <= number <= high:
        raise ValueError(
            f"{field_name} harus antara {_id_number(float(low))} dan "
            f"{_id_number(float(high))}{unit}"
        )
    return number


# ---------------------------------------------------------------------------
# Profil kecerdasan (2 preset ramah bisnis)
# ---------------------------------------------------------------------------

LLMPresetCode = Literal["hemat", "mendalam"]


@dataclass(frozen=True, slots=True)
class LLMPreset:
    code: str
    model_id: str
    label_id: str
    description_id: str
    plans: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label_id,
            "description": self.description_id,
            "model_label": (
                "Cepat & hemat" if self.code == "hemat" else "Penalaran mendalam"
            ),
        }


LLM_PRESETS: Final = MappingProxyType(
    {
        "hemat": LLMPreset(
            code="hemat",
            model_id=LLM_MODEL_FAST,
            label_id="Cepat & Hemat",
            description_id=(
                "Jawaban cepat dan biaya paling ringan. Cocok untuk sebagian besar bisnis."
            ),
            plans=("starter", "pro", "business", "trial"),
        ),
        "mendalam": LLMPreset(
            code="mendalam",
            model_id=LLM_MODEL_DEEP_DEFAULT,
            label_id="Penalaran Mendalam",
            description_id=(
                "Untuk pertanyaan berlapis dan penanganan keluhan rumit. Biaya lebih tinggi."
            ),
            plans=("pro", "business"),
        ),
    }
)


def resolve_deep_llm(available: Sequence[str] | None = None) -> str | None:
    """Model preset "mendalam" yang aman-margin.

    ``available=None`` → model default terkunci; daftar kosong/tak cocok → ``None``
    supaya pemanggil bisa menurunkan preset ke "hemat" dengan peringatan jujur.
    """
    if available is None:
        return LLM_MODEL_DEEP_DEFAULT
    items = [str(item) for item in available]
    for candidate in LLM_DEEP_CANDIDATES:
        if candidate in items:
            return candidate
    return None


# ---------------------------------------------------------------------------
# Workflow (alur bisnis → nodes/edges)
# ---------------------------------------------------------------------------

WorkflowNodeType = Literal["converse", "tool", "transfer", "end"]


@dataclass(frozen=True, slots=True)
class WorkflowNode:
    node_id: str
    type: WorkflowNodeType
    label: str
    instruction: str = ""
    tool_kind: str | None = None
    transfer_to: str | None = None

    def __post_init__(self) -> None:
        _require_slug(self.node_id, "ID langkah")
        if self.type not in WORKFLOW_NODE_TYPES:
            raise ValueError(f"Jenis langkah tidak dikenal: {self.type}")
        _require_text(self.label, "Nama langkah", max_len=80)
        if len(self.instruction or "") > 1200:
            raise ValueError("Instruksi langkah maksimal 1200 karakter")
        if self.type == "tool":
            kind = (self.tool_kind or "").strip()
            if not kind:
                raise ValueError("Langkah aksi wajib memilih aksi yang dijalankan")
            if kind not in MANAGED_TOOL_KINDS:
                raise ValueError("Aksi langkah tidak dikenal")
        if self.type == "transfer" and self.transfer_to != "staff":
            raise ValueError("Langkah alihkan hanya bisa ditujukan ke staf")

    def to_payload(self) -> dict[str, Any]:
        row: dict[str, Any] = {
            "id": self.node_id,
            "type": self.type,
            "label": self.label,
            "instruction": self.instruction,
        }
        if self.type == "tool":
            row["tool_kind"] = self.tool_kind
        if self.type == "transfer":
            row["transfer_to"] = self.transfer_to
        return row


@dataclass(frozen=True, slots=True)
class WorkflowEdge:
    source: str
    target: str
    condition: str = ""

    def __post_init__(self) -> None:
        _require_slug(self.source, "Langkah asal")
        _require_slug(self.target, "Langkah tujuan")
        if len(self.condition or "") > 200:
            raise ValueError("Syarat perpindahan maksimal 200 karakter")

    def to_payload(self) -> dict[str, Any]:
        return {"source": self.source, "target": self.target, "condition": self.condition}


@dataclass(frozen=True, slots=True)
class AgentWorkflow:
    nodes: tuple[WorkflowNode, ...]
    edges: tuple[WorkflowEdge, ...]
    prevent_subagent_loops: bool = True

    def __post_init__(self) -> None:
        nodes = tuple(self.nodes)
        edges = tuple(self.edges)
        object.__setattr__(self, "nodes", nodes)
        object.__setattr__(self, "edges", edges)
        for node in nodes:
            if not isinstance(node, WorkflowNode):
                raise ValueError("Langkah alur tidak valid")
        for edge in edges:
            if not isinstance(edge, WorkflowEdge):
                raise ValueError("Perpindahan alur tidak valid")
        if not 2 <= len(nodes) <= WORKFLOW_MAX_NODES:
            raise ValueError(f"Alur butuh 2–{WORKFLOW_MAX_NODES} langkah")
        if len(edges) > WORKFLOW_MAX_EDGES:
            raise ValueError(f"Alur maksimal {WORKFLOW_MAX_EDGES} perpindahan")
        if self.prevent_subagent_loops is not True:
            raise ValueError("Perlindungan alur berulang wajib aktif")
        ids = [node.node_id for node in nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("ID langkah alur harus unik")
        if nodes[0].type != "converse":
            raise ValueError("Langkah pertama alur harus berupa percakapan")
        if not any(node.type == "end" for node in nodes):
            raise ValueError("Alur wajib punya langkah penutup")
        known = set(ids)
        outgoing: dict[str, int] = {node_id: 0 for node_id in ids}
        for edge in edges:
            if edge.source not in known or edge.target not in known:
                raise ValueError("Perpindahan alur menunjuk langkah yang tidak ada")
            if edge.source == edge.target:
                raise ValueError("Perpindahan alur tidak boleh menunjuk dirinya sendiri")
            outgoing[edge.source] += 1
        for node in nodes:
            if node.type == "end" and outgoing[node.node_id]:
                raise ValueError("Langkah penutup tidak boleh punya perpindahan keluar")
            if node.type in ("converse", "tool") and outgoing[node.node_id] == 0:
                raise ValueError(f"Langkah '{node.label}' belum punya tujuan berikutnya")

    def start_node(self) -> WorkflowNode:
        return self.nodes[0]

    def to_payload(self) -> dict[str, Any]:
        return {
            "nodes": [node.to_payload() for node in self.nodes],
            "edges": [edge.to_payload() for edge in self.edges],
            "prevent_subagent_loops": True,
        }


# ---------------------------------------------------------------------------
# SOP / Procedures
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AgentProcedure:
    procedure_id: str
    name: str
    trigger: str = ""
    steps: tuple[str, ...] = ()
    enabled: bool = True

    def __post_init__(self) -> None:
        _require_identifier(self.procedure_id, "ID SOP")
        _require_text(self.name, "Nama SOP", max_len=80)
        if len(self.trigger or "") > 200:
            raise ValueError("Kapan SOP dipakai maksimal 200 karakter")
        if not 1 <= len(self.steps) <= PROCEDURE_MAX_STEPS:
            raise ValueError(f"SOP butuh 1–{PROCEDURE_MAX_STEPS} langkah")
        for step in self.steps:
            _require_text(step, "Langkah SOP", max_len=400)

    def to_dict(self) -> dict[str, Any]:
        return {
            "procedure_id": self.procedure_id,
            "name": self.name,
            "trigger": self.trigger,
            "steps": list(self.steps),
            "enabled": self.enabled,
        }

    def to_payload(self) -> dict[str, Any]:
        return {
            "procedure": {
                "name": self.name,
                "trigger": self.trigger,
                "enabled": self.enabled,
                "steps": [
                    {"order": index + 1, "instruction": text}
                    for index, text in enumerate(self.steps)
                ],
            }
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AgentProcedure":
        row = _mapping_row(data, "SOP")
        allowed = {"procedure_id", "name", "trigger", "steps", "enabled", "id"}
        _reject_unknown(row, allowed, prefix="SOP")
        procedure_id = row.get("procedure_id") or row.get("id")
        if not procedure_id:
            procedure_id = _slugify(row.get("name"), fallback="sop")
        return cls(
            procedure_id=_normalize_identifier(procedure_id, fallback="sop"),
            name=str(row.get("name") or ""),
            trigger=str(row.get("trigger") or ""),
            steps=tuple(str(step) for step in _rows(row.get("steps"), "Langkah SOP")),
            enabled=bool(row.get("enabled", True)),
        )


# ---------------------------------------------------------------------------
# Suara, jeda bicara, dan antrean
# ---------------------------------------------------------------------------

TtsStyleCode = Literal["ramah", "cepat", "sabar"]


@dataclass(frozen=True, slots=True)
class TtsStylePreset:
    code: str
    label_id: str
    description_id: str
    stability: float
    speed: float
    similarity_boost: float
    expressive_mode: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label_id,
            "description": self.description_id,
            "speed": self.speed,
        }


TTS_STYLE_PRESETS: Final = MappingProxyType(
    {
        "ramah": TtsStylePreset(
            code="ramah",
            label_id="Ramah & Santai",
            description_id="Nada hangat dan tidak terburu-buru.",
            stability=0.45,
            speed=0.95,
            similarity_boost=0.75,
            expressive_mode=True,
        ),
        "cepat": TtsStylePreset(
            code="cepat",
            label_id="Cepat & Profesional",
            description_id="Ringkas dan sigap untuk bisnis dengan banyak panggilan.",
            stability=0.35,
            speed=1.10,
            similarity_boost=0.70,
            expressive_mode=True,
        ),
        "sabar": TtsStylePreset(
            code="sabar",
            label_id="Sabar & Jelas",
            description_id="Artikulasi jelas untuk pelanggan yang butuh penjelasan.",
            stability=0.65,
            speed=0.90,
            similarity_boost=0.80,
            expressive_mode=False,
        ),
    }
)


@dataclass(frozen=True, slots=True)
class AudioConfig:
    voice_id: str
    voice_name: str = ""
    style: str = "ramah"
    speed: float | None = None
    stability: float | None = None

    def __post_init__(self) -> None:
        _require_text(self.voice_id, "Suara agen", max_len=120)
        if self.style not in TTS_STYLE_PRESETS:
            raise ValueError("Gaya bicara tidak dikenal")
        if self.speed is not None:
            object.__setattr__(
                self,
                "speed",
                _number(self.speed, "Kecepatan bicara", low=0.7, high=1.2),
            )
        if self.stability is not None:
            object.__setattr__(
                self,
                "stability",
                _number(self.stability, "Ketenangan suara", low=0.0, high=1.0),
            )

    @property
    def preset(self) -> TtsStylePreset:
        return TTS_STYLE_PRESETS[self.style]

    def to_tts_payload(self) -> dict[str, Any]:
        preset = self.preset
        return {
            "voice_id": self.voice_id,
            "model_id": DEFAULT_TTS_MODEL,
            "stability": float(self.stability if self.stability is not None else preset.stability),
            "similarity_boost": preset.similarity_boost,
            "speed": float(self.speed if self.speed is not None else preset.speed),
            "expressive_mode": preset.expressive_mode,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "voice_id": self.voice_id,
            "voice_name": self.voice_name,
            "style": self.style,
            "speed": self.speed,
            "stability": self.stability,
        }


_TURN_EAGERNESS: Final = MappingProxyType(
    {"santai": "patient", "normal": "normal", "sigap": "eager"}
)


@dataclass(frozen=True, slots=True)
class TurnConfig:
    style: str = "normal"
    turn_timeout_s: float = 7.0
    noisy_environment_detection: bool = False
    soft_timeout_enabled: bool = True

    def __post_init__(self) -> None:
        if self.style not in _TURN_EAGERNESS:
            raise ValueError("Gaya jeda bicara tidak dikenal")
        object.__setattr__(
            self,
            "turn_timeout_s",
            _number(
                self.turn_timeout_s,
                "Batas tunggu jawaban",
                low=3.0,
                high=15.0,
                unit=" detik",
            ),
        )

    def to_payload(self) -> dict[str, Any]:
        return {
            "turn_eagerness": _TURN_EAGERNESS[self.style],
            "turn_timeout": float(self.turn_timeout_s),
            "noisy_environment_detection": bool(self.noisy_environment_detection),
            "soft_timeout_config": {"enabled": bool(self.soft_timeout_enabled)},
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "style": self.style,
            "turn_timeout_s": float(self.turn_timeout_s),
            "noisy_environment_detection": bool(self.noisy_environment_detection),
            "soft_timeout_enabled": bool(self.soft_timeout_enabled),
        }


@dataclass(frozen=True, slots=True)
class QueueConfig:
    enabled: bool = False
    wait_timeout_seconds: int = 60
    hold_audio: str = "none"
    hold_audio_url: str = ""

    def __post_init__(self) -> None:
        if self.hold_audio not in ("none", "default", "custom"):
            raise ValueError("Jenis audio tunggu tidak dikenal")
        seconds = _number(
            self.wait_timeout_seconds,
            "Batas waktu tunggu",
            low=15,
            high=300,
            unit=" detik",
        )
        if int(seconds) != seconds:
            raise ValueError("Batas waktu tunggu harus bilangan bulat detik")
        object.__setattr__(self, "wait_timeout_seconds", int(seconds))
        if self.hold_audio == "custom":
            url = (self.hold_audio_url or "").strip()
            if not url.startswith("https://"):
                raise ValueError("Audio tunggu kustom harus memakai alamat HTTPS")
            if len(url) > 2048:
                raise ValueError("Alamat audio tunggu terlalu panjang")
            object.__setattr__(self, "hold_audio_url", url)

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "enabled": bool(self.enabled),
            "wait_timeout_seconds": int(self.wait_timeout_seconds),
        }
        if self.hold_audio == "default":
            payload["hold_audio"] = {"type": "default"}
        elif self.hold_audio == "custom":
            payload["hold_audio"] = {"type": "custom", "url": self.hold_audio_url}
        return payload

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "wait_timeout_seconds": int(self.wait_timeout_seconds),
            "hold_audio": self.hold_audio,
            "hold_audio_url": self.hold_audio_url,
        }


# ---------------------------------------------------------------------------
# Kualitas panggilan, pagar pengaman, dan aksi terkelola
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EvaluationCriterion:
    criterion_id: str
    name: str
    description: str = ""
    pass_condition: str = ""

    def __post_init__(self) -> None:
        _require_identifier(self.criterion_id, "ID kriteria")
        _require_text(self.name, "Pertanyaan kualitas", max_len=80)
        if len(self.description or "") > 200:
            raise ValueError("Penjelasan kriteria maksimal 200 karakter")
        if len(self.pass_condition or "") > 200:
            raise ValueError("Syarat lulus maksimal 200 karakter")

    def to_dict(self) -> dict[str, Any]:
        return {
            "criterion_id": self.criterion_id,
            "name": self.name,
            "description": self.description,
            "pass_condition": self.pass_condition,
        }

    def to_agent_payload(self) -> dict[str, Any]:
        """Entri ``platform_settings.evaluation.criteria[]`` (``PromptEvaluationCriteria``).

        OpenAPI 29 Nov 2026 mewajibkan ``id`` + ``name`` + ``conversation_goal_prompt``
        (maks 2000 karakter) dan tidak mengenal ``criterion_id``/``pass_condition``.
        Syarat lulus blueprint dipakai sebagai ``conversation_goal_prompt`` karena
        itu teks yang benar-benar dinilai LLM analisis; ``description`` menjadi
        cadangan bila syarat lulus kosong.
        """
        goal = self.pass_condition or self.description or self.name
        return {
            "id": self.criterion_id,
            "name": self.name,
            "type": "prompt",
            "conversation_goal_prompt": goal[:2000],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "EvaluationCriterion":
        row = _mapping_row(data, "Kriteria")
        allowed = {"criterion_id", "id", "name", "description", "pass_condition"}
        _reject_unknown(row, allowed, prefix="Kriteria")
        criterion_id = row.get("criterion_id") or row.get("id") or row.get("name")
        return cls(
            criterion_id=_normalize_identifier(criterion_id, fallback="kriteria"),
            name=str(row.get("name") or ""),
            description=str(row.get("description") or ""),
            pass_condition=str(row.get("pass_condition") or ""),
        )


@dataclass(frozen=True, slots=True)
class EvaluationConfig:
    criteria: tuple[EvaluationCriterion, ...] = ()

    def __post_init__(self) -> None:
        if len(self.criteria) > EVALUATION_MAX_CRITERIA:
            raise ValueError(f"Checklist kualitas maksimal {EVALUATION_MAX_CRITERIA} butir")
        ids = [item.criterion_id for item in self.criteria]
        if len(set(ids)) != len(ids):
            raise ValueError("ID kriteria kualitas harus unik")

    def to_payload(self) -> dict[str, Any]:
        """Bentuk blueprint UI/JSON (dipakai ``AgentBlueprint.to_dict``)."""
        return {"criteria": [item.to_dict() for item in self.criteria]}

    def to_agent_payload(self) -> dict[str, Any]:
        """Bentuk ``platform_settings.evaluation`` untuk API ElevenLabs."""
        return {"criteria": [item.to_agent_payload() for item in self.criteria]}


_MODERATION_CATEGORIES: tuple[str, ...] = (
    "sexual",
    "violence",
    "violence_graphic",
    "harassment",
    "harassment_threatening",
    "hate",
    "hate_threatening",
    "self_harm_instructions",
    "self_harm",
    "self_harm_intent",
    "sexual_minors",
)
"""Kategori ``ModerationConfig`` (OpenAPI 29 Nov 2026)."""

_CONTENT_CATEGORIES: tuple[str, ...] = (
    "sexual",
    "violence",
    "harassment",
    "self_harm",
    "profanity",
    "religion_or_politics",
    "medical_and_legal_information",
)
"""Kategori ``ContentConfig`` (OpenAPI 29 Nov 2026)."""


def _guardrail_categories(categories: tuple[str, ...]) -> dict[str, Any]:
    """Saklar per kategori untuk ``ModerationGuardrail``/``ContentGuardrail``."""
    return {
        "execution_mode": "streaming",
        "config": {name: {"is_enabled": True} for name in categories},
    }


@dataclass(frozen=True, slots=True)
class GuardrailsConfig:
    focus: bool = True
    prompt_injection: bool = True
    content: bool = False
    moderation: bool = True
    custom: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if len(self.custom) > GUARDRAIL_CUSTOM_MAX:
            raise ValueError(f"Aturan larangan khusus maksimal {GUARDRAIL_CUSTOM_MAX}")
        for rule in self.custom:
            _require_text(rule, "Aturan larangan", max_len=GUARDRAIL_CUSTOM_MAX_CHARS)

    def to_payload(self) -> dict[str, Any]:
        """Bentuk ``platform_settings.guardrails`` (``GuardrailsV1``, ``version: "1"``).

        OpenAPI 29 Nov 2026: ``guardrails`` adalah objek ber-discriminator
        ``version``; ``focus``/``prompt_injection`` berupa ``{is_enabled}``,
        ``moderation``/``content`` menerima saklar per kategori, dan ``custom``
        berupa ``{"config": {"configs": [{"name", "prompt"}]}}``. Sebelumnya
        kode mengirim boolean datar sehingga seluruh blok ditolak API.

        Blueprint menyimpan satu saklar boolean per kelompok; ``True`` dipetakan
        ke "semua kategori aktif dengan ambang bawaan platform" dan ``False``
        berarti bagian itu tidak dikirim sama sekali.
        """
        payload: dict[str, Any] = {
            "version": "1",
            "focus": {"is_enabled": bool(self.focus)},
            "prompt_injection": {"is_enabled": bool(self.prompt_injection)},
        }
        if self.moderation:
            payload["moderation"] = _guardrail_categories(_MODERATION_CATEGORIES)
        if self.content:
            payload["content"] = _guardrail_categories(_CONTENT_CATEGORIES)
        if self.custom:
            payload["custom"] = {
                "config": {
                    "configs": [
                        {
                            "is_enabled": True,
                            "name": f"Aturan khusus {index}",
                            "prompt": rule,
                        }
                        for index, rule in enumerate(self.custom, start=1)
                    ]
                }
            }
        return payload

    def to_dict(self) -> dict[str, Any]:
        return {
            "focus": bool(self.focus),
            "prompt_injection": bool(self.prompt_injection),
            "content": bool(self.content),
            "moderation": bool(self.moderation),
            "custom": list(self.custom),
        }


ManagedToolKind = Literal["handoff", "note", "booking", "notify", "webhook"]


@dataclass(frozen=True, slots=True)
class ManagedToolConfig:
    kind: str
    enabled: bool = True
    label: str = ""
    webhook_url: str = ""
    webhook_name: str = ""
    notify_channel: str = "whatsapp"
    notify_target: str = ""
    secret_ref: str = ""

    def __post_init__(self) -> None:
        if self.kind not in MANAGED_TOOL_KINDS:
            raise ValueError("Jenis aksi tidak dikenal")
        if len(self.label or "") > 80:
            raise ValueError("Nama aksi maksimal 80 karakter")
        if self.notify_channel not in ("whatsapp", "email"):
            raise ValueError("Saluran notifikasi tidak dikenal")
        if len(self.webhook_url or "") > 2048:
            raise ValueError("Alamat tujuan terlalu panjang")
        if self.webhook_url and not self.webhook_url.strip().startswith("https://"):
            raise ValueError("Alamat tujuan wajib memakai HTTPS")

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "enabled": bool(self.enabled),
            "label": self.label,
            "webhook_url": self.webhook_url,
            "webhook_name": self.webhook_name,
            "notify_channel": self.notify_channel,
            "notify_target": self.notify_target,
            "secret_ref": self.secret_ref,
        }

    def to_ui_dict(self) -> dict[str, Any]:
        row = self.to_dict()
        row.pop("secret_ref", None)
        return row

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ManagedToolConfig":
        row = _mapping_row(data, "Aksi")
        allowed = {
            "kind",
            "enabled",
            "label",
            "webhook_url",
            "webhook_name",
            "notify_channel",
            "notify_target",
        }
        _reject_unknown(row, allowed, prefix="Aksi")
        return cls(
            kind=str(row.get("kind") or ""),
            enabled=bool(row.get("enabled", True)),
            label=str(row.get("label") or ""),
            webhook_url=str(row.get("webhook_url") or ""),
            webhook_name=str(row.get("webhook_name") or ""),
            notify_channel=str(row.get("notify_channel") or "whatsapp"),
            notify_target=str(row.get("notify_target") or ""),
        )


# ---------------------------------------------------------------------------
# Katalog template vertikal Indonesia
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TemplateStep:
    kind: str
    label: str
    instruction: str = ""
    next_label: str | None = None
    tool_kind: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in WORKFLOW_NODE_TYPES:
            raise ValueError(f"Jenis langkah template tidak dikenal: {self.kind}")
        _require_text(self.label, "Nama langkah template", max_len=80)
        if len(self.instruction or "") > 1200:
            raise ValueError("Instruksi langkah template maksimal 1200 karakter")
        if self.kind == "tool":
            kind = (self.tool_kind or "").strip()
            if not kind:
                raise ValueError("Langkah aksi template wajib memilih aksi")
            if kind not in MANAGED_TOOL_KINDS:
                raise ValueError("Aksi langkah template tidak dikenal")


@dataclass(frozen=True, slots=True)
class TemplatePreviewTurn:
    customer: str
    agent: str

    def __post_init__(self) -> None:
        _require_text(self.customer, "Pertanyaan contoh", max_len=300)
        _require_text(self.agent, "Jawaban contoh", max_len=500)

    def to_dict(self) -> dict[str, str]:
        return {"customer": self.customer, "agent": self.agent}


@dataclass(frozen=True, slots=True)
class AgentTestScenario:
    test_id: str
    name: str
    description: str = ""
    utterances: tuple[str, ...] = ()
    expected_behavior: str = ""
    template_id: str | None = None

    def __post_init__(self) -> None:
        _require_identifier(self.test_id, "ID skenario uji")
        _require_text(self.name, "Nama skenario uji", max_len=80)
        if len(self.description or "") > 300:
            raise ValueError("Penjelasan skenario maksimal 300 karakter")
        if len(self.utterances) > 5:
            raise ValueError("Skenario uji maksimal 5 kalimat pelanggan")
        for line in self.utterances:
            _require_text(line, "Kalimat pelanggan", max_len=500)
        if len(self.expected_behavior or "") > 500:
            raise ValueError("Perilaku yang diharapkan maksimal 500 karakter")

    def to_dict(self) -> dict[str, Any]:
        return {
            "test_id": self.test_id,
            "name": self.name,
            "description": self.description,
            "utterances": list(self.utterances),
            "expected_behavior": self.expected_behavior,
            "template_id": self.template_id,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AgentTestScenario":
        row = _mapping_row(data, "Skenario uji")
        allowed = {
            "test_id",
            "id",
            "name",
            "description",
            "utterances",
            "expected_behavior",
            "template_id",
        }
        _reject_unknown(row, allowed, prefix="Skenario uji")
        raw_id = row.get("test_id") or row.get("id") or row.get("name")
        return cls(
            test_id=_normalize_identifier(raw_id, fallback="uji"),
            name=str(row.get("name") or ""),
            description=str(row.get("description") or ""),
            utterances=tuple(
                str(item) for item in _rows(row.get("utterances"), "Kalimat pelanggan")
            ),
            expected_behavior=str(row.get("expected_behavior") or ""),
            template_id=(str(row["template_id"]) if row.get("template_id") else None),
        )


@dataclass(frozen=True, slots=True)
class AgentTemplate:
    template_id: str
    vertical: str
    name: str
    tagline: str
    industries: tuple[str, ...]
    greeting: str
    business_focus: str
    steps: tuple[TemplateStep, ...]
    data_fields: tuple[DataCollectionField, ...] = ()
    evaluation: tuple[EvaluationCriterion, ...] = ()
    procedures: tuple[AgentProcedure, ...] = ()
    guardrails_custom: tuple[str, ...] = ()
    knowledge_suggestions: tuple[str, ...] = ()
    test_scenarios: tuple[AgentTestScenario, ...] = ()
    preview_turns: tuple[TemplatePreviewTurn, ...] = ()
    recommended_plan: str = "starter"

    def __post_init__(self) -> None:
        _require_identifier(self.template_id, "ID template")
        _require_text(self.vertical, "Industri template", max_len=80)
        _require_text(self.name, "Nama template", max_len=80)
        _require_text(self.tagline, "Ringkasan template", max_len=200)
        _require_text(self.greeting, "Sapaan template", max_len=1000)
        _require_text(self.business_focus, "Fokus bisnis template", max_len=2000)
        if not 3 <= len(self.steps) <= 8:
            raise ValueError("Template butuh 3–8 langkah")
        if not any(step.kind in ("end", "transfer") for step in self.steps):
            raise ValueError("Template wajib punya langkah penutup atau alihkan")
        if len(self.knowledge_suggestions) < 3:
            raise ValueError("Template butuh minimal 3 saran pengetahuan")
        if not 1 <= len(self.test_scenarios) <= 5:
            raise ValueError("Template butuh 1–5 skenario uji")
        if not 2 <= len(self.preview_turns) <= 4:
            raise ValueError("Template butuh 2–4 contoh percakapan")
        if len(self.data_fields) > 20:
            raise ValueError("Field data pelanggan template maksimal 20")

    # -- representasi -----------------------------------------------------
    def to_summary(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "vertical": self.vertical,
            "name": self.name,
            "tagline": self.tagline,
            "industries": list(self.industries),
            "step_count": len(self.steps),
            "recommended_plan": self.recommended_plan,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "vertical": self.vertical,
            "name": self.name,
            "tagline": self.tagline,
            "industries": list(self.industries),
            "greeting": self.greeting,
            "business_focus": self.business_focus,
            "recommended_plan": self.recommended_plan,
            "steps": [
                {
                    "kind": step.kind,
                    "label": step.label,
                    "instruction": step.instruction,
                    **({"next_label": step.next_label} if step.next_label else {}),
                    **({"tool_kind": step.tool_kind} if step.tool_kind else {}),
                }
                for step in self.steps
            ],
            "data_fields": [item.to_dict() for item in self.data_fields],
            "evaluation": [item.to_dict() for item in self.evaluation],
            "procedures": [item.to_dict() for item in self.procedures],
            "guardrails_custom": list(self.guardrails_custom),
            "knowledge_suggestions": list(self.knowledge_suggestions),
            "test_scenarios": [item.to_dict() for item in self.test_scenarios],
            "preview_turns": [turn.to_dict() for turn in self.preview_turns],
        }

    # -- kompilasi --------------------------------------------------------
    def to_workflow(self) -> AgentWorkflow:
        nodes: list[WorkflowNode] = []
        used: set[str] = set()
        label_to_id: dict[str, str] = {}
        for index, step in enumerate(self.steps):
            base = _slugify(step.label, fallback=f"langkah_{index + 1}")
            node_id = base
            suffix = 2
            while node_id in used:
                node_id = f"{base[:37]}_{suffix}"
                suffix += 1
            used.add(node_id)
            label_to_id[step.label.strip().lower()] = node_id
            nodes.append(
                WorkflowNode(
                    node_id=node_id,
                    type=step.kind,  # type: ignore[arg-type]
                    label=step.label,
                    instruction=step.instruction,
                    tool_kind=step.tool_kind,
                    transfer_to="staff" if step.kind == "transfer" else None,
                )
            )

        end_node = next((node for node in nodes if node.type == "end"), None)
        if end_node is None and not any(node.type == "transfer" for node in nodes):
            nodes.append(
                WorkflowNode(
                    node_id="selesai",
                    type="end",
                    label="Tutup panggilan",
                    instruction="Akhiri panggilan dengan sopan.",
                )
            )
            end_node = nodes[-1]

        edges: list[WorkflowEdge] = []
        for index, step in enumerate(self.steps):
            source = nodes[index]
            if source.type == "end":
                continue
            target_id: str | None = None
            if step.next_label:
                target_id = label_to_id.get(step.next_label.strip().lower())
                if target_id is None:
                    raise ValueError(
                        f"Langkah '{step.label}' menunjuk langkah yang tidak ada: {step.next_label}"
                    )
            elif source.type != "transfer" and index + 1 < len(self.steps):
                target_id = nodes[index + 1].node_id
            elif source.type != "transfer":
                target_id = end_node.node_id if end_node is not None else None
            if target_id and target_id != source.node_id:
                edges.append(WorkflowEdge(source=source.node_id, target=target_id))
        return AgentWorkflow(
            nodes=tuple(nodes), edges=tuple(edges), prevent_subagent_loops=True
        )

    def to_blueprint(self, *, voice_id: str = DEFAULT_DEMO_VOICE_ID) -> "AgentBlueprint":
        return AgentBlueprint(
            agent_name=self.name,
            greeting=self.greeting,
            business_focus=self.business_focus,
            workflow=self.to_workflow(),
            template_id=self.template_id,
            language="id",
            procedures=self.procedures,
            audio=AudioConfig(voice_id=voice_id, voice_name="Suara kurasi", style="ramah"),
            turn=TurnConfig(),
            queue=QueueConfig(),
            llm_preset="hemat",
            data_collection=self.data_fields,
            evaluation=EvaluationConfig(criteria=self.evaluation),
            guardrails=GuardrailsConfig(
                focus=True,
                prompt_injection=True,
                content=False,
                moderation=True,
                custom=self.guardrails_custom,
            ),
            tools=(
                ManagedToolConfig(kind="handoff", label="Alihkan ke staf"),
                ManagedToolConfig(kind="note", label="Catat pesan"),
            ),
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AgentTemplate":
        row = _mapping_row(data, "Template")
        allowed = {
            "template_id",
            "vertical",
            "name",
            "tagline",
            "industries",
            "greeting",
            "business_focus",
            "recommended_plan",
            "steps",
            "data_fields",
            "evaluation",
            "procedures",
            "guardrails_custom",
            "knowledge_suggestions",
            "test_scenarios",
            "preview_turns",
        }
        _reject_unknown(row, allowed, prefix="Template")

        procedures: list[AgentProcedure] = []
        for index, raw in enumerate(_rows(row.get("procedures"), "SOP template")):
            procedure_row: Mapping[str, Any] = _mapping_row(raw, "SOP template")
            if "procedure_id" not in procedure_row:
                procedure_row = {
                    **procedure_row,
                    "procedure_id": _slugify(
                        procedure_row.get("name"), fallback=f"sop_{index + 1}"
                    ),
                }
            procedures.append(AgentProcedure.from_dict(procedure_row))

        steps: list[TemplateStep] = []
        for raw in _rows(row.get("steps"), "Langkah template"):
            step_row = _mapping_row(raw, "Langkah template")
            steps.append(
                TemplateStep(
                    kind=str(step_row.get("kind") or ""),
                    label=str(step_row.get("label") or ""),
                    instruction=str(step_row.get("instruction") or ""),
                    next_label=(
                        str(step_row["next_label"]) if step_row.get("next_label") else None
                    ),
                    tool_kind=(
                        str(step_row["tool_kind"]) if step_row.get("tool_kind") else None
                    ),
                )
            )

        data_fields: list[DataCollectionField] = []
        for raw in _rows(row.get("data_fields"), "Field data template"):
            field_row = _mapping_row(raw, "Field data template")
            data_fields.append(
                DataCollectionField(
                    key=str(field_row.get("key") or ""),
                    type=str(field_row.get("type") or "string"),  # type: ignore[arg-type]
                    description=str(field_row.get("description") or ""),
                    required=bool(field_row.get("required", False)),
                    values=tuple(
                        str(item) for item in _rows(field_row.get("values"), "Pilihan field data")
                    ),
                )
            )

        preview_turns: list[TemplatePreviewTurn] = []
        for raw in _rows(row.get("preview_turns"), "Contoh percakapan"):
            turn_row = _mapping_row(raw, "Contoh percakapan")
            preview_turns.append(
                TemplatePreviewTurn(
                    customer=str(turn_row.get("customer") or ""),
                    agent=str(turn_row.get("agent") or ""),
                )
            )

        return cls(
            template_id=_normalize_identifier(row.get("template_id"), fallback="template"),
            vertical=str(row.get("vertical") or ""),
            name=str(row.get("name") or ""),
            tagline=str(row.get("tagline") or ""),
            industries=tuple(
                str(item) for item in _rows(row.get("industries"), "Industri template")
            ),
            greeting=str(row.get("greeting") or ""),
            business_focus=str(row.get("business_focus") or ""),
            steps=tuple(steps),
            data_fields=tuple(data_fields),
            evaluation=tuple(
                EvaluationCriterion.from_dict(item)
                for item in _rows(row.get("evaluation"), "Evaluasi template")
            ),
            procedures=tuple(procedures),
            guardrails_custom=tuple(
                str(item)
                for item in _rows(row.get("guardrails_custom"), "Aturan larangan template")
            ),
            knowledge_suggestions=tuple(
                str(item)
                for item in _rows(row.get("knowledge_suggestions"), "Saran pengetahuan")
            ),
            test_scenarios=tuple(
                AgentTestScenario.from_dict(item)
                for item in _rows(row.get("test_scenarios"), "Skenario uji template")
            ),
            preview_turns=tuple(preview_turns),
            recommended_plan=str(row.get("recommended_plan") or "starter"),
        )


# ---------------------------------------------------------------------------
# Blueprint bisnis (input compiler) dan hasil kompilasi
# ---------------------------------------------------------------------------

_BLUEPRINT_KEYS: Final = {
    "template_id",
    "agent_name",
    "greeting",
    "business_focus",
    "language",
    "workflow",
    "procedures",
    "audio",
    "turn",
    "queue",
    "llm_preset",
    "data_collection",
    "evaluation",
    "guardrails",
    "tools",
}


@dataclass(frozen=True, slots=True)
class AgentBlueprint:
    agent_name: str
    greeting: str
    business_focus: str
    workflow: AgentWorkflow
    audio: AudioConfig
    template_id: str | None = None
    language: str = "id"
    procedures: tuple[AgentProcedure, ...] = ()
    turn: TurnConfig = field(default_factory=TurnConfig)
    queue: QueueConfig = field(default_factory=QueueConfig)
    llm_preset: str = "hemat"
    data_collection: tuple[DataCollectionField, ...] = ()
    evaluation: EvaluationConfig = field(default_factory=EvaluationConfig)
    guardrails: GuardrailsConfig = field(default_factory=GuardrailsConfig)
    tools: tuple[ManagedToolConfig, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.workflow, AgentWorkflow):
            raise ValueError("Alur agen tidak valid")
        if not isinstance(self.audio, AudioConfig):
            raise ValueError("Suara agen wajib dipilih")
        if not isinstance(self.turn, TurnConfig):
            raise ValueError("Pengaturan jeda bicara tidak valid")
        if not isinstance(self.queue, QueueConfig):
            raise ValueError("Pengaturan antrean tidak valid")
        if not isinstance(self.evaluation, EvaluationConfig):
            raise ValueError("Pengaturan evaluasi tidak valid")
        if not isinstance(self.guardrails, GuardrailsConfig):
            raise ValueError("Pengaturan pagar pengaman tidak valid")
        object.__setattr__(self, "procedures", tuple(self.procedures))
        object.__setattr__(self, "data_collection", tuple(self.data_collection))
        object.__setattr__(self, "tools", tuple(self.tools))
        _require_text(self.agent_name, "Nama agen", max_len=120)
        _require_text(self.greeting, "Sapaan agen", max_len=1000)
        _require_text(self.business_focus, "Fokus bisnis", max_len=2000)
        if self.language not in ("id", "en", "multi"):
            raise ValueError("Bahasa agen tidak dikenal")
        if self.llm_preset not in LLM_PRESETS:
            raise ValueError("Profil kecerdasan tidak dikenal")
        if len(self.data_collection) > 20:
            raise ValueError("Field data pelanggan maksimal 20")
        if len(self.procedures) > 20:
            raise ValueError("SOP maksimal 20")
        for item in self.procedures:
            if not isinstance(item, AgentProcedure):
                raise ValueError("SOP tidak valid")
        for item in self.data_collection:
            if not isinstance(item, DataCollectionField):
                raise ValueError("Field data pelanggan tidak valid")
        kinds = [tool.kind for tool in self.tools]
        if len(set(kinds)) != len(kinds):
            raise ValueError("Setiap jenis aksi hanya boleh dipilih sekali")

    def to_dict(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "agent_name": self.agent_name,
            "greeting": self.greeting,
            "business_focus": self.business_focus,
            "language": self.language,
            "workflow": self.workflow.to_payload(),
            "procedures": [item.to_dict() for item in self.procedures],
            "audio": self.audio.to_dict(),
            "turn": self.turn.to_dict(),
            "queue": self.queue.to_dict(),
            "llm_preset": self.llm_preset,
            "data_collection": [item.to_dict() for item in self.data_collection],
            "evaluation": self.evaluation.to_payload(),
            "guardrails": self.guardrails.to_dict(),
            "tools": [item.to_ui_dict() for item in self.tools],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AgentBlueprint":
        """Bangun blueprint dari JSON API/DB.

        Kunci tak dikenal ditolak dengan pesan ``Pengaturan tidak dikenal: <key>``
        (kontrak §2.8), dan setiap bagian opsional yang salah tipe menghasilkan
        ``ValueError`` bahasa Indonesia — bukan ``AttributeError``.
        """
        if not isinstance(data, Mapping):
            raise ValueError("Pengaturan agen harus berupa objek")
        unknown = sorted(set(data) - _BLUEPRINT_KEYS)
        if unknown:
            raise ValueError(f"Pengaturan tidak dikenal: {', '.join(unknown)}")

        workflow_raw = data.get("workflow")
        if not isinstance(workflow_raw, Mapping):
            raise ValueError("Alur agen wajib diisi")
        nodes: list[WorkflowNode] = []
        for raw in _rows(workflow_raw.get("nodes"), "Langkah alur"):
            node_row = _mapping_row(raw, "Langkah alur")
            node_id = node_row.get("node_id") or node_row.get("id")
            nodes.append(
                WorkflowNode(
                    node_id=_slugify(node_id, fallback="langkah"),
                    type=str(node_row.get("type") or ""),  # type: ignore[arg-type]
                    label=str(node_row.get("label") or ""),
                    instruction=str(node_row.get("instruction") or ""),
                    tool_kind=(
                        str(node_row["tool_kind"]) if node_row.get("tool_kind") else None
                    ),
                    transfer_to=(
                        str(node_row["transfer_to"]) if node_row.get("transfer_to") else None
                    ),
                )
            )
        if not nodes:
            raise ValueError("Alur agen wajib punya langkah")
        edges: list[WorkflowEdge] = []
        for raw in _rows(workflow_raw.get("edges"), "Perpindahan alur"):
            edge_row = _mapping_row(raw, "Perpindahan alur")
            edges.append(
                WorkflowEdge(
                    source=_slugify(edge_row.get("source"), fallback="langkah"),
                    target=_slugify(edge_row.get("target"), fallback="langkah"),
                    condition=str(edge_row.get("condition") or ""),
                )
            )

        audio_raw = data.get("audio")
        if not isinstance(audio_raw, Mapping):
            raise ValueError("Suara agen wajib dipilih")
        audio = AudioConfig(
            voice_id=str(audio_raw.get("voice_id") or ""),
            voice_name=str(audio_raw.get("voice_name") or ""),
            style=str(audio_raw.get("style") or "ramah"),
            speed=(audio_raw.get("speed") if audio_raw.get("speed") is not None else None),
            stability=(
                audio_raw.get("stability")
                if audio_raw.get("stability") is not None
                else None
            ),
        )

        turn_raw = _optional_mapping(data.get("turn"), "Jeda bicara")
        turn = TurnConfig(
            style=str(turn_raw.get("style") or "normal"),
            turn_timeout_s=(
                turn_raw.get("turn_timeout_s")
                if turn_raw.get("turn_timeout_s") is not None
                else 7.0
            ),
            noisy_environment_detection=bool(
                turn_raw.get("noisy_environment_detection", False)
            ),
            soft_timeout_enabled=bool(turn_raw.get("soft_timeout_enabled", True)),
        )

        queue_raw = _optional_mapping(data.get("queue"), "Antrean")
        queue = QueueConfig(
            enabled=bool(queue_raw.get("enabled", False)),
            wait_timeout_seconds=(
                queue_raw.get("wait_timeout_seconds")
                if queue_raw.get("wait_timeout_seconds") is not None
                else 60
            ),
            hold_audio=str(queue_raw.get("hold_audio") or "none"),
            hold_audio_url=str(queue_raw.get("hold_audio_url") or ""),
        )

        evaluation_raw = data.get("evaluation")
        if isinstance(evaluation_raw, Mapping):
            criteria_rows = _rows(evaluation_raw.get("criteria"), "Kriteria kualitas")
        else:
            criteria_rows = _rows(evaluation_raw, "Kriteria kualitas")
        criteria = tuple(EvaluationCriterion.from_dict(item) for item in criteria_rows)

        guardrails_raw = _optional_mapping(data.get("guardrails"), "Pagar pengaman")
        guardrails = GuardrailsConfig(
            focus=bool(guardrails_raw.get("focus", True)),
            prompt_injection=bool(guardrails_raw.get("prompt_injection", True)),
            content=bool(guardrails_raw.get("content", False)),
            moderation=bool(guardrails_raw.get("moderation", True)),
            custom=tuple(
                str(item)
                for item in _rows(guardrails_raw.get("custom"), "Aturan larangan")
            ),
        )

        procedures = tuple(
            AgentProcedure.from_dict(item)
            for item in _rows(data.get("procedures"), "SOP")
        )

        data_collection: list[DataCollectionField] = []
        for raw in _rows(data.get("data_collection"), "Field data pelanggan"):
            field_row = _mapping_row(raw, "Field data pelanggan")
            raw_values = field_row.get("values")
            if not raw_values:
                raw_values = field_row.get("enum_values")
            data_collection.append(
                DataCollectionField(
                    key=str(field_row.get("key") or ""),
                    type=str(field_row.get("type") or "string"),  # type: ignore[arg-type]
                    description=str(field_row.get("description") or ""),
                    required=bool(field_row.get("required", False)),
                    values=tuple(
                        str(item) for item in _rows(raw_values, "Pilihan field data")
                    ),
                )
            )

        tools = tuple(
            ManagedToolConfig.from_dict(item)
            for item in _rows(data.get("tools"), "Aksi")
        )

        return cls(
            agent_name=str(data.get("agent_name") or ""),
            greeting=str(data.get("greeting") or ""),
            business_focus=str(data.get("business_focus") or ""),
            workflow=AgentWorkflow(
                nodes=tuple(nodes),
                edges=tuple(edges),
                prevent_subagent_loops=bool(
                    workflow_raw.get("prevent_subagent_loops", True)
                ),
            ),
            audio=audio,
            template_id=(str(data["template_id"]) if data.get("template_id") else None),
            language=str(data.get("language") or "id"),
            procedures=procedures,
            turn=turn,
            queue=queue,
            llm_preset=str(data.get("llm_preset") or "hemat"),
            data_collection=tuple(data_collection),
            evaluation=EvaluationConfig(criteria=criteria),
            guardrails=guardrails,
            tools=tools,
        )


@dataclass(frozen=True, slots=True)
class CompiledAgent:
    agent_payload: dict[str, Any]
    procedures: tuple[dict[str, Any], ...] = ()
    tools: tuple[dict[str, Any], ...] = ()
    secrets: tuple[dict[str, Any], ...] = ()
    knowledge_base: tuple[dict[str, Any], ...] = ()
    tests: tuple[dict[str, Any], ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Bentuk JSON aman untuk dialog/dry-run/publish.

        ``secrets`` hanya memuat ``{"name", "used_by"}``: nilai rahasia
        (``value``) TIDAK pernah ikut, bahkan bila pemanggil keliru
        menyimpannya di dict secret.
        """
        return {
            "agent_payload": dict(self.agent_payload),
            "procedures": [dict(row) for row in self.procedures],
            "tools": [dict(row) for row in self.tools],
            "secrets": [
                {"name": str(row.get("name") or ""), "used_by": str(row.get("used_by") or "")}
                for row in self.secrets
            ],
            "knowledge_base": [dict(row) for row in self.knowledge_base],
            "tests": [dict(row) for row in self.tests],
            "notes": list(self.notes),
            "privacy": privacy_v17(),
        }


__all__ = [
    "CHANNEL_CAPABILITIES",
    "DEFAULT_DEMO_VOICE_ID",
    "EVALUATION_MAX_CRITERIA",
    "GUARDRAIL_CUSTOM_MAX",
    "GUARDRAIL_CUSTOM_MAX_CHARS",
    "KB_CRAWL_MAX_PAGES",
    "LLM_DEEP_CANDIDATES",
    "LLM_MODEL_DEEP_DEFAULT",
    "LLM_MODEL_FAST",
    "LLM_PRESETS",
    "MANAGED_TOOL_KINDS",
    "PRIVACY_V17",
    "PROCEDURE_MAX_STEPS",
    "TESTING_CREDIT_FEE",
    "TESTING_QUOTA_D24",
    "TOOL_WEBHOOK_TIMEOUT_S",
    "TTS_STYLE_PRESETS",
    "WORKFLOW_MAX_EDGES",
    "WORKFLOW_MAX_NODES",
    "WORKFLOW_NODE_TYPES",
    "AgentBlueprint",
    "AgentPrivacy",
    "AgentProcedure",
    "AgentTemplate",
    "AgentTestScenario",
    "AgentWorkflow",
    "AudioConfig",
    "ChannelCapability",
    "ChannelInboundEvent",
    "ChannelKind",
    "CompiledAgent",
    "CreditKind",
    "CreditLedgerDelta",
    "DEFAULT_REALTIME_MODEL",
    "DEFAULT_TTS_MODEL",
    "DataCollectionField",
    "ElevenLabsAgentConfig",
    "EvaluationConfig",
    "EvaluationCriterion",
    "GuardrailsConfig",
    "InboundKind",
    "LLMPreset",
    "LLMPresetCode",
    "ManagedToolConfig",
    "ManagedToolKind",
    "MediaRef",
    "PostCallReport",
    "QueueConfig",
    "QuotaState",
    "TemplatePreviewTurn",
    "TemplateStep",
    "TurnConfig",
    "TtsStyleCode",
    "TtsStylePreset",
    "WorkflowEdge",
    "WorkflowNode",
    "WorkflowNodeType",
    "privacy_v17",
    "resolve_deep_llm",
]

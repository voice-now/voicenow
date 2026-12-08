"""Human Inbox stateless (Supabase + Meta Cloud API) — satu-satunya inbox resmi D-24.

Tidak ada SQLite container, tidak ada jembatan ke container tenant, tidak ada
Playwright/DOM, tidak ada `wa_identity`. Semua data thread/pesan hidup di
Supabase dan semua pengiriman keluar lewat
:mod:`src.channels.whatsapp_meta`.

Perilaku kunci:

* Idempotensi pesan masuk: ``unique (tenant_id, channel, idempotency_key)`` —
  retry webhook tidak menggandakan baris (dan tidak menggandakan baris usage).
* Isolasi tenant: **setiap** query menyertakan ``tenant_id`` eksplisit.
* Jendela 24 jam: staf yang membalas di luar jendela mendapat status
  ``template_required`` (bukan kegagalan senyap); pesan tidak dikirim.
* Opt-out pelanggan (STOP) mengunci thread ke mode ``human`` dan memblokir
  balasan otomatis maupun staf berikutnya sampai dipulihkan.

DDL tabel inbox ada di :data:`INBOX_SCHEMA_SQL`. Migrasi D-24 dimiliki sub-agen
lain, jadi konstanta ini diekspor untuk ditempel ke
``migrations/0001_init.sql`` (lihat laporan).

Bagian "kompatibilitas legacy" di bawah mempertahankan simbol yang masih
di-import modul lain (tiket/promise/automation) tetapi **fail-closed**: jalur QR
dan pengirim lama sudah tidak ada.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping
from uuid import UUID

from src.inbox_text import is_stop, norm_text, number_digits

CHANNEL = "whatsapp"
MAX_BODY = 4096

# Status baris pesan keluar yang dikenal UI.
OUTBOUND_STATUSES = ("queued", "sent", "delivered", "read", "failed", "blocked", "template_required")

INBOX_SCHEMA_SQL = """
-- D-24 Human Inbox stateless (ditempel ke migrasi D-24 oleh pemilik migrasi).
create table if not exists public.inbox_threads (
  tenant_id       uuid not null references public.tenants(id) on delete cascade,
  channel         text not null default 'whatsapp'
  check (channel in ('whatsapp','webchat','messenger','instagram','tiktok')),
  conversation_id text not null,
  display_name    text,
  mode            text not null default 'ai' check (mode in ('ai','human')),
  generation      integer not null default 0 check (generation >= 0),
  ai_disabled     boolean not null default false,
  opted_out       boolean not null default false,
  handoff_reason  text,
  last_inbound_at timestamptz,
  last_message_at timestamptz,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  primary key (tenant_id, channel, conversation_id)
);
create index if not exists inbox_threads_recent
  on public.inbox_threads (tenant_id, last_message_at desc nulls last);

create table if not exists public.inbox_messages (
  id                  uuid primary key default gen_random_uuid(),
  tenant_id           uuid not null references public.tenants(id) on delete cascade,
  channel             text not null default 'whatsapp',
  conversation_id     text not null,
  direction           text not null check (direction in ('inbound','outbound')),
  sender              text not null check (sender in ('customer','ai','staff','system')),
  body                text,
  media               jsonb not null default '[]'::jsonb,
  provider_message_id text,
  idempotency_key     text not null,
  status              text not null default 'received'
                      check (status in ('received','queued','sent','delivered','read',
                                        'failed','blocked','template_required')),
  provider_error      text,
  actor_id            text,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  unique (tenant_id, channel, idempotency_key)
);
create index if not exists inbox_messages_thread
  on public.inbox_messages (tenant_id, channel, conversation_id, created_at desc);
alter table public.inbox_threads  enable row level security;
alter table public.inbox_messages enable row level security;
revoke all on public.inbox_threads, public.inbox_messages from public, anon, authenticated;
grant select, insert, update, delete on public.inbox_threads, public.inbox_messages
  to postgres, service_role;
"""

MEDIA_TEXT = "[lampiran/pesan suara]"  # pengganti gelembung media untuk staf
STOP_REPLY = (
    "Baik, kami tidak akan membalas otomatis lagi di chat ini. "
    "Tim kami tetap dapat membantu bila Anda menghubungi kembali."
)

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


class InboxStoreUnavailable(RuntimeError):
    """Supabase tidak terjangkau (atau tabel inbox belum dimigrasikan)."""


class InboxError(RuntimeError):
    """Permintaan inbox ditolak (validasi/otorisasi tenant)."""


@dataclass(frozen=True, slots=True)
class InboundRecord:
    """Hasil menyimpan satu pesan masuk (idempoten per ``event_id``)."""

    stored: bool
    duplicate: bool
    motif: str
    mode: str
    generation: int
    opted_out: bool

    def to_payload(self) -> dict[str, Any]:
        return {
            "stored": self.stored,
            "duplicate": self.duplicate,
            "reason": self.motif,
            "thread_mode": self.mode,
            "thread_generation": self.generation,
            "opted_out": self.opted_out,
        }


# ---------------------------------------------------------------------------
# SQL helpers (meniru gaya `meta_channel` supaya escaping konsisten)
# ---------------------------------------------------------------------------


def tenant_uuid(tenant_id: str) -> str:
    value = str(tenant_id or "").strip()
    if not _UUID_RE.match(value):
        raise InboxError("tenant_id must be a UUID")
    return str(UUID(value))


def literal(value: str | None) -> str:
    """String SQL aman via hex (psql -c; bebas escaping/encoding)."""
    if value is None:
        return "NULL"
    return f"convert_from(decode('{str(value).encode().hex()}','hex'),'UTF8')"


def jsonb(value: Any) -> str:
    return literal(json.dumps(value, ensure_ascii=False, default=str)) + "::jsonb"


def timestamp(value: datetime | None) -> str:
    if value is None:
        return "NULL"
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return literal(value.astimezone(timezone.utc).isoformat()) + "::timestamptz"


def _query(sql: str) -> str:
    from src.control_plane import db

    try:
        return db.psql_service(sql)
    except db.DatabaseError as exc:
        raise InboxStoreUnavailable("human inbox store unavailable") from exc


def _json(sql: str, default: Any) -> Any:
    raw = _query(sql).strip()
    if not raw or raw == "null":
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise InboxStoreUnavailable("human inbox store returned invalid payload") from None


def _parse_ts(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def conversation_id_of(sender: str) -> str:
    """Identitas percakapan: digit nomor (E.164 tanpa ``+``), fallback id provider."""
    digits = number_digits(sender)
    return digits or str(sender or "").strip()


# ---------------------------------------------------------------------------
# Tulis: pesan masuk/keluar
# ---------------------------------------------------------------------------


def record_inbound(
    tenant_id: str,
    *,
    event_id: str,
    sender: str,
    text: str | None,
    occurred_at: datetime | None = None,
    media: Iterable[Mapping[str, Any]] = (),
    channel: str = CHANNEL,
) -> InboundRecord:
    """Simpan pesan masuk + perbarui thread. Aman dipanggil berulang (idempoten)."""
    tid = tenant_uuid(tenant_id)
    conversation = conversation_id_of(sender)
    if not conversation:
        raise InboxError("invalid sender")
    key = str(event_id or "").strip()
    if not key:
        raise InboxError("event_id is required (idempotency)")
    body = (text or "").strip()[:MAX_BODY] or None
    opt_out = bool(body and is_stop(body))
    media_rows = [dict(row) for row in media]
    at = timestamp(occurred_at)
    sql = f"""WITH thread AS (
      INSERT INTO public.inbox_threads AS t
        (tenant_id,channel,conversation_id,mode,opted_out,last_inbound_at,last_message_at)
      VALUES ('{tid}',{literal(channel)},{literal(conversation)},
              CASE WHEN {str(opt_out).lower()} THEN 'human' ELSE 'ai' END,
              {str(opt_out).lower()}, coalesce({at},now()), coalesce({at},now()))
      ON CONFLICT (tenant_id,channel,conversation_id) DO UPDATE SET
        last_inbound_at = greatest(coalesce(t.last_inbound_at, excluded.last_inbound_at),
                                   excluded.last_inbound_at),
        last_message_at = greatest(coalesce(t.last_message_at, excluded.last_message_at),
                                   excluded.last_message_at),
        opted_out = t.opted_out OR excluded.opted_out,
        mode = CASE WHEN excluded.opted_out THEN 'human' ELSE t.mode END,
        updated_at = now()
      RETURNING mode,generation,opted_out), stored AS (
      INSERT INTO public.inbox_messages
        (tenant_id,channel,conversation_id,direction,sender,body,media,
         provider_message_id,idempotency_key,status)
      VALUES ('{tid}',{literal(channel)},{literal(conversation)},'inbound','customer',
              {literal(body)},{jsonb(media_rows)},{literal(key)},{literal("in:" + key)},'received')
      ON CONFLICT (tenant_id,channel,idempotency_key) DO NOTHING
      RETURNING id)
      SELECT jsonb_build_object('mode',thread.mode,'generation',thread.generation,
        'opted_out',thread.opted_out,'stored',(SELECT count(*) FROM stored) > 0) FROM thread"""
    row = _json(sql, {})
    return InboundRecord(
        stored=bool(row.get("stored")),
        duplicate=not bool(row.get("stored")),
        motif="opt_out" if opt_out else ("stored" if row.get("stored") else "duplicate"),
        mode=str(row.get("mode") or "ai"),
        generation=int(row.get("generation") or 0),
        opted_out=bool(row.get("opted_out") or opt_out),
    )


def record_outbound(
    tenant_id: str,
    *,
    conversation: str,
    text: str,
    sender: str,
    idempotency_key: str,
    status: str,
    provider_message_id: str | None = None,
    provider_error: str | None = None,
    actor_id: str | None = None,
    booking_offer: str | None = None,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Catat pesan keluar (AI/staf/sistem). Idempoten per ``idempotency_key``."""
    tid = tenant_uuid(tenant_id)
    conversation = str(conversation or "").strip()
    if not conversation:
        raise InboxError("invalid conversation")
    if status not in OUTBOUND_STATUSES:
        raise InboxError("unknown outbound message status")
    offer_column = ",booking_offer" if booking_offer else ""
    offer_value = "," + literal(booking_offer) if booking_offer else ""
    row = _json(
        f"""WITH stored AS (
          INSERT INTO public.inbox_messages
            (tenant_id,channel,conversation_id,direction,sender,body,provider_message_id,
             idempotency_key,status,provider_error,actor_id{offer_column})
          VALUES ('{tid}',{literal(channel)},{literal(conversation)},'outbound',
                  {literal(sender)},{literal((text or '')[:MAX_BODY])},
                  {literal(provider_message_id)},{literal(idempotency_key)},
                  {literal(status)},{literal(provider_error)},{literal(actor_id)}{offer_value})
          ON CONFLICT (tenant_id,channel,idempotency_key) DO UPDATE
            SET status = excluded.status, provider_message_id =
              coalesce(excluded.provider_message_id, public.inbox_messages.provider_message_id),
              provider_error = coalesce(excluded.provider_error,
                                        public.inbox_messages.provider_error),
              updated_at = now()
          RETURNING id,created_at), touch AS (
          UPDATE public.inbox_threads SET last_message_at = now(), updated_at = now()
          WHERE tenant_id='{tid}' AND channel={literal(channel)}
            AND conversation_id={literal(conversation)} RETURNING conversation_id)
          SELECT jsonb_build_object('id',(SELECT id FROM stored),
            'created_at',(SELECT created_at FROM stored))""",
        {},
    )
    return {"id": str(row.get("id") or ""), "created_at": row.get("created_at")}


def mark_receipt(tenant_id: str, provider_message_id: str, status: str) -> int:
    """Perbarui status pesan keluar dari webhook ``statuses[]`` (tenant-scoped)."""
    if status not in ("sent", "delivered", "read", "failed"):
        return 0
    tid = tenant_uuid(tenant_id)
    key = str(provider_message_id or "").strip()
    if not key:
        return 0
    mapped = "sent" if status == "sent" else status
    raw = _query(
        f"""WITH changed AS (UPDATE public.inbox_messages SET status={literal(mapped)},updated_at=now()
        WHERE tenant_id='{tid}' AND direction='outbound'
          AND provider_message_id={literal(key)} RETURNING 1)
        SELECT count(*) FROM changed"""
    )
    try:
        return int((raw or "0").strip() or 0)
    except ValueError:
        return 0


# ---------------------------------------------------------------------------
# Baca: thread & pesan (semua tenant-scoped)
# ---------------------------------------------------------------------------


def last_inbound_at(tenant_id: str, conversation: str, *, channel: str = CHANNEL) -> datetime | None:
    tid = tenant_uuid(tenant_id)
    raw = _query(
        f"SELECT coalesce(to_jsonb(last_inbound_at)::text,'null') FROM public.inbox_threads "
        f"WHERE tenant_id='{tid}' AND channel={literal(channel)} "
        f"AND conversation_id={literal(conversation)}"
    ).strip()
    if not raw or raw == "null":
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return _parse_ts(parsed)


def thread(tenant_id: str, conversation: str, *, channel: str = CHANNEL) -> dict[str, Any] | None:
    """Satu thread (mode, generation, opt-out, handoff) atau ``None``."""
    tid = tenant_uuid(tenant_id)
    row = _json(
        f"""SELECT coalesce(to_jsonb(t)::text,'null') FROM (
        SELECT conversation_id,mode,generation,ai_disabled,opted_out,handoff_reason,
               last_inbound_at,last_message_at,updated_at
        FROM public.inbox_threads WHERE tenant_id='{tid}' AND channel={literal(channel)}
        AND conversation_id={literal(conversation)}) t""",
        None,
    )
    return row if isinstance(row, dict) else None


def has_ai_reply(tenant_id: str, inbound_event_id: str, *, channel: str = CHANNEL) -> bool:
    """True bila balasan AI untuk pesan masuk ini sudah pernah dikirim.

    Mencegah retry webhook mengirim balasan (dan mencatat usage) dua kali.
    """
    tid = tenant_uuid(tenant_id)
    raw = _query(
        f"SELECT 1 FROM public.inbox_messages WHERE tenant_id='{tid}' "
        f"AND channel={literal(channel)} AND idempotency_key="
        f"{literal('ai:' + str(inbound_event_id or '').strip())} LIMIT 1"
    )
    return bool((raw or "").strip())


def list_threads(tenant_id: str, *, limit: int = 100, channel: str = CHANNEL) -> dict[str, Any]:
    """Daftar thread terbaru untuk Human Inbox (dengan cuplikan pesan terakhir)."""
    tid = tenant_uuid(tenant_id)
    size = max(1, min(int(limit), 200))
    rows = _json(
        f"""SELECT coalesce(jsonb_agg(row_to_json(q) ORDER BY q.last_message_at DESC NULLS LAST),'[]'::jsonb)
        FROM (
          SELECT t.conversation_id, t.mode, t.generation, t.ai_disabled, t.opted_out,
                 t.handoff_reason, t.last_message_at, t.last_inbound_at,
                 (SELECT m.body FROM public.inbox_messages m
                   WHERE m.tenant_id=t.tenant_id AND m.channel=t.channel
                     AND m.conversation_id=t.conversation_id
                   ORDER BY m.created_at DESC LIMIT 1) AS last_message,
                 (SELECT m.sender FROM public.inbox_messages m
                   WHERE m.tenant_id=t.tenant_id AND m.channel=t.channel
                     AND m.conversation_id=t.conversation_id
                   ORDER BY m.created_at DESC LIMIT 1) AS last_sender
          FROM public.inbox_threads t
          WHERE t.tenant_id='{tid}' AND t.channel={literal(channel)}
          ORDER BY t.last_message_at DESC NULLS LAST LIMIT {size}) q""",
        [],
    )
    items = rows if isinstance(rows, list) else []
    return {"items": items, "complete": len(items) < size}


def list_messages(
    tenant_id: str,
    conversation: str,
    *,
    limit: int = 200,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Pesan satu thread (urut lama → baru) untuk panel percakapan."""
    tid = tenant_uuid(tenant_id)
    size = max(1, min(int(limit), 500))
    rows = _json(
        f"""SELECT coalesce(jsonb_agg(row_to_json(q) ORDER BY q.created_at),'[]'::jsonb) FROM (
          SELECT id,direction,sender,body,media,status,provider_message_id,actor_id,created_at
          FROM public.inbox_messages
          WHERE tenant_id='{tid}' AND channel={literal(channel)}
            AND conversation_id={literal(conversation)}
          ORDER BY created_at DESC LIMIT {size}) q""",
        [],
    )
    return {"conversation_id": conversation, "items": rows if isinstance(rows, list) else []}


# ---------------------------------------------------------------------------
# Mode AI ↔ manusia, handoff, opt-out
# ---------------------------------------------------------------------------


def set_mode(
    tenant_id: str,
    conversation: str,
    mode: str,
    *,
    actor_id: str | None = None,
    reason: str | None = None,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Ubah mode thread (``ai``/``human``) dan naikkan generation (fencing kirim)."""
    if mode not in ("ai", "human"):
        raise InboxError("unknown mode")
    tid = tenant_uuid(tenant_id)
    opt_out_guard = "AND NOT opted_out" if mode == "ai" else ""
    row = _json(
        f"""WITH updated AS (
        UPDATE public.inbox_threads AS t
        SET mode={literal(mode)}, generation=t.generation+1,
            handoff_reason=CASE WHEN {literal(mode)}='human'
                           THEN coalesce({literal(reason)}, t.handoff_reason) ELSE NULL END,
            updated_at=now()
        WHERE tenant_id='{tid}' AND channel={literal(channel)}
          AND conversation_id={literal(conversation)} {opt_out_guard}
        RETURNING mode,generation,handoff_reason)
        SELECT coalesce(to_jsonb(updated)::text,'null') FROM updated""",
        None,
    )
    if not isinstance(row, dict):
        raise InboxError("thread not found or the customer opted out")
    if actor_id:
        record_outbound(
            tid,
            conversation=conversation,
            text="",
            sender="system",
            idempotency_key=f"mode:{mode}:{row.get('generation')}",
            status="blocked",
            provider_error=None,
            actor_id=actor_id,
            channel=channel,
        )
    return row


def handoff(
    tenant_id: str,
    conversation: str,
    reason: str,
    *,
    actor_id: str | None = None,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Alihkan percakapan ke staf (mode human + alasan handoff)."""
    return set_mode(
        tenant_id, conversation, "human", actor_id=actor_id, reason=reason, channel=channel
    )


def hand_back(
    tenant_id: str,
    conversation: str,
    *,
    actor_id: str | None = None,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Kembalikan percakapan ke AI (ditolak bila pelanggan sudah opt-out)."""
    return set_mode(tenant_id, conversation, "ai", actor_id=actor_id, channel=channel)


def set_ai_disabled(
    tenant_id: str,
    conversation: str,
    disabled: bool,
    *,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Saklar "AI tidak membalas" per percakapan; staf tetap bisa membalas."""
    tid = tenant_uuid(tenant_id)
    row = _json(
        f"""WITH updated AS (
        UPDATE public.inbox_threads AS t SET ai_disabled={str(bool(disabled)).lower()}, updated_at=now()
        WHERE t.tenant_id='{tid}' AND t.channel={literal(channel)}
          AND t.conversation_id={literal(conversation)}
        RETURNING conversation_id,ai_disabled)
        SELECT coalesce(to_jsonb(updated)::text,'null') FROM updated""",
        None,
    )
    if not isinstance(row, dict):
        raise InboxError("thread not found")
    return row


def pending_threads(tenant_id: str, *, limit: int = 50, channel: str = CHANNEL) -> list[dict[str, Any]]:
    """Thread yang menunggu staf (mode human / opt-out / handoff) untuk panel owner."""
    tid = tenant_uuid(tenant_id)
    size = max(1, min(int(limit), 200))
    rows = _json(
        f"""SELECT coalesce(jsonb_agg(row_to_json(q) ORDER BY q.last_message_at DESC NULLS LAST),'[]'::jsonb)
        FROM (SELECT conversation_id,mode,generation,opted_out,handoff_reason,last_message_at
              FROM public.inbox_threads
              WHERE tenant_id='{tid}' AND channel={literal(channel)}
                AND (mode='human' OR opted_out OR handoff_reason IS NOT NULL)
              ORDER BY last_message_at DESC NULLS LAST LIMIT {size}) q""",
        [],
    )
    return rows if isinstance(rows, list) else []


# ---------------------------------------------------------------------------
# Keputusan AI + kirim staf (adapter WhatsApp)
# ---------------------------------------------------------------------------


def ai_allowed(
    tenant_id: str, conversation: str, *, channel: str = CHANNEL,
    expected_generation: int | None = None,
) -> dict[str, Any]:
    """Periksa opt-out, mode, jendela 24 jam, dan generasi thread bila diberikan."""
    from src.channels.whatsapp_meta import service_window_open

    data = thread(tenant_id, conversation, channel=channel)
    if not data:
        return {"allowed": False, "reason": "thread_unknown", "window_open": False}
    inbound = _parse_ts(data.get("last_inbound_at"))
    # A web chat thread has no provider session window: the visitor is on the
    # page right now. WhatsApp keeps its 24-hour service window.
    window_open = True if channel == "webchat" else service_window_open(inbound)
    if data.get("opted_out"):
        return {"allowed": False, "reason": "opted_out", "window_open": window_open}
    if data.get("ai_disabled"):
        return {"allowed": False, "reason": "ai_disabled", "window_open": window_open}
    if data.get("mode") != "ai":
        return {"allowed": False, "reason": "human_mode", "window_open": window_open}
    if not window_open:
        return {"allowed": False, "reason": "window_closed", "window_open": False}
    if expected_generation is not None and data.get("generation") != expected_generation:
        return {"allowed": False, "reason": "ownership_changed", "window_open": True}
    return {"allowed": True, "reason": "ok", "window_open": True}


def _existing_outbound(
    tenant_id: str, idempotency_key: str, *, channel: str = CHANNEL
) -> dict[str, Any] | None:
    """Baris pesan keluar dengan kunci yang sama (idempotensi balasan staf)."""
    tid = tenant_uuid(tenant_id)
    row = _json(
        f"""SELECT coalesce(to_jsonb(q)::text,'null') FROM (
        SELECT id,status,provider_message_id FROM public.inbox_messages
        WHERE tenant_id='{tid}' AND channel={literal(channel)}
          AND idempotency_key={literal(idempotency_key)}) q""",
        None,
    )
    return row if isinstance(row, dict) and row.get("id") else None


async def send_staff_reply(
    tenant_id: str,
    conversation: str,
    text: str,
    *,
    actor_id: str,
    idempotency_key: str | None = None,
    channel: str = CHANNEL,
) -> dict[str, Any]:
    """Kirim balasan staf lewat adapter WhatsApp resmi dan catat hasilnya.

    Hasil bertipe (tidak melempar untuk kasus wajar): ``sent``,
    ``template_required`` (di luar jendela 24 jam), ``blocked`` (opt-out),
    ``failed``. Idempoten per ``idempotency_key`` — kirim ulang dengan kunci sama
    mengembalikan baris lama tanpa memanggil Graph dua kali.
    """
    tid = tenant_uuid(tenant_id)
    body = str(text or "").strip()
    if not body:
        raise InboxError("pesan kosong")
    if len(body) > MAX_BODY:
        raise InboxError("message too long")
    key = str(idempotency_key or "").strip()
    if not key:
        raise InboxError("idempotency_key is required for staff replies")
    prior = _existing_outbound(tid, "out:" + key, channel=channel)
    if prior:
        return {
            "ok": prior.get("status") in ("sent", "delivered", "read"),
            "status": prior.get("status"),
            "provider_message_id": prior.get("provider_message_id"),
            "duplicate": True,
            "message_id": str(prior.get("id")),
        }
    data = thread(tid, conversation, channel=channel)
    if not data:
        raise InboxError("thread not found")
    if data.get("opted_out"):
        record = record_outbound(
            tid,
            conversation=conversation,
            text=body,
            sender="staff",
            idempotency_key="out:" + key,
            status="blocked",
            provider_error="opted_out",
            actor_id=actor_id,
            channel=channel,
        )
        return {
            "ok": False,
            "status": "blocked",
            "reason": "opted_out",
            "message_id": record["id"],
            "duplicate": False,
        }

    inbound = _parse_ts(data.get("last_inbound_at"))
    binding: Mapping[str, Any] | None = None
    try:
        if channel == "webchat":
            from src import webchat

            binding = webchat.binding_for_tenant(tid)
            if binding is not None:
                binding = {**binding, "sender": "human"}
        else:
            from src.meta_channel import binding_for_tenant

            binding = binding_for_tenant(tid)
    except Exception:  # noqa: BLE001 — binding tak terbaca = status bertipe, bukan 500
        binding = None
    if binding is None:
        record = record_outbound(
            tid,
            conversation=conversation,
            text=body,
            sender="staff",
            idempotency_key="out:" + key,
            status="failed",
            provider_error="channel_unavailable",
            actor_id=actor_id,
            channel=channel,
        )
        return {
            "ok": False,
            "status": "failed",
            "reason": "channel_unavailable",
            "message_id": record["id"],
            "duplicate": False,
        }

    if channel == "webchat":
        from src.channels.webchat import send_text as webchat_send_text

        result = await webchat_send_text(
            binding, conversation, body, last_inbound_at=inbound, idempotency_key=key
        )
    else:
        from src.channels.whatsapp_meta import send_text

        result = await send_text(
            binding, conversation, body, last_inbound_at=inbound, idempotency_key=key
        )
    status = "sent" if result.ok else result.status
    record = record_outbound(
        tid,
        conversation=conversation,
        text=body,
        sender="staff",
        idempotency_key="out:" + key,
        status=status,
        provider_message_id=result.provider_message_id,
        provider_error=None if result.ok else (result.error_code or result.detail)[:200],
        actor_id=actor_id,
        channel=channel,
    )
    return {
        "ok": result.ok,
        "status": status,
        "reason": result.detail,
        "provider_message_id": result.provider_message_id,
        "retryable": result.retryable,
        "message_id": record["id"],
        "duplicate": False,
    }


def record_ai_reply(
    tenant_id: str,
    *,
    conversation: str,
    text: str,
    inbound_event_id: str,
    provider_message_id: str | None,
    status: str = "sent",
    provider_error: str | None = None,
    channel: str = CHANNEL,
    booking_offer: str | None = None,
) -> dict[str, Any]:
    """Catat balasan AI (idempotensi mengikuti id pesan masuk → 1 unit usage/balasan)."""
    return record_outbound(
        tenant_id,
        conversation=conversation,
        text=text,
        sender="ai",
        idempotency_key="ai:" + str(inbound_event_id),
        status=status,
        provider_message_id=provider_message_id,
        provider_error=provider_error,
        channel=channel,
        booking_offer=booking_offer,
    )


def readiness(tenant_id: str, *, channel: str = CHANNEL) -> tuple[bool, str]:
    """Siap tidaknya Human Inbox tenant: binding resmi + kredensial terenkripsi."""
    if channel == "webchat":
        try:
            from src import webchat

            return webchat.channel_ready(tenant_id)
        except Exception:  # noqa: BLE001 — status dibaca UI, jangan 500
            return False, "store_unavailable"
    try:
        from src.meta_channel import binding_for_tenant, credential_storage_ready

        if not credential_storage_ready():
            return False, "credential_storage_unavailable"
        if binding_for_tenant(tenant_id) is None:
            return False, "channel_unbound"
        return True, "ready"
    except Exception:  # noqa: BLE001 — status dibaca UI, jangan 500
        return False, "store_unavailable"


# ---------------------------------------------------------------------------
# Kompatibilitas legacy (fail-closed) — lihat docstring modul
# ---------------------------------------------------------------------------


def mode() -> str | None:
    """Legacy compat: kanal resmi aktif → ``'official'``, selain itu ``None``.

    Jalur QR/WhatsApp Web sudah dihapus; modul lama yang memakai nilai ini akan
    berhenti lebih awal (fail-closed) alih-alih mencoba DOM/Playwright.
    """
    return "official" if os.environ.get("META_TECH_PROVIDER_APPROVED") == "1" else None


def sends_enabled() -> bool:
    """Legacy compat: pengirim lama (container/QR) sudah pensiun → selalu False."""
    return False


def conversation_key(title: Any) -> tuple[str, str] | None:
    """Kunci percakapan dari judul chat: nomor resmi atau nama tampilan."""
    digits = number_digits(title)
    if digits:
        return digits, "number"
    name = norm_text(title).strip()
    if not name or len(name) > 120:
        return None
    return "name:" + name, "name"


def admitted(title: Any, activation: dict | None) -> bool:
    """Legacy compat: kanal resmi tidak memakai allowlist judul lagi."""
    return conversation_key(title) is not None


def activation(tenant_id: str, *, max_age: float = 45.0, wait: bool = False) -> dict | None:
    """Legacy compat: aktivasi sekarang diputuskan usage gate, bukan adapter DOM."""
    return None


def _fetch_activation(tenant_id: str) -> dict | None:  # noqa: N802 — nama legacy
    return activation(tenant_id)


def reset_activation() -> None:
    return None


def _vertical() -> str:
    return os.environ.get("TENANT_VERTICAL", "").strip() or "default"


def _notice() -> str | None:
    return None


def staff_verified_conversation(c: Any, tenant: str, conversation: str) -> None:
    """Legacy compat (deprecated): identitas staf kini dari thread Supabase.

    Modul tiket/promise masih memanggil fungsi ini dengan kursor SQLite. Jalur itu
    sudah tidak punya bukti identitas sah, jadi fungsi ini **selalu** ``None``
    (fail-closed) sampai pemanggilnya pindah ke :func:`send_staff_reply`.
    """
    return None


def queue_staff_reply(
    tenant: str, conversation: str, text: str, actor: str, *, idempotency_key: str | None = None
) -> dict:
    """Legacy compat (deprecated): antrean SQLite container sudah tidak ada."""
    return {"status": "skipped", "reason": "legacy_sender_retired"}


def queue_workflow_reply(
    tenant: str, recipient: str, text: str, key: str, *, question: dict | None = None
) -> dict:
    """Legacy compat (deprecated): balasan otomasi lewat adapter resmi, bukan antrean."""
    return {"status": "skipped", "reason": "legacy_sender_retired"}


def send_followup(client: Any, recipient: str, text: str, dispatch_guard: Any = None) -> dict:
    """Legacy compat (deprecated): follow-up tiket harus memakai ``send_staff_reply``."""
    return {"status": "skipped", "reason": "legacy_sender_retired"}


def tick(client: Any, events: list) -> None:
    """Legacy compat (deprecated): listener DOM WhatsApp Web sudah dihapus."""
    return None


__all__ = [
    "CHANNEL",
    "INBOX_SCHEMA_SQL",
    "InboundRecord",
    "InboxError",
    "InboxStoreUnavailable",
    "MEDIA_TEXT",
    "OUTBOUND_STATUSES",
    "STOP_REPLY",
    "activation",
    "admitted",
    "ai_allowed",
    "conversation_id_of",
    "conversation_key",
    "hand_back",
    "handoff",
    "jsonb",
    "last_inbound_at",
    "list_messages",
    "list_threads",
    "literal",
    "mark_receipt",
    "mode",
    "readiness",
    "record_ai_reply",
    "record_inbound",
    "record_outbound",
    "send_staff_reply",
    "sends_enabled",
    "set_mode",
    "thread",
    "tenant_uuid",
    "timestamp",
]

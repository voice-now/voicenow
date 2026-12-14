"""Kanal dan DDL Human Inbox (dulu di :mod:`src.inbox_wa`)."""

from __future__ import annotations

import re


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
  state           text not null default 'ai_handling'
                  check (state in ('ai_handling','needs_human','human','closed')),
  assignee_id     uuid,
  waiting_since   timestamptz,
  closed_at       timestamptz,
  last_handoff_at timestamptz,
  lead_tag        text
                  check (lead_tag is null or lead_tag in ('hot','warm','not_interested','qualified')),
  lead_context    jsonb not null default '{}'::jsonb,
  last_inbound_at timestamptz,
  last_message_at timestamptz,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  primary key (tenant_id, channel, conversation_id)
);
create index if not exists inbox_threads_recent
  on public.inbox_threads (tenant_id, last_message_at desc nulls last);
create index if not exists inbox_threads_lead_tag_recent
  on public.inbox_threads (tenant_id, lead_tag, last_message_at desc nulls last)
  where lead_tag is not null;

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

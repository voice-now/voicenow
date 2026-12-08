-- ---------------------------------------------------------------------------
-- 0005 — First-party web chat channel
--
-- The inbox and channel-binding tables were created with a closed channel list
-- (WhatsApp + three future Meta apps). Web chat is now a real active channel,
-- so the stored rows must accept ``webchat`` too.
--
-- Idempotent and additive: it only widens a check constraint and never drops
-- or rewrites a row, so re-running it on an already migrated database is a
-- no-op. ``migrations/0001_init.sql`` stays the historical baseline; this file
-- is the one place that knows about the new channel.
-- ---------------------------------------------------------------------------

set search_path = public, extensions;

do $$
begin
  -- inbox_threads.channel (inline check created by 0001 -> auto-named)
  if exists (
    select 1 from pg_constraint c
    join pg_class t on t.oid = c.conrelid
    join pg_namespace n on n.oid = t.relnamespace
    where n.nspname = 'public' and t.relname = 'inbox_threads'
      and c.conname = 'inbox_threads_channel_check'
  ) then
    alter table public.inbox_threads drop constraint inbox_threads_channel_check;
  end if;
  alter table public.inbox_threads
    add constraint inbox_threads_channel_check
    check (channel in ('whatsapp','webchat','messenger','instagram','tiktok'));

  -- channel_bindings.channel: web chat keys live in config, but the column is
  -- shared by every channel and a future binding row must be storable.
  if exists (
    select 1 from pg_constraint c
    join pg_class t on t.oid = c.conrelid
    join pg_namespace n on n.oid = t.relnamespace
    where n.nspname = 'public' and t.relname = 'channel_bindings'
      and c.conname = 'channel_bindings_channel_check'
  ) then
    alter table public.channel_bindings drop constraint channel_bindings_channel_check;
  end if;
  alter table public.channel_bindings
    add constraint channel_bindings_channel_check
    check (channel in ('whatsapp','webchat','messenger','instagram','tiktok'));
exception
  when duplicate_object then null;
end $$;

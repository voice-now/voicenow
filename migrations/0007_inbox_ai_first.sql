-- ---------------------------------------------------------------------------
-- 0007 — AI-first, channel-agnostic Human Inbox
--
--   * explicit ownership state machine on inbox_threads
--     (ai_handling | needs_human | human | closed), with an assignee, a
--     waiting-since clock and a closed marker.
--
-- Idempotent and additive: no existing row is deleted and re-running the file
-- leaves the same schema.
-- ---------------------------------------------------------------------------

-- ---------------------------------------------------------------------------
-- 1. Ownership columns
-- ---------------------------------------------------------------------------

alter table public.inbox_threads add column if not exists state text;
alter table public.inbox_threads add column if not exists assignee_id uuid;
alter table public.inbox_threads add column if not exists waiting_since timestamptz;
alter table public.inbox_threads add column if not exists closed_at timestamptz;
alter table public.inbox_threads add column if not exists last_handoff_at timestamptz;

-- Backfill from the pre-state representation: mode + handoff_reason.
update public.inbox_threads
   set state = case
     when closed_at is not null then 'closed'
     when mode = 'ai' then 'ai_handling'
     when handoff_reason is not null and assignee_id is null then 'needs_human'
     else 'human'
   end
 where state is null;

alter table public.inbox_threads alter column state set default 'ai_handling';
alter table public.inbox_threads alter column state set not null;

do $$
begin
  if not exists (
    select 1 from pg_constraint c
    join pg_class t on t.oid = c.conrelid
    join pg_namespace n on n.oid = t.relnamespace
    where n.nspname = 'public' and t.relname = 'inbox_threads'
      and c.conname = 'inbox_threads_state_check'
  ) then
    alter table public.inbox_threads
      add constraint inbox_threads_state_check
      check (state in ('ai_handling','needs_human','human','closed'));
  end if;
end $$;

update public.inbox_threads
   set waiting_since = coalesce(last_inbound_at, last_message_at, updated_at)
 where waiting_since is null and state <> 'closed';

update public.inbox_threads
   set closed_at = coalesce(closed_at, updated_at)
 where state = 'closed' and closed_at is null;

update public.inbox_threads
   set last_handoff_at = coalesce(last_handoff_at, last_message_at)
 where state = 'needs_human' and last_handoff_at is null;

create index if not exists inbox_threads_state_recent
  on public.inbox_threads (tenant_id, state, last_message_at desc nulls last);

create index if not exists inbox_threads_assignee
  on public.inbox_threads (tenant_id, assignee_id)
  where assignee_id is not null;

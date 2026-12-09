-- ---------------------------------------------------------------------------
-- 0007 — AI-first, channel-agnostic Human Inbox
--
--   * explicit ownership state machine on inbox_threads
--     (ai_handling | needs_human | human | closed), with an assignee, a
--     waiting-since clock and a closed marker;
--   * publish gate that only asks for the WhatsApp-link consent row when a
--     WhatsApp channel is actually bound. A web-chat-only install has no
--     WhatsApp account to link, so Flow publishing must not demand that row.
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

-- ---------------------------------------------------------------------------
-- 2. Publish gate: only ask for the WhatsApp-link consent when WhatsApp is bound
-- ---------------------------------------------------------------------------

create or replace function public.whatsapp_channel_bound(p_tenant uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select exists (
           select 1 from public.meta_channels mc where mc.tenant_id = p_tenant
         )
      or exists (
           select 1 from public.channel_bindings b
            where b.tenant_id = p_tenant
              and b.channel = 'whatsapp'
              and b.status = 'active'
         )
$$;

revoke all on function public.whatsapp_channel_bound(uuid) from public, anon, authenticated;
grant execute on function public.whatsapp_channel_bound(uuid) to service_role;

-- The name is kept for the existing RPCs (publish_agent_config,
-- begin/finish_console_agent_publish); its meaning is now channel-scoped: a
-- business with no WhatsApp binding has nothing to consent to, so publishing a
-- Flow is allowed (entitlement/identity gates live elsewhere).
create or replace function public.has_current_consent(p_tenant uuid, p_user uuid)
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select case
    when not public.whatsapp_channel_bound(p_tenant) then true
    else exists (
      select 1
        from public.consents c
        join public.tenants t on t.id = c.tenant_id and t.owner_id = c.user_id
        cross join public.current_consent_versions() v
       where c.tenant_id = p_tenant
         and c.user_id = p_user
         and c.kind = 'whatsapp_link'
         and c.doc_version = v.doc_version
         and c.terms_version = v.terms_version
         and c.privacy_version = v.privacy_version
    )
  end
$$;

revoke execute on function public.has_current_consent(uuid, uuid) from public, anon, authenticated;
grant execute on function public.has_current_consent(uuid, uuid) to service_role;

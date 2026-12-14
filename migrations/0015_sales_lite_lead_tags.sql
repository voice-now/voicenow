-- ---------------------------------------------------------------------------
-- 0015 — Sales Lite lead triage tags on the Human Inbox
--
--   * `lead_tag` is an optional qualification label a human or the agent can
--     attach to a conversation before taking over: hot | warm | not_interested
--     | qualified | NULL (not classified yet);
--   * `lead_context` keeps the small, non-secret evidence the classifier read
--     from the first inbound message (goal, message volume, site scale, Meta
--     readiness) so a human sees why a lead is hot without replaying the chat.
--
-- Additive and idempotent: no row is deleted, no column changed in place, and
-- re-running the file leaves the same schema.
-- ---------------------------------------------------------------------------

alter table public.inbox_threads add column if not exists lead_tag text;
alter table public.inbox_threads
  add column if not exists lead_context jsonb not null default '{}'::jsonb;

do $$
begin
  if not exists (
    select 1 from pg_constraint c
    join pg_class t on t.oid = c.conrelid
    join pg_namespace n on n.oid = t.relnamespace
    where n.nspname = 'public' and t.relname = 'inbox_threads'
      and c.conname = 'inbox_threads_lead_tag_check'
  ) then
    alter table public.inbox_threads
      add constraint inbox_threads_lead_tag_check
      check (lead_tag is null or lead_tag in ('hot','warm','not_interested','qualified'));
  end if;
end $$;

-- Filtering `GET /api/inbox?lead_tag=hot` stays an index scan per business.
create index if not exists inbox_threads_lead_tag_recent
  on public.inbox_threads (tenant_id, lead_tag, last_message_at desc nulls last)
  where lead_tag is not null;

comment on column public.inbox_threads.lead_tag is
  'Sales Lite qualification: hot, warm, not_interested or qualified (NULL = unclassified).';
comment on column public.inbox_threads.lead_context is
  'Why the lead got its tag: goal, message volume, site scale, Meta readiness.';

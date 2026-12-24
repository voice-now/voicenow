-- ---------------------------------------------------------------------------
-- 0018 — Linked Facebook Page ID for manual Instagram DM (Page-linked)
--
-- Instagram DM MVP supports only Instagram Professional accounts linked to a
-- Facebook Page. `public.channel_bindings.external_id` stores the Instagram
-- Professional Account ID (ig_id) for channel='instagram'; this additive
-- column stores the linked Facebook Page ID separately so verification can
-- prove the Page <-> Instagram link and subscription can target the Page.
--
-- Idempotent and additive: no rows dropped, no consent tables, and re-running
-- this file leaves the same schema.
-- ---------------------------------------------------------------------------

alter table public.channel_bindings
  add column if not exists page_id text;

comment on column public.channel_bindings.page_id is
  'Linked Facebook Page ID for Page-linked Instagram DM bindings; external_id stores the Instagram Professional Account ID.';

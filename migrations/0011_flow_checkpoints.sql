-- ---------------------------------------------------------------------------
-- 0011 — Postgres-backed LangGraph checkpoints
--
-- A single-process install is happy with the SQLite checkpoint file that
-- ``FLOW_CHECKPOINTS_PATH`` names, but a multi-worker deployment cannot share
-- that file: two workers would hold two different heads of the same
-- conversation thread. This migration gives the graph the same durable store
-- the control plane already uses, so every worker resolves one thread from one
-- database.
--
-- The shape mirrors LangGraph's own checkpoint contract (``thread_id`` +
-- ``checkpoint_ns`` + ``checkpoint_id`` is the identity of a snapshot):
--
--   * ``flow_checkpoints`` holds the serialized checkpoint blob (bytea, the
--     typed payload produced by ``JsonPlusSerializer``) and its metadata
--     (jsonb, searched by ``list(filter=...)``).
--   * ``flow_checkpoint_writes`` holds the pending channel writes for one
--     checkpoint, keyed by task and index exactly like the SQLite saver, so an
--     interrupted graph can replay a super-step.
--
-- Both tables are ordinary tenant-agnostic tables: isolation is the thread key
-- (``tenant_id:conversation_id``), never the database. Keeping the keys as
-- text means a self-hoster never has to migrate existing SQLite thread ids.
--
-- Idempotent and additive: re-running this file leaves the same schema, and
-- ``src.flow.graph.checkpoints.PostgresCheckpointSaver.setup`` executes the
-- same DDL so a process can initialise its own store.
-- ---------------------------------------------------------------------------

create table if not exists public.flow_checkpoints (
  thread_id            text not null,
  checkpoint_ns        text not null default '',
  checkpoint_id        text not null,
  parent_checkpoint_id text,
  -- ``JsonPlusSerializer.dumps_typed`` returns (type, bytes); the type tells
  -- the saver whether the blob is msgpack or json.
  type                 text not null,
  checkpoint           bytea not null,
  metadata             jsonb not null default '{}'::jsonb,
  created_at           timestamptz not null default now(),
  primary key (thread_id, checkpoint_ns, checkpoint_id)
);

comment on table public.flow_checkpoints is
  'LangGraph checkpoints per conversation thread; blob is typed by `type`.';
comment on column public.flow_checkpoints.metadata is
  'CheckpointMetadata jsonb (source/step/parents/run_id), used by list(filter=...).';

-- The common read is "newest checkpoint for this thread and namespace"; a
-- descending composite index makes that an index-only lookup. The second index
-- serves delete_thread/list-by-thread without a namespace.
create index if not exists flow_checkpoints_latest_idx
  on public.flow_checkpoints (thread_id, checkpoint_ns, checkpoint_id desc);
create index if not exists flow_checkpoints_thread_idx
  on public.flow_checkpoints (thread_id);

create table if not exists public.flow_checkpoint_writes (
  thread_id     text not null,
  checkpoint_ns text not null default '',
  checkpoint_id text not null,
  task_id       text not null,
  task_path     text not null default '',
  idx           integer not null,
  channel       text not null,
  type          text not null,
  value         bytea not null,
  primary key (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
);

comment on table public.flow_checkpoint_writes is
  'Pending LangGraph writes for one checkpoint, ordered by (task_path, task_id, idx).';

-- Reads replay every write of a checkpoint in super-step order. Including the
-- sort columns in the index keeps that replay ordered without a sort node.
create index if not exists flow_checkpoint_writes_lookup_idx
  on public.flow_checkpoint_writes
     (thread_id, checkpoint_ns, checkpoint_id, task_path, task_id, idx);

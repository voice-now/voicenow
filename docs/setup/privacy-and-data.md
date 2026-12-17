# Privacy and data on a self-hosted install

Voice Now runs on a server you control, with your own Meta app and your own
model provider credentials. This page states what the software sends, what it
stores, where that data lives, and how it is deleted. Every claim names the file
or table that implements it in this repository; a bare filename is unique here.

## 1. Nothing leaves your server by default

- No telemetry and no usage reporting. The reporter is off in the shipped
  environment ([`.env.example`](../../.env.example)); when a caller does invoke
  it, `src/telemetry.py` sends to one configured URL, which defaults to loopback
  (`http://127.0.0.1:3000`).
- No browser analytics. The PostHog client in `web/instrumentation-client.ts`
  starts only when `NEXT_PUBLIC_POSTHOG_KEY` or
  `NEXT_PUBLIC_POSTHOG_PROJECT_TOKEN` is set. Neither name is in `.env.example`.
- Usage rows stay in your database, in `public.usage_events`
  (`migrations/0001_init.sql`).
- The self-hosted open-source core has no WhatsApp or AI Inbox consent gate
  and stores no WhatsApp/AI Inbox consent records or consent journal. Two
  separate features keep their own consent-like data and are listed in §3:
  broadcast draft contact-permission fields (`public.broadcast_drafts`) and
  the optional internal demo transcript capture consent/transcript tables
  (`src/storage/demo_transcripts.py`, enabled only when
  `DEMO_TRANSCRIPT_CANDIDATE_ENABLED=1`).

Outbound traffic exists only in these cases:

| Destination | When it is used | Code |
| --- | --- | --- |
| `graph.facebook.com` (Meta Graph API) | you connect a WhatsApp number, or the agent sends a message | `src/meta_graph_setup/`, `src/channels/whatsapp_meta.py`, `src/unified_server_meta_routes.py` |
| the model, speech and embedding URLs you set (`LLM_BASE_URL`, `STT_BASE_URL`, `TTS_BASE_URL`, `EMBED_BASE_URL`, `QWEN_REALTIME_URL`) | the agent answers, transcribes audio, speaks, or embeds a knowledge document | `src/pipeline/turn.py`, `src/providers/`, `src/storage/rag_ingest.py` |
| your SMTP server (`SMTP_HOST`) | you invite a staff member and SMTP is configured | `src/install.py` |
| your plugin endpoint (`PLUGIN_<NAME>_URL`) | a plugin tool call routed through `PluginRegistry.call()` by your integration | `src/plugins/` |
| PostHog | only when you set `NEXT_PUBLIC_POSTHOG_KEY` | `web/instrumentation-client.ts` |

The offline profile (`docker compose --profile local up`) replaces the model and
speech URLs with containers on the same host (`compose.local.yml`).

## 2. What you are responsible for

- Your Meta app, your WhatsApp Business Account and the number you connect. The
  software never supplies or manages them.
- Your model provider bills. Calls to `LLM_BASE_URL`, `STT_BASE_URL`,
  `TTS_BASE_URL`, `EMBED_BASE_URL` and the Qwen endpoints are billed by the
  provider you choose.
- The data of your end customers. You are the controller; the software
  processes that data on your server for you.
- Lawful notices and consent where required in your jurisdiction. The
  self-hosted open-source core has no WhatsApp or AI Inbox consent gate or
  record and does not collect or store that consent on your behalf; the
  separate broadcast contact-permission fields and optional demo transcript
  capture are operator-enabled features described in §3. The operator is
  responsible for providing any notices and obtaining any consent required for
  their use.
- Identifying the assistant where required. The agent's greeting is editable
  in onboarding and in agent settings; this disclosure is your decision and, in
  many jurisdictions, your legal duty.
- Keeping secrets out of version control. Operator-provided `LLM_*`, `STT_*` and
  `TTS_*` environment values stay in your environment and are never written to
  Postgres. Keys saved in the dashboard are encrypted with `src/model_credentials.py`
  (Fernet; `MODEL_CONFIG_ENCRYPTION_KEY` or a key derived from `JWT_SECRET`)
  before they reach Postgres. `.env.example` marks the secrets that leave the box.

## 3. What the software stores, and where

Two stores live on your server: a Postgres database (the Compose `db` service)
and one SQLite file for the operational rows. Table names below are exact.

| Data | Table (store) | Defined in |
| --- | --- | --- |
| Business, agent config, channel binding | `public.tenants`, `public.channel_bindings` (Postgres) | `migrations/0001_init.sql` |
| Meta binding and encrypted System User token | `public.meta_channels`; the token is the `encrypted_token` column, Fernet-encrypted with `META_TOKEN_ENCRYPTION_KEY`. While a one-time bind link is open the ciphertext also sits in `public.whatsapp_token_links.encrypted_token` | `migrations/0001_init.sql`, `migrations/0009_agent_mcp.sql`, `src/meta_channel.py`, `src/whatsapp_token_links.py` |
| Conversations and messages | `public.inbox_threads`, `public.inbox_messages` (Postgres); `inbox_conversations`, `inbox_incoming`, `inbox_outbox` (SQLite runtime state) | `migrations/0001_init.sql`, `src/inbox_state/schema.py` |
| Calls, tickets, reservations, chat events | `calls`, `tickets`, `reservations`, `bookings`, `chat_events`, `message_templates` (SQLite) | `src/storage/schema.py` |
| Knowledge documents and chunks | `public.rag_documents`, `public.rag_chunks` (Postgres); the static file `data/knowledge.yaml` | `migrations/0001_init.sql`, `docker/api-entrypoint.sh` |
| Broadcast drafts and contact permission fields | `public.broadcast_drafts` (Postgres; the draft `entries` JSON stores each contact's `consent` and `reference` permission fields from the broadcasts UI) | `migrations/0001_init.sql`, `web/lib/broadcasts.ts` |
| Optional demo transcript capture (internal canary) | `demo_transcript_consents`, `demo_transcript_sessions`, `demo_transcript_turns` (SQLite `VOICE_AGENT_DB`; written only when `DEMO_TRANSCRIPT_CANDIDATE_ENABLED=1`) | `src/storage/demo_transcripts.py` |
| Deletion requests | `public.data_policy_delete_requests`, `public.audit_events` (Postgres); `data_policy_delete_requests` (SQLite) | `src/control_plane/data_policy.py`, `src/audit.py`, `src/policy_metadata/` |
| Audit trail | `public.audit_events` | `migrations/0001_init.sql`, `src/audit.py` |
| Model and speech keys | Owner-saved destination keys are stored as **Fernet ciphertext only** in `public.tenant_model_config.api_key_ciphertext` and `public.tenant_voice_ai_configs.llm_key_ciphertext` / `stt_key_ciphertext` / `tts_key_ciphertext` (`src/model_credentials.py`). Operator-supplied `LLM_*` / `STT_*` / `TTS_*` environment values are never written to Postgres | `migrations/0012_model_provider_config.sql`, `migrations/0013_voice_ai_configs.sql`, `src/model_credentials.py`, `src/model_config.py`, `src/voice_model_config.py`, `.env.example` |

The SQLite path comes from `VOICE_AGENT_DB` and defaults to
`data/voice_agent.db` (`src/storage/connections.py`). Inside the Compose `api`
container that is `/app/data/voice_agent.db`. The Compose file mounts `./data`
read-only at `/app/data-seed` and does not mount `/app/data` as a volume
(`docker-compose.yml`, service `api`), so rows in that file are lost when the
container is recreated. Postgres rows live in the `db-data` volume.

Retention is yours to set. The repository has no timer or job that deletes
business rows: the `src/retention/` package is a command-line tool that an operator runs,
and it changes nothing without an explicit `apply` and a preview file.

## 4. What happens when you connect a channel

- The System User token is encrypted before the insert
  (`src/meta_channel.py`, `encrypted_token`) and is decrypted only for an
  outbound Graph call.
- Incoming messages arrive on the webhook, are verified with `META_APP_SECRET`
  (`src/unified_server_meta_routes.py`) and are written to the inbox tables.
- The agent's reply is composed with the model provider you configured; the
  conversation content the turn needs is sent to that provider
  (`src/pipeline/turn.py`). With no model URL set, the turn fails closed and the
  conversation goes to the human inbox.
- Audio is not recorded: `record_audio` defaults to `False`
  (`src/providers/realtime.py`), and `src/retention/` lists call audio as a
  category that must not exist.
- Disconnecting a channel deletes nothing; history stays until you delete it.

## 5. Deleting a business and its data

There is no supported one-command deletion in this release. What exists:

**A request from the dashboard (audit record only).**
`Settings → Privacy & security → Delete account` calls
`POST /api/account/deletion-request` (`src/audit.py`). It inserts one
`public.audit_events` row with action `account.deletion_requested` and shows a
notice that an operator must process it manually. It deletes nothing. The
request is listed by an operator
alert (`pending_deletions()` in `src/control_plane/ops_alerts.py`), and no code turns it into a
deletion.

**An operator purge command (local rows only).**
`python -m src.retention preview --tenant <uuid> --category tenant-records
--out preview.json` followed by the `apply` subcommand for the same tenant and
category. The categories are `call-audio`, `call-transcript`, `demo-transcript`
and `tenant-records` (`src/retention/`). `tenant-records` covers the SQLite
tables `ticket_wa_intent_events`, `ticket_wa_intents`, `call_followup_events`,
`reservations`, `tickets`, `chat_events`, `calls` and `message_templates`. The
command refuses to run unless the same SQLite database has a `tenants` table
with `id` or `tenant_id`, `owner_id` and a `status` of `deleted`, `closed` or
`inactive` (`src/control_plane/data_policy.py`: `_canonical_account_status`, `_resolve_policy_active`).
`src/storage/schema.py` creates no `tenants` table, so on a stock install this
category always holds. The file categories (`call-audio`, `call-transcript`)
take `--tenant host`, or the container's `TENANT_ID`, and read `--root`, which
defaults to the `recordings/` directory. Run the subcommand with `--help` for
the exact flags.

**A verified-request ledger (requires a status the repository never sets).**
The operator CLI in `src/control_plane/data_policy.py` has a `register-request` subcommand
(`--tenant`, `--owner-id`, `--verified-by`, `--receipt`) that writes
`public.data_policy_delete_requests`. It refuses unless `public.tenants.status`
is already `deleted`, and no shipped command sets that status.

**Postgres rows.**
No API endpoint deletes a tenant. As the database superuser you can delete the
tenant row; tables with `on delete cascade` go with it, including
`public.inbox_threads`, `public.inbox_messages`, `public.rag_documents`,
`public.rag_chunks`, `public.meta_channels`, `public.channel_bindings` and
`public.audit_events` (`migrations/0001_init.sql`). Two tables reference
`public.tenants` without a cascade and have to be cleared first. Replace
`:tenant` with the UUID, or pass `-v tenant=<uuid>` to `psql`:

```sql
BEGIN;
DELETE FROM public.data_policy_delete_requests WHERE tenant_id = :tenant;
DELETE FROM public.usage_events WHERE tenant_id = :tenant;
DELETE FROM public.tenants WHERE id = :tenant;  -- cascades the tenant rows
COMMIT;
```

Run this block as the Postgres superuser (`postgres` by default in
`docker-compose.yml`).

**Files.**
The `apply` subcommand for `call-audio` and `call-transcript` removes the audio
and turn files under `recordings/`; run it with `--help` for the preview-file
and journal flags. On a single-business install
the remaining data paths are `data/` (knowledge and profile files) and the
`api-state` volume (the runtime usage spool); remove them with the API stopped.
The SQLite file can be deleted whole, which also deletes every business in it.

There is no export endpoint for business data in this release. The only CSV
routes are admin and demo exports (`src/control_plane/admin.py`,
`src/unified_server_agent_routes.py`).

## 6. Contact

The project is open source under Apache-2.0. Questions and issues go to the
repository: <https://github.com/voice-now/voicenow/issues>. There is no sales
address.

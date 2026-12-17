# Deployment overview

Voice Now is a self-hosted application. You can run it on one machine with
Docker Compose, on your own server through Coolify, or on a managed PaaS
(Railway, Render). The API and dashboard images are the same everywhere; only
the surrounding Supabase-compatible infrastructure and TLS differ.

| | Local Docker Compose | Coolify | Railway | Render |
| --- | --- | --- | --- | --- |
| **Best for** | Development, evaluation, offline AI | Full self-hosting on your own server | Two-service managed deployment | Fastest public HTTPS demo |
| **Guide** | [Main README](../../README.md#quickstart) | [coolify.md](coolify.md) | [railway.md](railway.md) | [render.md](render.md) |
| **Template** | `docker-compose.yml` | `deploy/coolify/docker-compose.yml` | `railway.toml`, `deploy/railway/*.toml` | `render.yaml` |
| **Supabase (Auth + REST)** | Self-hosted in the stack | Self-hosted in the stack | Supabase Cloud or a self-hosted template | Supabase Cloud |
| **Offline AI (`--profile local`)** | Yes, bundled profile | No — point at external endpoints | No — point at external endpoints | No — point at external endpoints |
| **TLS** | None (loopback only) | Automatic (Coolify proxy) | Automatic | Automatic |
| **Database migration** | Automatic (`db-init`) | Automatic (`db-init`) | Manual (`psql`) | Manual (`psql`) |
| **Secrets** | Local `.env` | Coolify variables | Railway variables | Render `sync: false` variables |
| **Ops burden** | Lowest | Medium (you own the server) | Low | Low |
| **Cost** | Your hardware | VPS + domain | Usage-based | Plan-based |
| **Horizontal scaling** | Single host | Single API replica | Single API replica | Single API replica |

## Choosing a target

- **Just want to try it?** Use the local [Docker Compose
  quickstart](../../README.md#quickstart). Nothing external is required, and
  `--profile local` adds offline LLM/STT/TTS containers.
- **Want the full stack on your own server, with real domains?** Use
  [Coolify](coolify.md). It is the only target that runs the self-hosted
  Supabase stack (Postgres + GoTrue + PostgREST + Kong) alongside the API and
  dashboard.
- **Want managed infrastructure and already use Supabase Cloud?** Use
  [Railway](railway.md) or [Render](render.md). Both build the same two
  images; Railway gives you service-level networking control, Render gives you
  a one-click Blueprint.
- **Need the absolute shortest path to a public URL?** [Render](render.md) with
  the Deploy button is the fewest steps.

## What every target needs

| Capability | Why |
| --- | --- |
| **Postgres 15+ with pgvector** | The baseline schema uses `vector` for RAG and `pg_trgm` for search. Supabase images/projects provide both. |
| **GoTrue-compatible auth** | The API verifies Supabase user JWTs through `SUPABASE_URL/auth/v1/.well-known/jwks.json` (RS256/ES256). It fails closed: `ALLOW_OPEN_API=0`. |
| **PostgREST-compatible REST** | The dashboard reads tables through the Supabase client. |
| **A public HTTPS origin** | Required for signup redirects, Supabase auth callbacks and the Meta webhook. |
| **An OpenAI-compatible LLM** | Optional but recommended. Empty = typed degradation (no generated replies). |
| **STT / TTS endpoints** | Optional. Empty = voice notes are routed to the Human Inbox instead of being transcribed. |

## Shared configuration

Every deployment reads the same environment variables. The full annotated list
is in [`.env.example`](../../.env.example); the essentials:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Postgres connection string (direct, not the Supabase REST URL). |
| `SUPABASE_URL` | Gateway origin used for JWKS and REST calls. |
| `SUPABASE_ANON_KEY` | Browser-facing key. |
| `SUPABASE_SERVICE_ROLE_KEY` | Server-side key. Never expose it to the browser. |
| `JWT_SECRET` | Signing/verification secret for the Supabase keys in self-hosted deployments. |
| `META_TOKEN_ENCRYPTION_KEY` | Fernet key for Meta access tokens at rest. |
| `META_WEBHOOK_VERIFY_TOKEN`, `META_APP_SECRET` | Meta webhook verification. |
| `PUBLIC_BASE_URL` | Public origin printed as the Meta webhook base. |
| `LLM_*`, `STT_*`, `TTS_*` | OpenAI-compatible provider endpoints. |
| `ALLOW_OPEN_API` | Must stay `0` in any deployed environment. |

The API image honours a platform-assigned `PORT` (Render, Railway, Coolify);
the dashboard image does the same, defaulting to `3001`.

## After the first deploy

1. Open `/signup` and create the first account.
2. Complete onboarding (business profile, language, persona).
3. Open `/setup` and configure the LLM provider.
4. Connect WhatsApp with the guided Meta Business portfolio wizard.
5. Send a test message; the conversation (and any audio handoff) should appear
   in the Human Inbox.
6. Run `./scripts/check-internal-identifiers.sh` and gitleaks before publishing
   your fork.

## Migrations

`migrations/` is an ordered set: `0001_init.sql` is the baseline and later
numbered files (`0002`–`0016`) extend it. On a fresh database, apply every
file in order exactly once.

- Local Compose and Coolify apply all files automatically through the
  `db-init` one-shot service, recording each version and checksum in
  `public.schema_migrations` so a second start is a no-op.
- Railway and Render expect you to run the files in order with `psql` (see the
  platform guides) because the database lives outside the application runtime.
  Running only `0001_init.sql` leaves out schema added by later migrations.

### Upgrading from v1.0.x (irreversible consent removal)

Migration `0016_drop_consents.sql` permanently deletes the legacy WhatsApp/AI
Inbox consent tables `public.consents`, `public.ai_inbox_consent_evidence` and
`public.ai_inbox_consent_revocations` and every row in them; no copy or archive
is kept by default. Before applying it on an existing v1.0.x database, back up
the database or export those tables if you need the rows:

```sh
# Full Postgres backup
docker compose exec -T db pg_dump -U postgres -d postgres -Fc > voicenow-pre-0016.dump
# Or export the legacy tables only (manual psql: pg_dump "$DATABASE_URL" ...)
docker compose exec -T db pg_dump -U postgres -d postgres \
  -t public.consents -t public.ai_inbox_consent_evidence \
  -t public.ai_inbox_consent_revocations > voicenow-consent-rows.sql
```

`docker/db-init.sh` logs a preflight warning before applying `0016` when those
tables still exist. See the main README's
[upgrade section](../../README.md#upgrading-from-v10x-irreversible-consent-removal).

## Security checklist

- [ ] `ALLOW_OPEN_API=0` on the API.
- [ ] Secrets live in the platform's secret store, never in Git.
- [ ] Supabase service-role key is only on the API service.
- [ ] Public domains are HTTPS-only.
- [ ] `META_TOKEN_ENCRYPTION_KEY` is backed up separately from the database.
- [ ] Database backups are scheduled.
- [ ] The matched auth key set is rotated before real customer traffic (Coolify
      and other self-hosted Supabase deployments; see
      [coolify.md](coolify.md#required--matched-auth-key-set)).

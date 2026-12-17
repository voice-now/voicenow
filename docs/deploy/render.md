# Deploy Voice Now on Render

[Render](https://render.com) is the fastest way to get a public HTTPS
deployment without managing a server. The Blueprint at
[`render.yaml`](../../render.yaml) creates two Docker web services:

| Service | Image | Health check | Purpose |
| --- | --- | --- | --- |
| `voicenow-api` | root `Dockerfile` | `/healthz` | FastAPI API, automation scheduler, Meta webhook |
| `voicenow-web` | `web/Dockerfile` (`./web` context) | `/login` | Next.js dashboard; proxies `/api` and `/control` to the API |

Auth and table access need a **Supabase-compatible** Postgres. The Blueprint
therefore expects an existing Supabase project (Supabase Cloud is the quickest
path) instead of creating a plain Render Postgres — a plain Postgres does not
provide GoTrue (`/auth/v1`) or PostgREST (`/rest/v1`), so login and the
dashboard would not work.

> For a fully self-hosted stack on your own server, use
> [Coolify](coolify.md) instead. See [docs/deploy/README.md](README.md) for the
> full comparison.

---

## What you need

- A GitHub/GitLab repository containing this project (fork it, or push your
  copy). Render Blueprints deploy from a Git repository.
- A [Render account](https://dashboard.render.com/register).
- A Supabase project (Cloud) **or** a self-hosted Supabase with a publicly
  reachable HTTPS gateway.
- The Supabase **direct/session-pooler** connection string, project URL, anon
  key and service-role key.

---

## 1. Prepare the Supabase project

1. Create a project at [database.new](https://database.new) and note:
   - **Project URL** — `https://<project-ref>.supabase.co`
   - **Anon key** and **service_role key** — Project Settings → API
   - **Connection string** — Project Settings → Database → Connect. Prefer the
     **Session pooler** (`aws-0-<region>.pooler.supabase.com:5432`,
     user `postgres.<project-ref>`): it is IPv4-reachable from Render, while
     the direct `db.<project-ref>.supabase.co` host is IPv6-only on newer
     projects.
2. Make sure the project signs user tokens **asymmetrically** (ES256/RS256).
   New Supabase projects do this by default and publish the public keys at
   `https://<project-ref>.supabase.co/auth/v1/.well-known/jwks.json`. The API
   verifies tokens through that JWKS endpoint; legacy HS256-only projects must
   enable **JWT signing keys** (Project Settings → JWT Keys) before the
   dashboard login works.
3. For a quick evaluation, disable **Confirm email** under Authentication →
   Providers → Email, so new accounts can sign in immediately. For production,
   configure SMTP and keep confirmation enabled.
4. Apply the baseline schema (step 5).

## 2. Deploy the Blueprint

Use the Deploy to Render button (or adjust the repository URL for your fork):

```
https://render.com/deploy?repo=https://github.com/voice-now/voicenow
```

Or open **New + → Blueprint**, connect the repository, and keep `render.yaml`
as the Blueprint path. Render reads the file and shows the two services plus
every environment variable that needs a value.

> The Deploy button only becomes publicly clickable once the repository is
> public. Until then, use **New + → Blueprint** with your private repo.

The Blueprint sets `region: oregon` and leaves the instance type at Render's
default (`0.5c-512mb`). Lower it to `free` for a short evaluation (services
sleep after inactivity and cold-start slowly) or raise it for real traffic.
Keep both services in the same region so private networking stays
low-latency.

## 3. Required environment variables

Render marks these as `sync: false`: they are prompted for at Blueprint
creation, stored encrypted, and never written to Git.

### `voicenow-api`

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Supabase Session pooler or direct Postgres URL, e.g. `postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require` |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `SUPABASE_ANON_KEY` | Supabase anon key |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase service_role key (server-side only) |
| `JWT_SECRET` | Supabase project JWT secret if your project still exposes one; otherwise any long random string. The API itself verifies tokens via JWKS, not this value. |
| `META_TOKEN_ENCRYPTION_KEY` | Fernet key — see below |
| `META_WEBHOOK_VERIFY_TOKEN` | Random string you also paste into the Meta app webhook settings |
| `META_APP_SECRET` | Meta app secret (webhook signature verification) |
| `PUBLIC_BASE_URL` | Public API origin, e.g. `https://voicenow-api.onrender.com` |
| `EVENT_INGEST_TOKEN` | Random token for the usage ingest endpoint (`openssl rand -hex 32`) |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Any OpenAI-compatible chat endpoint; leave empty for typed degradation |
| `STT_BASE_URL`, `STT_API_KEY`, `STT_MODEL` | Optional speech-to-text endpoint |
| `TTS_BASE_URL`, `TTS_API_KEY`, `TTS_MODEL` | Optional text-to-speech endpoint |

Fixed values in the Blueprint: `APP_ENV=production`, `ALLOW_OPEN_API=0`,
`META_BYO_ENABLED=1`, `AGENT_TZ=UTC`.

Generate the Fernet key once and keep it stable — changing it makes every
stored Meta token unreadable:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### `voicenow-web`

| Variable | Value |
| --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase anon key |
| `NEXT_PUBLIC_API_BASE_URL` | Leave empty — same-origin proxy |
| `API_INTERNAL_URL` | Wired from `voicenow-api` via `fromService.hostport`; do not set manually |

Render resolves `API_INTERNAL_URL` to the API's private address
(`host:port`). `web/next.config.js` normalises it to `http://host:port` at build
time and uses it for the `/api`, `/control`, `/healthz` and `/offer` rewrites.

## 4. Build-time variables (important)

Next.js inlines every `NEXT_PUBLIC_*` value **at build time**, and
`API_INTERNAL_URL` is also read while `next build` runs (it is baked into the
rewrite table). Render passes service environment variables to Docker builds as
build arguments, so:

1. Fill in `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` and the
   API private address **before the first web build**.
2. After changing any of them, trigger **Clear build cache & deploy** — a plain
   restart reuses the old bundle.
3. `NEXT_PUBLIC_API_BASE_URL` stays empty. The browser talks to the dashboard
   origin only; the Next.js server proxies API calls over Render private
   networking. Do not point it at the API's public URL unless you also enable
   CORS on the API.

## 5. Apply the database migrations

The API does not run migrations automatically. Apply every file in
`migrations/` in order, once, on a fresh database:

```bash
DATABASE_URL="postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require"
for f in migrations/*.sql; do
  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$f" || break
done
```

You can run this from your workstation against the Supabase pooler, or paste
each file into the Supabase SQL editor in numeric order (the baseline
`0001_init.sql` first; do not stop at `0001` — later files add the usage-alert,
webchat, MCP, model-config and voice-AI schema). The API image ships the SQL
files at `/app/migrations` but intentionally has no `psql` client, so a Render
Shell is not the right place to apply migrations.

Verify:

```bash
psql "$DATABASE_URL" -c "select count(*) from public.tenants;"   # after first onboarding
```

## 6. Finish setup

1. Open `https://voicenow-web.onrender.com/signup` and create the first
   account (or use the Supabase Auth dashboard to invite a user).
2. Complete onboarding, then open `/setup`.
3. Configure the LLM (and optionally STT/TTS) variables on `voicenow-api` and
   redeploy.
4. Open `/setup` → **Connect your Meta Business portfolio** and follow the
   wizard. The callback URL is
   `https://voicenow-api.onrender.com/api/meta/webhook`.
5. Set the same verify token in the Meta app and subscribe to the `messages`
   field. Meta requires HTTPS — Render provides it automatically.

> The API's Meta webhook is also reachable through the dashboard
> (`https://voicenow-web.onrender.com/api/meta/webhook`) because the dashboard
> proxies `/api/*`. Use the API service URL so the webhook does not depend on
> the dashboard instance waking up.

## 7. Custom domains

- **Dashboard**: add `app.example.com` under the web service → Settings →
  Custom Domains, then set `SITE_URL=https://app.example.com` on the API and
  redeploy.
- **API**: add `api.example.com` under the API service, then update
  `PUBLIC_BASE_URL=https://api.example.com` and redeploy.
- **Supabase gateway**: stays on Supabase Cloud, so no Render domain is needed.

If you change the API domain, rebuild the web service (Clear build cache &
deploy) only if you changed `API_INTERNAL_URL`; the private address does not
depend on public domains.

## 8. Upgrades and operations

- **Upgrade**: push to the connected branch. Render rebuilds both services. If
  a new migration file is added (for example `0002_*.sql`), apply it with
  `psql` before or right after the API redeploy. `0016_drop_consents.sql`
  permanently deletes legacy consent tables and rows on v1.0.x installs (no
  archive); back up or export them first if needed — see
  [Upgrading from v1.0.x](README.md#upgrading-from-v10x-irreversible-consent-removal).
- **Logs**: service → Logs. The API prints structured request/automation logs;
  the web service prints Next.js request logs.
- **Scaling**: keep `voicenow-api` at **one** instance. Automation scheduling
  and the worker run in-process; multiple instances would double-schedule
  work. The web service can scale horizontally.
- **Health checks**: Render restarts a service when `/healthz` (API) or
  `/login` (web) stops returning 2xx. Both images also ship a Docker
  `HEALTHCHECK` that honours the injected `PORT`.
- **Free plan**: services spin down after inactivity, so the first request
  after idle is slow. Meta webhook deliveries can time out during a cold start;
  use a paid plan for webhook-driven traffic.

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Web build fails with `NEXT_PUBLIC_SUPABASE_ANON_KEY` errors at runtime | Variable added after the image was built | Set the variable, then **Clear build cache & deploy**. |
| Login succeeds but every `/api/*` call is `401` | Supabase project uses HS256-only tokens, so the API's JWKS verification fails | Enable asymmetric **JWT signing keys** in Supabase settings, or use a project that supports them. |
| Dashboard calls `http://localhost:3000` | `NEXT_PUBLIC_API_BASE_URL` was set to localhost | Empty it and rebuild. |
| API cannot reach the database | Direct Supabase host is IPv6-only | Use the Session pooler connection string. |
| `relation "public.profiles" does not exist` | Migrations not applied | Apply all `migrations/*.sql` files in order (step 5). |
| Meta webhook verification fails | `PUBLIC_BASE_URL` or verify token mismatch | Match the Meta app configuration, redeploy the API, and retry. |
| API builds but exits immediately | Missing required environment variable | Check service logs; the API validates critical configuration at startup. |

## Security notes

- All secrets are `sync: false`; nothing secret is stored in `render.yaml`.
- `ALLOW_OPEN_API=0` keeps the API fail-closed.
- The service-role key stays on the API service; never add it to the web
  service.
- Rotate `META_TOKEN_ENCRYPTION_KEY` only together with re-entering the Meta
  System User token, and rotate `EVENT_INGEST_TOKEN` on a schedule.
- See the main [security notes](../../README.md#security).

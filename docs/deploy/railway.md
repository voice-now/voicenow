# Deploy Voice Now on Railway

[Railway](https://railway.com) runs the API and dashboard as two Docker
services from one repository, with private networking between them.

| Service | Root directory | Config as code | Public port | Health check |
| --- | --- | --- | --- | --- |
| `api` | repository root | `/railway.toml` or `/deploy/railway/api.railway.toml` | container `3000` | `/healthz` |
| `web` | `/web` | `/deploy/railway/web.railway.toml` | container `3001` | `/login` |

Auth and table reads need a Supabase-compatible Postgres. Options:

1. **Supabase Cloud** (simplest) — the API points at the Supabase project URL
   and database; the dashboard points at the same project URL.
2. **A Supabase template on Railway** — deploy a self-hosted Supabase template
   in the same project and use its gateway/public URL. A bare Railway Postgres
   is not enough: it has no GoTrue (`/auth/v1`) or PostgREST (`/rest/v1`), so
   login and the dashboard would not work.

> Prefer a single-server, fully self-hosted stack? Use
> [Coolify](coolify.md). For a comparison of all targets, see
> [docs/deploy/README.md](README.md).

---

## What you need

- A Railway account and a GitHub repository containing this project.
- A Supabase project (Cloud) **or** a self-hosted Supabase with a public HTTPS
  gateway.
- The Supabase project URL, anon key, service-role key and Postgres connection
  string.

---

## 1. Create the API service

1. In Railway, choose **New Project → Deploy from GitHub repo** and select the
   repository.
2. Rename the created service to **`api`** (the web service will reference
   `api.railway.internal`, so the name matters).
3. Keep **Root Directory** empty (repository root). Railway detects
   `Dockerfile` and builds the API image.
4. Railway reads `/railway.toml` automatically. It sets:
   - builder `DOCKERFILE`
   - health check `/healthz`
   - restart policy `ON_FAILURE`
   - watch patterns for `src/`, `migrations/`, the lockfile and the Dockerfile.
5. Add a variable `PORT=3000` so the API always listens on a deterministic
   private-networking port (the image CMD honours `PORT`; without it Railway
   may assign a different value).

If you later split the repository root config between services, set the API
service's **Config-as-code path** to `/deploy/railway/api.railway.toml`
instead; that file contains the same build/deploy settings.

## 2. Create the dashboard service

1. In the same project, choose **+ New → GitHub repo** and select the same
   repository again.
2. Rename the service to **`web`**.
3. Set **Root Directory** to `/web`.
   Railway builds a Docker service from its root directory and looks for
   `Dockerfile` there, so this makes `web/Dockerfile` the build with `web/` as
   the context. Building from the repository root would make
   `COPY package.json` target the wrong directory.
4. Set the service's **Config-as-code path** to
   `/deploy/railway/web.railway.toml` (absolute path from the repository root).
   It sets the `/login` health check and the `web/**` watch patterns.
5. Add a variable `PORT=3001` so the Next.js server binds a stable port.

## 3. Environment variables

### `api`

| Variable | Value |
| --- | --- |
| `PORT` | `3000` |
| `APP_ENV` | `production` |
| `ALLOW_OPEN_API` | `0` |
| `META_BYO_ENABLED` | `1` |
| `AGENT_TZ` | `UTC` |
| `DATABASE_URL` | Supabase Session pooler/direct URL, e.g. `postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require` |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `SUPABASE_ANON_KEY` | Supabase anon key |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase service_role key |
| `JWT_SECRET` | Supabase project JWT secret when the project exposes one; otherwise any long random string. The API verifies tokens through JWKS, not this value. |
| `META_TOKEN_ENCRYPTION_KEY` | Fernet key — see below |
| `META_WEBHOOK_VERIFY_TOKEN` | Random string also configured in the Meta app |
| `META_APP_SECRET` | Meta app secret |
| `PUBLIC_BASE_URL` | Public API origin, e.g. `https://api-production-xxxx.up.railway.app` |
| `EVENT_INGEST_TOKEN` | `openssl rand -hex 32` |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Any OpenAI-compatible endpoint; empty = typed degradation |
| `STT_BASE_URL`, `STT_API_KEY`, `STT_MODEL` | Optional speech-to-text endpoint |
| `TTS_BASE_URL`, `TTS_API_KEY`, `TTS_MODEL` | Optional text-to-speech endpoint |

Generate the Fernet key once and keep it stable:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### `web`

| Variable | Value |
| --- | --- |
| `PORT` | `3001` |
| `NEXT_PUBLIC_SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase anon key |
| `NEXT_PUBLIC_API_BASE_URL` | Leave empty — same-origin proxy |
| `API_INTERNAL_URL` | `http://api.railway.internal:3000` (private networking), or `http://${{api.RAILWAY_PRIVATE_DOMAIN}}:3000` to derive it from the service name |

`NEXT_PUBLIC_*` values and `API_INTERNAL_URL` are inlined by `next build`.
Railway exposes service variables to Docker builds as build arguments (the web
Dockerfile declares the matching `ARG`s), but they must exist **before the
first deploy**. After changing any of them, redeploy with a rebuild — restarting
the service alone keeps the old bundle.

## 4. Apply the database migrations

The API does not run migrations at startup. Apply every file in `migrations/`
in order, once, on a fresh database:

```bash
DATABASE_URL="postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require"
for f in migrations/*.sql; do
  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$f" || break
done
```

Or, with the [Railway CLI](https://docs.railway.com/cli) linked to the project:

```bash
railway link
railway run --service api bash -c 'for f in migrations/*.sql; do psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$f" || break; done'
```

If you use Supabase Cloud, paste every `migrations/*.sql` file into the
Supabase SQL editor in numeric order (`0001_init.sql` first; later files add
the usage-alert, webchat, MCP, model-config and voice-AI schema).

## 5. Public networking and the Meta webhook

1. `api` → Settings → Networking → **Generate Domain**. The target port must
   be `3000`.
2. `web` → Settings → Networking → **Generate Domain**. The target port must
   be `3001`.
3. Set `PUBLIC_BASE_URL` to the API domain and redeploy the API.
4. In the dashboard open `/setup` → **Connect your Meta Business portfolio**.
   The wizard prints:
   `https://<api-domain>/api/meta/webhook`
5. Paste that URL and the verify token (`META_WEBHOOK_VERIFY_TOKEN`) into the
   Meta app, subscribe to the `messages` field, and make sure `META_APP_SECRET`
   matches the Meta app secret.

Meta requires public **HTTPS**. Railway provides TLS automatically for
generated domains and custom domains.

## 6. Private networking

The dashboard proxies `/api`, `/control`, `/healthz` and `/offer` to
`API_INTERNAL_URL` over Railway's private network, so the browser never talks
to the API directly. That requires:

- both services in the same Railway project/environment;
- the API service named `api` (or adjust the hostname in `API_INTERNAL_URL`);
- the API listening on port `3000` (`PORT=3000`);
- `API_INTERNAL_URL` set before the first web build.

Railway's private DNS name follows the pattern
`<service-name>.railway.internal`. If you rename the API service, update
`API_INTERNAL_URL` and rebuild the dashboard.

## 7. Deploy button

Railway buttons point at a published **template**, not directly at a
repository. To publish one:

1. Build the project once with the two services and variables above.
2. Project → **Settings → Template → Create Template**, add a description and
   the variable prompts (mark secrets as required, leave `DATABASE_URL` and
   `SUPABASE_*` empty).
3. Publish the template, then share:

```
https://railway.com/template/<your-template-id>
```

For a repository-only quickstart, use **New Project → Deploy from GitHub
repo** and follow steps 1–3 above.

## 8. Upgrades and operations

- **Upgrade**: push to the connected branch; Railway rebuilds the changed
  service according to the watch patterns.
- **Migrations**: apply new files in order with `psql` before or right after
  the API redeploy. `0016_drop_consents.sql` permanently deletes legacy
  consent tables and rows on v1.0.x installs (no archive); back up or export
  them first if needed — see
  [Upgrading from v1.0.x](README.md#upgrading-from-v10x-irreversible-consent-removal).
- **Scaling**: keep `api` at **one** replica. Automation scheduling and the
  worker are in-process; multiple replicas would double-schedule. `web` can
  scale horizontally.
- **Health checks**: Railway uses `/healthz` (API) and `/login` (web) with a
  300-second timeout; the images also declare Docker `HEALTHCHECK`s that honour
  `PORT`.
- **Logs**: service → Deployments → View Logs. API logs include request and
  automation output; web logs include Next.js server output.
- **Config as code**: Railway is migrating this format to Infrastructure as
  Code; `railway.toml` continues to work for existing services (Railway
  documents legacy support through 2027-01-01).

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Web build fails with `COPY package.json` not found | Root directory left at the repository root | Set the web service Root Directory to `/web`. |
| Dashboard shows a blank page or hydration errors | `NEXT_PUBLIC_*` variables added after the build | Set them, then redeploy with a rebuild. |
| `/api/*` requests hang | API and web are in different projects/environments, or the API service is not named `api` | Keep both services together and fix `API_INTERNAL_URL`. |
| API is unhealthy | It listens on a different port than the health check | Set `PORT=3000` and point public networking at `3000`. |
| `relation "public.profiles" does not exist` | Migrations not applied | Apply all `migrations/*.sql` files in order. |
| Login returns `401` | Supabase project uses HS256-only JWTs | Enable asymmetric JWT signing keys in Supabase, or use a project that supports them. |
| Meta webhook verification fails | Wrong callback URL or verify token | Match `PUBLIC_BASE_URL`/`META_WEBHOOK_VERIFY_TOKEN` with the Meta app and redeploy. |

## Security notes

- Store secrets as Railway service variables; never commit them.
- `ALLOW_OPEN_API=0` keeps the API fail-closed.
- Keep the service-role key on `api` only.
- Rotate `EVENT_INGEST_TOKEN` periodically and `META_TOKEN_ENCRYPTION_KEY` only
  together with re-entering the Meta System User token.
- See the main [security notes](../../README.md#security).

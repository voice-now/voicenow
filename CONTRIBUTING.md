# Contributing to Voice Now

Thanks for helping. Voice Now is an Apache-2.0, self-hostable platform, so every
change must keep the "clone → `docker compose up -d`" path working without a
vendor account.

This guide covers:

- [Development setup](#development-setup)
- [Running the app locally](#running-the-app-locally)
- [Tests, lint and type checks](#tests-lint-and-type-checks)
- [Docker and Compose changes](#docker-and-compose-changes)
- [Provider guidelines](#provider-guidelines)
- [Plugin guidelines](#plugin-guidelines)
- [Database migrations](#database-migrations)
- [Commit and pull-request checklist](#commit-and-pull-request-checklist)
- [Code of conduct](#code-of-conduct)

## Development setup

Requirements: Python 3.13+, [uv](https://docs.astral.sh/uv/), Node.js 24 (the
dashboard pins `engines.node = 24.x`), Docker with Compose v2.

```bash
git clone https://github.com/voice-now/voicenow.git
cd voicenow

uv sync --extra dev          # API + test/lint toolchain
cd web && npm ci && cd ..
```

Copy the example environment for host-side work:

```bash
cp .env.example .env
```

The Compose defaults in that file point at the container network. When you run
the API on the host instead, either start the Compose stack and uncomment
`SUPABASE_URL=http://localhost:54321`, or set `ALLOW_OPEN_API=1` to skip JWT
verification for a quick local session (never in production).

## Running the app locally

```bash
# Terminal 1 — API
uv run uvicorn src.unified_server:app --reload --port 3000

# Terminal 2 — dashboard
cd web && npm run dev          # http://localhost:3000
```

The dashboard proxies `/api` and `/control` to `http://127.0.0.1:3000` by
default; set `API_INTERNAL_URL` or `DEV_API_PORT` to point it elsewhere.

To run the full stack:

```bash
docker compose up -d                # core stack
docker compose --profile local up -d  # add Ollama, whisper, Kokoro
```

## Tests, lint and type checks

Run exactly what CI runs before opening a pull request:

```bash
uv run ruff check src/ tests/
uv run pytest -q

cd web
npm run typecheck
npm run lint
npm run build

cd ..
docker compose --profile local config -q
```

Notes:

- `pytest` is configured for `tests/` with `pythonpath = ["."]`; new tests go in
  `tests/test_<area>.py`.
- `pytest -q -n auto` (pytest-xdist is installed) speeds up the suite locally.
- Keep the repository root free of a `.env` while running the suite: the app
  loads it at import time, and tests that assert default connection settings
  would then see your local overrides. Prefer shell exports for host-side
  overrides, or move `.env` aside (`mv .env /tmp/voicenow.env`) for the test run.
  CI runs without a `.env`.
- Ruff enforces `E4`, `E7`, `E9`, `F` with a 110-column limit. Tests get a few
  relaxed rules (`E701`, `E702`, `F841`).
- Secrets and private identifiers are scanned in CI with gitleaks and
  `./scripts/check-internal-identifiers.sh`. Run both before pushing:

  ```bash
  ./scripts/check-internal-identifiers.sh
  ```

## Docker and Compose changes

- The API image is `python:3.13-slim` + `uv sync --frozen --no-dev`. Keep the
  runtime image **under 400 MB** and run it as the non-root `voicenow` user.
  Add a dependency to `pyproject.toml`/`uv.lock`, never `pip install` in the
  runtime stage.
- The dashboard image is a three-stage `node:22-alpine` build using Next.js
  `output: "standalone"`. `NEXT_PUBLIC_*` values are build args because Next.js
  inlines them.
- Compose must stay valid for both modes:

  ```bash
  docker compose config -q
  docker compose --profile local config -q
  ```
- Local AI services (`ollama`, `stt`, `tts`) always live behind
  `profiles: ["local"]` in `compose.local.yml` and must never be pulled by the
  default quickstart.
- Do not publish a port on `0.0.0.0`; bind everything to `127.0.0.1`.
- Never commit a real secret. Demo credentials in `.env.example` are public and
  allowlisted in `.gitleaks.toml`; new ones need the same treatment and a
  comment explaining that they are local-only.

## Provider guidelines

Providers are the seam for model calls (LLM, STT, TTS, realtime). The rules:

1. Implement one of the protocols in `src/providers/` — `LLMProvider`,
   `STTProvider`, `TTSProvider`, `RealtimeVoiceProvider`. The runtime check is
   structural (`@runtime_checkable` Protocol), so subclassing is optional.
2. No vendor imports in the turn path outside `src/providers/`. The rest of the
   core talks to providers through the registry and neutral types
   (`LLMRequest`, `Transcript`, `AudioClip`, `Usage`, …). Two optional
   non-turn-path exceptions exist: RAG ingestion lazily imports the `openai`
   SDK from the optional `rag` extra
   (`src/storage/parts/rag_ingest/config.py`), and flow checkpoints use
   `langgraph` / `langchain_core` (`src/flow/graph/checkpoints.py`).
3. Map failures onto the typed errors in `src/providers/base.py`
   (`ProviderNotConfigured`, `ProviderTimeout`, `ProviderRateLimited`,
   `ProviderAuthError`, `ProviderUnavailable`, `ProviderUnsupported`). Never
   leak raw vendor payloads or secrets into errors or logs.
4. Implement `capabilities()` and `close()`. Streaming methods must close their
   generators promptly; barge-in depends on it.
5. Add a contract test in `tests/test_providers_contract.py` style, using
   `httpx.MockTransport` rather than the network. `src/providers/stub.py`
   contains reference adapters that satisfy every protocol.

Full walkthrough: [`docs/providers.md`](docs/providers.md).

## Plugin guidelines

Plugins are external HTTP services; the core never imports them.

1. Describe each plugin with a `PluginManifest` (name, version, tools, auth).
   Tool names must match `^[a-z][a-z0-9_]{2,63}$`; timeouts are per tool.
2. Serve `POST {base_url}/tools/{tool_name}` and return either
   `{"ok": true, "result": …}` or `{"ok": false, "error": {"code", "message"}}`.
3. Verify the HMAC signature on **every** request:
   `hex(HMAC-SHA256(secret, f"{timestamp}.".encode() + raw_body))` with
   `X-VoiceNow-Signature` / `X-VoiceNow-Timestamp` and a ±300 s window.
4. Never rely on the core retrying a write: tool calls carry an
   `X-VoiceNow-Request-Id` and plugins should be idempotent when
   `idempotent: true`.
5. A plugin may only be reached over HTTPS on a public host. The core resolves
   DNS and rejects private/loopback/link-local/reserved addresses, and disables
   redirects. Do not add an escape hatch without a security review.
6. Failures must never break a conversation: return typed errors and let the
   core degrade to `capture_only`.

Full protocol, signing examples and a reference FastAPI server:
[`docs/plugins.md`](docs/plugins.md).

## Database migrations

`migrations/` is an ordered, append-only set. `0001_init.sql` is the baseline and
is idempotent (`IF NOT EXISTS` / `OR REPLACE` / guarded `DO` blocks); later files
(`0002`–`0015`) are idempotent as well where they run outside the ledger and
must apply cleanly on a fresh database *and* on one created by an earlier
release. `docker/db-init.sh` records each applied version and checksum in
`public.schema_migrations` so re-runs skip it.

- Never edit a migration that has shipped. Add the next number instead, and keep
  it re-runnable.
- Add table and policy shape for a new install to the baseline only while the
  baseline has not shipped; the release is tagged from the tip of `main`.
- Guard Supabase-owned objects (`auth.users`, `storage.buckets`) with
  `to_regclass(...)` checks; the baseline must also run on plain Postgres with
  the pgvector extension.
- Grant `service_role` full access and tenant roles only what RLS permits, then
  enable RLS on every tenant-scoped table.
- Validate with a real database before opening a PR:

  ```bash
  docker compose up -d db db-roles auth
  docker compose run --rm db-init
  docker compose run --rm db-init   # second run must also succeed
  ```

## Commit and pull-request checklist

- Keep commits focused and write imperative messages, e.g.
  `feat: add Kokoro TTS adapter`, `docs: explain plugin signing`.
- Run all gates above; a PR should not need a CI round-trip to find lint or
  type errors.
- Update docs when you change a public interface, environment variable or
  default port.
- Include a short "how to verify" section in the PR description (commands and
  expected output).
- Do not reference internal repositories, private hosts or customer data in
  code, tests, docs or commit messages. `./scripts/check-internal-identifiers.sh`
  enforces this.

## Reporting a vulnerability

Do not open a public issue for a vulnerability — follow
[`SECURITY.md`](SECURITY.md).

## Code of conduct

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md), version 2.1.
Be respectful in issues, pull requests and discussions. Report unacceptable
behavior to the maintainers at `support@voicenow.id` with the subject prefix
`[conduct]`; reports are handled privately.

By contributing you agree that your work is licensed under Apache-2.0.

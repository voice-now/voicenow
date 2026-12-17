# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
the project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Entries describe what is **in the tree**, not what is planned; a version is only
listed once its work is merged.

## [Unreleased]

### Added

- Optional in-app AI model setup on first run (`/start/model`): the owner picks a
  server-defined destination, names the model and, when required, pastes a key
  that is stored as Fernet ciphertext. Readiness is a real `/models` catalog
  read, not an inference test, and the operator env, the saved row and the
  bundled Compose default have one documented precedence
  ([`docs/setup/model-setup.md`](docs/setup/model-setup.md)). The old
  `/start/preview` and `/start/voice` URLs redirect so in-flight signups resume.
- Encrypted multi-role Voice AI credentials (`voice_note`, `voice_call`):
  `migrations/0013_voice_ai_configs.sql` stores only Fernet ciphertext, and
  `GET /api/model/voice/status` / `POST /api/model/voice/save` expose
  server-defined presets, masked key hints and the honest media-bridge blocker
  (`transport_ready: false`) without ever returning a URL or a key.

### Changed

- Consent step and `.env.example` describe the shipped product: what stays on
  the operator's server, what is stored in which table, that nothing leaves the
  box by default, and what the operator owns. The previous text promised a
  managed-service trial and retention windows this build does not implement.
- New operator page [`docs/setup/privacy-and-data.md`](docs/setup/privacy-and-data.md)
  lists the data locations, the outbound calls and the deletion paths that
  exist, including the parts that still need manual SQL.

## [v1.0.0] — pending release date

First public release: the app-only, self-hosted build.

### Added

- Self-hosted stack: one `docker compose up` brings up Postgres 15 with pgvector,
  GoTrue, PostgREST, Kong, the FastAPI API and the Next.js dashboard, with an
  optional `--profile local` offline AI profile (Ollama, faster-whisper,
  Kokoro).
- Built-in first-party web chat channel (console at `/console`, embeddable
  widget, `migrations/0005_webchat_channel.sql`), so an install can exercise the
  inbox and agent loop without a Meta account.
- WhatsApp voice notes: STT → agent turn → TTS reply pipeline with a typed
  degraded path (`unsupported_media` handoff to the Human Inbox) when speech
  is not configured. Transcripts are used for the turn and are not persisted
  or displayed in the inbox in this release.
- Bring-your-own Meta app onboarding: guided wizard for App ID, WABA ID, Phone
  Number ID and System User token, with the token encrypted at rest (Fernet) and
  a webhook verification step. No Meta Tech Provider review required.
- Neutral provider seam for LLM, STT, TTS and realtime voice, with
  OpenAI-compatible, faster-whisper and Kokoro adapters, deterministic stubs for
  tests, and Qwen realtime + Qwen TTS adapters matching the WhatsApp
  orchestrator paths.
- Plugin contract and client: typed manifest, HMAC-SHA256 request signing, SSRF
  guard, clock-skew window, registry and a `capture_only` fail-safe. Wiring a
  plugin into an agent loop is a deliberate integration step in this release;
  no third-party plugin is registered by default.
- Versioned prompts with a golden-output lock, plus an English-first prompt layer
  (Indonesian available through `locale="id"`).
- Deployment templates for Coolify, Railway and Render, a repeatable
  `scripts/smoke-compose.py` stack check, and CI for ruff/pytest/web build,
  Docker and gitleaks.
- `SECURITY.md`, this changelog and `CODE_OF_CONDUCT.md`; the README now states
  what the project is, how to run it and where the docs live.

### Changed

- **App-only repository.** The marketing site — landing, `/booking`,
  `/use-case`, `/language`, `/support`, `/security`, `/privacy`, `/terms` — is
  no longer served from this codebase. `/` is a server-side redirect to `/login`
  (signed-in visitors continue to their dashboard through the reverse auth
  gate), and the privacy policy and terms live on the project site.
- **De-commercialized.** No plans, tiers, credits, quotas, trials or checkout
  remain in the product surface, the database or the wire contract. Usage
  limits are expressed as deployment limits, not paid tiers, and a test guard
  (`tests/test_oss_copy_guard.py`) plus `scripts/check-internal-identifiers.sh`
  fail the build if commercial copy returns.
- **Neutral wire names.** `credit_alerts` is now `usage_alerts` and the inbox
  handoff reason `ai_paused_quota` is now `ai_paused_usage_limit` (migration
  `0004`); the rename is idempotent and keeps one release of compatibility in
  both directions (an updatable view for the old table name, and a normalizer
  that accepts both handoff spellings on read).
- Robots, sitemap and llms.txt no longer advertise pages that do not exist: the
  app-only origin is closed to crawlers and the stale sitemap was removed.
- Dashboard moved to the Next.js App Router with shadcn/ui, and the dashboard,
  inbox and setup screens are English-first with Indonesian available.

### Removed

- Marketing components that only served the deleted pages, and the
  `/languages` → `/language` redirects that pointed at them.

### Not included in this release

- Messenger, Instagram and TikTok channel adapters: they are present but
  disabled. WhatsApp is the only active third-party channel in this release
  (alongside the built-in web chat).
- Live voice calls: realtime adapters and the Calling API flag exist, but no
  live call transport is implemented.
- SIP/PBX telephony.
- Voice-note transcript persistence, inbox turn traces and a consent-evidence
  drawer. Consent notice, status and revocation are available through the
  Settings consent card and Inbox consent dialog.

[Unreleased]: https://github.com/voice-now/voicenow/compare/v1.0.0...HEAD
[v1.0.0]: https://github.com/voice-now/voicenow/releases/tag/v1.0.0

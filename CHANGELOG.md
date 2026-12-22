# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
the project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Entries describe what is **in the tree**, not what is planned; a version is only
listed once its work is merged.

> **Public release status:** `voice-now/voicenow` is public. Tag `v1.0.0` and
> GitHub Release `v1.0.0` were published on 2026-12-16 at commit `2f119ca`.
> Tag `v1.0.1` (`3e26527`, tag dated 2026-12-17) and its GitHub Release are also
> published; `v1.0.1` shipped the copy, documentation and commercial-cleanup
> corrections over `v1.0.0`. Tag `v1.0.2` (`0b85975`, tag dated 2026-12-22) and
> its GitHub Release are published; `v1.0.2` removes the WhatsApp/AI Inbox
> consent feature, documents the irreversible `0016_drop_consents.sql` upgrade
> path, fixes the intermittent first-owner signup claim race, ships the three
> live-E2E webhook fixes and the `/console` 390px overflow fix. The `v1.0.3`
> candidate listed below is in the tree ready for release review and has
> **not** been tagged or published yet; it accepts Meta access tokens that
> start with `EA` followed by an uppercase letter (such as `EAA` and `EAG`)
> and redacts all `EA[A-Z]` tokens from provider errors and logs.

## [v1.0.3] — candidate, pending release review

### Fixed

- Meta access token validation now accepts any token starting with `EA`
  followed by an uppercase ASCII letter, including legacy `EAA…` and modern
  `EAG…` tokens. Tokens must be over 100 characters and contain only letters,
  digits, `_` or `-`; 32-character app secrets or verify tokens, non-`EA`
  values, short values and values with whitespace are still rejected. Backend
  setup validation and the onboarding/token-link forms share the same rule and
  honest error copy in English and Indonesian.
- Provider error and log redaction now masks all `EA[A-Z]` Meta tokens (such as
  `EAA…`, `EAG…` and `EAZ…`) instead of only `EAA…`, so modern tokens cannot
  leak into `inbox_messages.provider_error` or logs. Short English words such
  as `EARTH`, `EAGER` and `EASY` are left intact.

## [v1.0.2] — 2026-12-22

Published at commit `0b85975` on 2026-12-22. It shipped the consent removal,
the first-owner signup claim race fix, the three live-E2E webhook fixes
(verify-token log redaction, persisted status `provider_error`, and Booking
receipt gating) plus the `/console` 390px overflow fix.

### Removed

- Removed the WhatsApp/AI Inbox consent feature from the self-hosted
  open-source core: no consent dialog or onboarding step, no consent gate on
  publish, AI Inbox activation or channel connect, no consent API routes or
  WhatsApp/AI Inbox consent records, and no consent tables, functions or
  journal. `migrations/0016_drop_consents.sql` idempotently drops the legacy
  consent objects and redefines the publish RPCs for existing databases. The
  operator is responsible for any lawful notices and consent required in their
  jurisdiction; separate features that keep their own consent-like data
  (broadcast contact-permission fields in `public.broadcast_drafts`, and the
  optional internal demo transcript capture tables) are documented in
  [`docs/setup/privacy-and-data.md`](docs/setup/privacy-and-data.md).
- **Upgrade note (irreversible data removal):** on an existing v1.0.x install,
  `0016_drop_consents.sql` permanently deletes `public.consents`,
  `public.ai_inbox_consent_evidence` and `public.ai_inbox_consent_revocations`
  together with all their rows; no copy or archive is kept by default. Back up
  or export them before upgrading if you need those records, for example
  `docker compose exec -T db pg_dump -U postgres -d postgres -Fc >
  voicenow-pre-0016.dump` or `pg_dump ... -t public.consents -t
  public.ai_inbox_consent_evidence -t public.ai_inbox_consent_revocations >
  voicenow-consent-rows.sql`. `docker/db-init.sh` prints a preflight warning
  before applying `0016` when those tables still exist; see
  [`README.md`](README.md) and [`docs/deploy/README.md`](docs/deploy/README.md).

### Changed

- Release status and upgrade documentation now distinguish the published
  `v1.0.0` (`2f119ca`) and `v1.0.1` (`3e26527`) releases from the published
  `v1.0.2` (`0b85975`) release, and scope the no-consent wording to the
  WhatsApp/AI Inbox consent feature while documenting broadcast draft
  contact-permission fields and the optional demo transcript capture in
  [`docs/setup/privacy-and-data.md`](docs/setup/privacy-and-data.md).
- `docker/db-init.sh` logs the rewritten legacy migration checksums and the
  orphan `0003` ledger row, fails closed on unknown drift, and accepts/re-writes
  legacy `v1.0.0`/`v1.0.1` policy activation state files in the current format
  instead of silently downgrading `/api/policy` to `candidate`.

### Fixed

- First-owner signup race: `POST /api/install/claim` now re-reads committed
  membership after a concurrent claim conflict, so a duplicate claim from the
  owner who just won returns `200` with that tenant instead of `403
  install_claimed`; a different second account still receives `403
  install_claimed`. The dashboard also single-flights the install claim across
  the signup handler, auth callback and reverse auth gate and re-checks
  membership before signing anyone out, so fresh first-run signup lands on
  `/start` without a console 403 or a logout. Targeted backend pytest,
  frontend Node test and headless browser regression cover the concurrent
  first-owner case, duplicate own-claim idempotency and second-user rejection.
- Webhook verify-token logging: uvicorn access logs now redact every
  verify-token query spelling (`hub.verify_token`, `hub_verify_token`,
  `verify_token`, URL-encoded and mixed-case variants, including repeated
  occurrences) so handshake tokens never reach container logs.
- Failed Meta status webhooks now persist a bounded, sanitized summary from
  `errors[]` (for example `131031: Business Account locked`) into
  `inbox_messages.provider_error`, and `/inbox` exposes it on the failed message.
- Meta status webhooks skip the optional Booking receipt update unless Booking
  is configured or enabled, removing `Booking receipt unavailable` warning
  noise from standard OSS installs while keeping real Booking failures visible.
- Console mobile layout: the two `/console` grid sections now set `min-w-0`,
  so a failed webchat error cannot overflow the 390px viewport.

## [v1.0.1] — 2026-12-17

Published at commit `3e26527`: copy, documentation and commercial-cleanup
corrections over `v1.0.0`.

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

- `.env.example` describes the shipped product: what stays on the operator's
  server, what is stored in which table, that nothing leaves the box by
  default, and what the operator owns. The previous text promised a
  managed-service trial and retention windows this build does not implement.
- New operator page [`docs/setup/privacy-and-data.md`](docs/setup/privacy-and-data.md)
  lists the data locations, the outbound calls and the deletion paths that
  exist, including the parts that still need manual SQL.

### Fixed

- Removed residual plan/trial/credit/billing/invoice copy from the active web
  UI and bundled dictionaries (`common`, `help`, `account`, `activity`, shared
  `en`/`id`); deleted unused `invoice` and `admin` dictionaries, dead admin
  editor components, the unused invoice helper, and plan helpers / dead plan
  metadata in `agent-features.ts` / `elevenagents-api.ts`. Retired the legacy
  `/onboarding` wizard route to a redirect to `/start`, removed its test-call
  step and unmounted the demo call provider/widget from the app and auth
  layouts.
- Corrected Help FAQ and account-deletion copy to match the shipped build:
  agents hand off conversations to the Human Inbox and staff can take over or
  return them to AI; Delete account records an audit entry only and deletion is
  manual by an operator; Settings section labels are **Privacy & security** and
  **Agents & API**. Replaced stale managed-service labels in dashboard, chat
  and onboarding copy ("My Agent", "Service suspended", "contact support",
  "Integrations") with self-hosted wording.
- Narrowed README/launch claims to the shipped behavior: `unsupported_media`
  only for unconfigured STT (`ai_stt_failed` on a failed STT call, text reply
  when TTS is unavailable), `capture_only` returns a fallback for the integration to capture, optional RAG
  uses the `openai` extra while the LLM/STT/TTS turn path is HTTP-only, disk and
  Docker requirements are estimates, and Qwen realtime support is adapter-only.
- Prepared the unpublished launch-pack corrections: public release status and
  owner-decision checklist, 90-second demo script plus extended cut, corrected
  Draft A/B release notes and social drafts (including Indonesian community
  copy), deploy-doc migration steps for all `0001`–`0015` files, model-provider
  URL unverified note, English `web/public/conversations/README.md`, and
  repository-hosted `$id` URLs for the shared JSON schemas. Documented the
  12-vulnerability `npm audit` result and remote GitHub metadata decisions as
  owner actions; no packages were upgraded and no remote settings changed.
- Pruned the remaining plan/trial funnel metadata from browser analytics
  (`trial_start_clicked`, `plan_intent`, old plan names) and stale tier
  navigation regexes from the SSE hook; deleted the dead demo call provider and
  unused legacy onboarding `step-*` components. Corrected Help and onboarding
  disconnect guidance to the WhatsApp status card on the Dashboard or
  `/integrations`, and aligned Meta signup channel-management labels with
  Settings → Channels. Updated launch notes with the owner's decision to keep
  `v1.0.0` at `2f119ca` and publish `v1.0.1` after merge/QA approval, complete
  Draft A stale-snapshot disclosure, and an accurate no-backend-change Draft B.

## [v1.0.0] — 2026-12-16

First public release: the app-only, self-hosted build.

### Added

- Self-hosted stack: one `docker compose up` brings up Postgres 15 with pgvector,
  GoTrue, PostgREST, Kong, the FastAPI API and the Next.js dashboard, with an
  optional `--profile local` offline AI profile (Ollama, faster-whisper,
  Kokoro).
- Built-in first-party web chat channel (console at `/console`, embeddable
  widget, `migrations/0005_webchat_channel.sql`), so an install can exercise the
  inbox and agent loop without a Meta account.
- WhatsApp voice notes: STT → agent turn → TTS reply pipeline with typed
  degradation. Unconfigured STT routes audio to the Human Inbox
  (`unsupported_media`); a failed STT call hands off with `ai_stt_failed`; a
  missing or failed TTS falls back to a text reply. Transcripts are used for the
  turn and are not persisted or displayed in the inbox in this release.
- Bring-your-own Meta app onboarding: guided wizard for App ID, WABA ID, Phone
  Number ID and System User token, with the token encrypted at rest (Fernet) and
  a webhook verification step. No Meta Tech Provider review required.
- Neutral provider seam for LLM, STT, TTS and realtime voice, with
  OpenAI-compatible, faster-whisper and Kokoro adapters, deterministic stubs for
  tests, and Qwen realtime + Qwen TTS adapters matching the WhatsApp
  orchestrator paths. Realtime support is adapter-only; live calls are not
  implemented.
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
- **De-commercialized wire names.** `credit_alerts` is now `usage_alerts` and
  the inbox handoff reason `ai_paused_quota` is now `ai_paused_usage_limit`
  (migration `0004`); the rename is idempotent and keeps one release of
  compatibility in both directions (an updatable view for the old table name,
  and a normalizer that accepts both handoff spellings on read). Usage limits
  are deployment limits, not paid tiers, and a test guard
  (`tests/test_oss_copy_guard.py`) plus `scripts/check-internal-identifiers.sh`
  fail the build if banned commercial plan/trial/signup copy returns under
  `src/`. Residual plan/trial/billing UI strings that remained in the web
  bundle at tag `v1.0.0` are removed in the follow-up published in v1.0.1, not
  in tag `v1.0.0`.
- Robots, sitemap and llms.txt no longer advertise pages that do not exist: the
  app-only origin is closed to crawlers and the stale sitemap was removed.
- Dashboard moved to the Next.js App Router with shadcn/ui, and the dashboard,
  inbox and setup screens are English-first with Indonesian available.

### Removed

- The deleted marketing pages and `/languages` → `/language` redirects that
  pointed at them. Shared presentation components still used by active app
  screens (call orb/transcript visuals and the prelaunch notice) remain; unused
  demo call-widget files were removed in the follow-up published in v1.0.1.

### Not included in this release

- Messenger, Instagram and TikTok channel adapters: they are present but
  disabled. WhatsApp is the only active third-party channel in this release
  (alongside the built-in web chat).
- Live voice calls: realtime adapters and the Calling API flag exist, but no
  live call transport is implemented.
- SIP/PBX telephony.
- Voice-note transcript persistence, inbox turn traces and a consent-evidence
  drawer. The `v1.0.0` snapshot still includes the legacy WhatsApp/AI Inbox
  consent notice, status and revocation UI; that consent feature is removed in
  `v1.0.2` (see `[v1.0.2]`).

[v1.0.3]: https://github.com/voice-now/voicenow/compare/v1.0.2...HEAD
[v1.0.2]: https://github.com/voice-now/voicenow/compare/v1.0.1...v1.0.2
[v1.0.1]: https://github.com/voice-now/voicenow/releases/tag/v1.0.1
[v1.0.0]: https://github.com/voice-now/voicenow/releases/tag/v1.0.0

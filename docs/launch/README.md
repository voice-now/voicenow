# Voice Now v1.0 launch pack

Prepared for owner approval. This pack contains the corrected checklist, the
90-second demo script (plus an optional 2:30–3:00 cut), and release/social copy
reconciled against the shipped v1.0.0 tree and the unpublished candidate fixes.

> **Public state, verified by Wave 2 QA against `origin` and the GitHub API:**
>
> - `voice-now/voicenow` is **public**.
> - Annotated tag `v1.0.0` (object `8456af7f…`) already exists **on origin** at
>   commit `2f119ca`. Remote `origin/main` is also `2f119ca`.
> - **GitHub Release `v1.0.0` is already published** (not draft, not prerelease,
>   marked Latest, no assets) on 2026-12-16T02:47:47Z.
> - Its published body is an older note containing **stale internal QA wording**
>   and does not match this pack. The owner has chosen to keep `v1.0.0` at
>   `2f119ca` and publish `v1.0.1` after patch approval; optionally the existing
>   `v1.0.0` body can also be replaced with accurate Draft A copy.
> - Candidate work after `2f119ca` — `c63125b`, `bbbe13c`, plus this follow-up
>   rework — is **unpublished** and is not part of tag/release `v1.0.0`.
> - The preparer did **not** edit the GitHub release, move/push tags, push
>   commits, post, or publish anything. CI on `2f119ca` is green; candidate
>   commits are verified locally only.
>
> **Stop gates:** no tag move, force-push, release edit, public post, deploy or
> publish without explicit owner approval. Do not move the existing `v1.0.0`
> tag silently.
>
> Known repository URLs are filled into the drafts. Remaining placeholders are
> owner-supplied links/dates only (`<video-url>`, `<demo-url>`, `<release-date>`).

## 0. Owner decisions and remaining owner actions

1. **Release path (owner decision: keep `v1.0.0` at `2f119ca`; publish `v1.0.1` after patch).**
   - Do **not** move, re-tag or force-push `v1.0.0`; keep it published at
     `2f119ca`.
   - Merge and QA-approve the candidate patch, then the owner pushes/tags and
     publishes `v1.0.1` with **Draft B** in
     [release-posts.md](release-posts.md). Do not create any tag or publish
     from this task.
   - Optionally replace the existing `v1.0.0` release body with **Draft A**
     (without moving the tag) so the published `2f119ca` snapshot is accurately
     described.
   - The `2f119ca` tag snapshot keeps stale copy/links: residual
     plan/trial/billing UI strings and legacy `/onboarding`, old Help FAQ
     contradiction, old Delete-account 30-day/billing promise, Indonesian
     `web/public/conversations/README.md` broken link, and 404 schema `$id`
     URLs. The candidate patch fixes them and ships in `v1.0.1`.
2. **Approve and merge the candidate fixes** (`c63125b` + `bbbe13c` + this
   follow-up patch): public-state truthfulness, stale commercial/billing/trial
   copy and plan/trial analytics metadata removal, dead legacy demo/onboarding
   source removal, legacy `/onboarding` retirement, Help FAQ/handoff,
   disconnect-location and account-deletion copy corrections, Settings label
   paths, narrowed README/launch claims, English public conversations README,
   shared schema `$id` URLs, and deploy migration instructions.
3. **Dependency audit (owner decision; no package versions changed):** `npm
   audit` remains at **12 vulnerabilities** (10 moderate, 1 high `dompurify` via
   `posthog-js`, 1 critical `cross-spawn` in the eslint toolchain);
   production-only (`--omit=dev`) reports **2** (1 high `dompurify`, 1 moderate
   `semver`). Decide whether to upgrade/lock or document triage before
   publishing/merging.
4. **Remote GitHub metadata (not changed here):**
   - Current topics are `ai-agents, fast-api, nextjs, omnichannel, open-source,
     self-hosted, voice-agent, whatsapp`; the checklist suggests adding
     `supabase` and tuning to `whatsapp`, `ai-agent`, `self-hosted`,
     `open-source`, `voice`, `supabase`, `fastapi`, `nextjs`.
   - Repository homepage URL is empty.
   - Social preview image (1280×640) could not be verified from QA.
   - Discussions are disabled; no pinned **"v1.0 feedback + roadmap"** issue
     exists (issue #1 is a closed docs issue). Labels suggested by the checklist
     already exist.
   - Local annotated tag message is `VoiceNow v1.0.0 — OSS release hardening`,
     which differs from the launch title; no action because the owner chose to
     keep `v1.0.0` at `2f119ca` (reconcile only if the owner ever re-tags).
5. **Launch assets and posting:** supply `<video-url>`, `<demo-url>` and
   `<release-date>` if used, record the 90-second demo from a clean
   environment, capture real UI screenshots (never mock a transcript or
   turn-trace panel), and verify no social posts were already made. QA found
   **0** HN stories for the repo via Algolia; Reddit/Product Hunt absence was
   unverified (HTTP 403 to automated checks) — confirm before posting.
6. **Real-world verification not exercised by QA:** clean-machine
   `docker compose --profile local up -d` end-to-end voice note, live Meta
   Graph **Verify connection** with a throwaway app/WABA/token, Render/Railway/
   Coolify deploys, and model provider endpoints listed in
   `docs/setup/model-setup.md` (plain unauthenticated GETs return 4xx; confirm
   with real credentials).
7. **Product/owner decisions not implemented:** automatic deletion (deletion is
   manual by an operator per `docs/setup/privacy-and-data.md`), live voice
   calls (not implemented), wiring plugins into the agent loop (contract only),
   and any new billing features (intentionally absent from this OSS app).

## Assets

| Asset | File | Status |
| --- | --- | --- |
| Launch checklist & distribution plan | this file | Updated for public release state |
| 90-second demo video script + extended 2:30–3:00 cut | [demo-video-script.md](demo-video-script.md) | Ready to record |
| Release notes (optional Draft A `v1.0.0` body / planned Draft B `v1.0.1` patch), Show HN, Reddit, Product Hunt, Indonesian and builder communities | [release-posts.md](release-posts.md) | Corrected drafts |
| Changelog | [`CHANGELOG.md`](../../CHANGELOG.md) | `v1.0.0` published 2026-12-16; candidate fixes under `[Unreleased]` |
| Self-hosting guide | [docs/deploy/README.md](../deploy/README.md) | Migration steps corrected (all `0001`–`0015`) |
| Platform guides | [Coolify](../deploy/coolify.md) · [Railway](../deploy/railway.md) · [Render](../deploy/render.md) | Updated |

## 1. Pre-push gates

Run these from the repository root; every command must pass before any
candidate commit is merged/published:

```bash
# Python quality gates (same commands CI runs)
uv sync --frozen --extra dev
uv run ruff check src/ tests/
uv run pytest -q

# Dashboard gates
npm --prefix web run typecheck
npm --prefix web run lint
npm --prefix web run build
node --test web/tests/*.test.mjs

# Compose templates
docker compose --env-file .env.example config -q
docker compose --env-file .env.example --profile local config -q
docker compose -f deploy/coolify/docker-compose.yml --env-file .env.example config -q

# Internal identifiers and secrets
./scripts/check-internal-identifiers.sh
gitleaks dir . --no-banner --redact      # when gitleaks is installed
```

Then check the public surface by hand:

- [ ] No internal repository names, developer paths, tunnel hostnames or
      provider account IDs anywhere in the tree.
- [ ] No real customer data, phone numbers, tokens or screenshots with secrets.
- [ ] Every remaining placeholder is an intentional owner-supplied link or
      date. Placeholders are only allowed in documentation; this command must
      return zero matches outside docs:

      ```bash
      rg -n '<video-url>|<demo-url>|<release-date>|<your-org>' . \
        --glob '!README.md' --glob '!docs/**' --glob '!.git/**'
      ```
- [ ] `LICENSE` is Apache-2.0 and every new file is English-first. (The
      Indonesian community drafts in `release-posts.md` are target-language
      launch copy, not product documentation.)
- [ ] `README.md` and `docs/` links resolve (the deploy test suite checks
      relative Markdown links).
- [ ] The Deploy to Render Blueprint URL points at the final repository. There
      is no hosted Railway template in this release; Railway ships
      config-as-code (`railway.toml` + `deploy/railway/`).
- [ ] No stale plan/trial/credit/billing/invoice copy or plan/trial funnel
      metadata remains in the built dashboard chunks (`rg` over
      `web/.next/static/chunks` and `web/.next/server` for the QA phrases,
      `trial_start_clicked`, `plan_intent` and the old plan array).

## 2. Repository readiness

- [ ] Repository is public (done; created 2026-12-07).
- [ ] Topics, description and homepage reviewed by owner (current topics are
      listed in §0; homepage is empty).
- [ ] Social preview image (1280×640) uploaded in Settings → General.
- [ ] Default branch is `main`; owner merges the approved candidate commits
      and keeps `v1.0.0` at `2f119ca`, then publishes `v1.0.1` after patch QA.
- [ ] `CONTRIBUTING.md` and `docs/` render correctly on GitHub (no broken
      relative links).
- [ ] Issues enabled; labels `bug`, `enhancement`, `documentation`,
      `good first issue`, `help wanted` already exist (verify extras).
- [ ] Discussions enabled (optional) for "show your setup" threads.
- [ ] Pin an issue titled **"v1.0 feedback + roadmap"** (not yet present).
- [ ] Confirm CI is green on the final merged commit (ruff, pytest, web build,
      Docker, gitleaks).

## 3. GitHub release (already published — owner action only)

The existing public release `v1.0.0` is at
`https://github.com/voice-now/voicenow/releases/tag/v1.0.0` on tag commit
`2f119ca`. **Owner decision: keep `v1.0.0` at `2f119ca`; publish `v1.0.1`
after merge/QA approval.** Do not create another `v1.0.0` tag, push a moved tag,
delete the release, or tag/publish `v1.0.1` from this task.

1. Owner merges the QA-approved candidate patch to `main`, then runs final CI.
2. After merge/QA approval, owner creates and pushes tag `v1.0.1` and publishes
   a new release with **Draft B** from [release-posts.md](release-posts.md).
   Keep `v1.0.0` published (do not delete or move it).
3. Optionally edit the existing `v1.0.0` release body to **Draft A** (keep tag
   `2f119ca`) so it accurately discloses its stale snapshot.
4. Attach the demo video (mp4, 1080p) or link the hosted version, and fill
   `<video-url>` / `<demo-url>` in the social drafts before posting.
5. Tick **Set as the latest release** when publishing `v1.0.1`; `v1.0.0` stays
   published as the historical release.
6. `CHANGELOG.md` dates `v1.0.0` to `2026-12-16` and records candidate fixes
   under `[Unreleased]`. When `v1.0.1` is released, move those entries to the
   new version heading with the release date; do not paste marketing copy from
   `release-posts.md` into it.

## 4. Demo recording checklist

Record from a clean environment, not a workstation full of internal projects.
Follow the 90-second script in [demo-video-script.md](demo-video-script.md);
keep the extended 2:30–3:00 cut optional.

**Setup**

- [ ] Fresh clone at the release commit, or a fresh machine/VM.
- [ ] `cp .env.example .env && docker compose --profile local up -d` completes
      and the local models are warmed before recording. Pre-pull images and
      `llama3.2` so the quickstart shot does not wait on downloads.
- [ ] Demo data seeded: one tenant, a short FAQ knowledge base, one WhatsApp
      test binding, and one voice note ready to send. Keep all names, numbers
      and tokens fictional.
- [ ] Browser profile at 100% zoom, no extensions, no bookmarks bar, no
      password manager popups.
- [ ] Terminal at 16–18 pt monospace, dark theme, prompt without usernames or
      machine paths.
- [ ] Notifications off; no real phone numbers, names or tokens on screen.
      Blur or replace any that slip in.
- [ ] Screen resolution: record at 1920×1080 or 2560×1440, 30 or 60 fps.

**Recording**

- [ ] Follow the shot list in [demo-video-script.md](demo-video-script.md).
- [ ] Record voiceover separately (cleaner than live narration) or in one take
      if you are comfortable; keep the primary cut at 90 seconds and the
      optional long cut between 2:30 and 3:00.
- [ ] Burn in captions for social feeds; keep them inside the safe area.
- [ ] No copyrighted music. Use a licensed or royalty-free bed at low volume.
- [ ] Export H.264 MP4, AAC audio, 1080p, and a 1:1 or 9:16 vertical cutdown.
- [ ] Do not show or claim transcript persistence, turn traces, consent-evidence
      drawers, disabled channels, live calls, or live third-party plugins.

**Publishing**

- [ ] Upload to YouTube/Vimeo as **unlisted** first, review, then publish.
- [ ] Add chapters at the five beats: problem, quickstart, Meta wizard, voice
      note, plugin contract.
- [ ] Put the repo link in the description and pin a comment with the
      Quickstart command.

## 5. Distribution sequence

Times are suggestions; do not post everywhere at once.

### D-7 — private prep

- Finish code freeze, run the pre-push gates, record the demo, finalize the
  release notes.
- Ask 2–3 trusted users to deploy from a clean machine and report friction.
- Fix blockers; only documentation and copy changes after this point.

### D-1 — final checks

- Re-run every gate on the final commit.
- Verify the Render Blueprint URL with a throwaway account and follow the
  Railway config-as-code / Coolify guide once from a clean clone.
- Stage all posts with the final URL, demo link and screenshots; confirm
  `<video-url>` / `<demo-url>` are filled where used.
- Confirm licenses and asset attributions.
- Confirm no social posts already exist (HN returned 0 results; Reddit/PH
  absence was unverified due bot 403s).

### D-0 — launch day

| Time | Action |
| --- | --- |
| 00:01 PT | Product Hunt launch goes live (only if using PH). |
| 07:00 PT | Owner publishes patch `v1.0.1` (Draft B), optionally also replacing the `v1.0.0` body with Draft A. |
| 07:30 PT | Publish the demo video (90-second primary cut). |
| 08:00 PT | Post **Show HN** (see the draft) and stay in the thread. |
| 10:00 PT | Post to r/selfhosted. |
| 12:00 PT | Post to r/LocalLLaMA (angle: offline voice stack). |
| 14:00 PT | Post to r/AI_Agents (angle: plugin contract architecture). |
| 16:00 PT | Post in Indonesian developer/self-hosting communities and Indonesian UMKM/WhatsApp business communities (Bahasa Indonesia drafts). |
| 18:00 PT | Post in n8n / Make / AI-agency communities where rules allow. |

Rules that protect the launch:

- **Show HN** must use the `Show HN:` prefix, link the repository or demo, and
  include a maker comment that explains what was built and why. Do not ask for
  upvotes and do not coordinate voting.
- **Reddit**: read each subreddit's self-promotion rules first. Disclose that
  you are the maintainer, post one tailored text post per subreddit (not the
  same copy), and answer questions rather than dropping links.
- **Indonesian communities**: post in Bahasa Indonesia, follow each group's
  self-promotion rules, and do not cross-post identical text to every group.
- **Product Hunt**: schedule for 12:01 AM PT, prepare the gallery assets, and
  post the first maker comment immediately. Only use if the owner chooses PH.
- **Communities**: share in the weekly/self-promo thread when one exists; only
  post standalone if the rules allow it.

### D+1 to D+7 — follow-through

- Reply to every issue and comment within 24 hours during launch week.
- Convert repeated questions into docs and pin the best answers.
- Label `good first issue` for small fixes; keep the roadmap issue updated.
- Publish a short "what we learned from launch" update once the spike settles.
- Do not re-post the same content to the same audience; use the follow-up slots
  for tutorials ("Deploy with Coolify", "Offline voice stack", "Write a signed
  HTTP plugin").

## 6. Post-launch review

Track and record, without publishing vanity metrics:

| Metric | Where |
| --- | --- |
| Deploys from the Deploy to Render button | Render dashboard |
| Railway config-as-code deploys | Railway project analytics |
| GitHub stars / forks / traffic | Repository insights |
| Issues opened vs. closed in week 1 | GitHub issues |
| Demo video completions | Video platform analytics |
| Support threads by topic | Discussions / issues |

## Rollback plan

- Keep the previous release tagged and deployable (the already-public `v1.0.0`
  stays published).
- If a launch blocker appears, edit the release notes to add a known-issues
  note and publish a patch release; do not delete the release.
- For deployment regressions, point users at the previous tag in the pinned
  issue and link the fix.

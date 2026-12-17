# Voice Now v1.0 launch pack

Prepared for owner approval. This pack contains the checklist, the 90-second
demo video script (plus an optional 2:30–3:00 cut), and release copy reconciled
against the v1.0.0 release candidate.

> **Stop gates:** nothing here has been tagged, pushed, posted, or published by
> the preparer. Do not publish until the owner approves and the hosted
> demo/video links are final. The release candidate already has a local
> `v1.0.0` tag in this clone; confirm it points at the intended release commit
> before pushing it. Do not move the tag without the owner's decision.
>
> Known repository URLs are filled into the drafts. Remaining placeholders are
> owner-supplied links/dates only (`<video-url>`, `<demo-url>`, `<release-date>`).

## Assets

| Asset | File | Status |
| --- | --- | --- |
| Launch checklist & distribution plan | this file | Ready for owner review |
| 90-second demo video script + extended 2:30–3:00 cut | [demo-video-script.md](demo-video-script.md) | Ready to record |
| Release notes, GitHub Release draft, Show HN, Reddit, Product Hunt, Indonesian and builder communities | [release-posts.md](release-posts.md) | Drafts reconciled with the RC |
| v1.0.0 changelog | [`CHANGELOG.md`](../../CHANGELOG.md) | Prepared; add release date at publish |
| Self-hosting guide | [docs/deploy/README.md](../deploy/README.md) | Ready |
| Platform guides | [Coolify](../deploy/coolify.md) · [Railway](../deploy/railway.md) · [Render](../deploy/render.md) | Ready |

## 1. Pre-push gates

Run these from the repository root; every command must pass before the release
is published:

```bash
# Python quality gates (same commands CI runs)
uv sync --frozen --extra dev
uv run ruff check src/ tests/
uv run pytest -q

# Dashboard gates
npm --prefix web run typecheck
npm --prefix web run lint
npm --prefix web run build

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
- [ ] `README.md` links resolve (the deploy test suite checks relative links).
- [ ] The Deploy to Render Blueprint URL points at the final repository. There
      is no hosted Railway template in this release; Railway ships
      config-as-code (`railway.toml` + `deploy/railway/`).

## 2. Repository readiness

- [ ] Repository name, description and topics (`whatsapp`, `ai-agent`,
      `self-hosted`, `open-source`, `voice`, `supabase`, `fastapi`, `nextjs`).
- [ ] Social preview image (1280×640) uploaded in Settings → General.
- [ ] Default branch is `main`; the release commit is the tip of `main`.
- [ ] `CONTRIBUTING.md` and `docs/` render correctly on GitHub (no broken
      relative links).
- [ ] Issues enabled; create labels: `bug`, `enhancement`, `documentation`,
      `good first issue`, `help wanted`.
- [ ] Discussions enabled (optional) for "show your setup" threads.
- [ ] Pin an issue titled **"v1.0 feedback + roadmap"**.
- [ ] Confirm CI is green on the release commit (ruff, pytest, web build,
      Docker, gitleaks).

## 3. GitHub release

1. Confirm the existing `v1.0.0` tag points at the intended release commit,
   then push it only after owner approval:

   ```bash
   git rev-parse v1.0.0^{commit}
   git log -1 --oneline
   # If the owner decides the release commit needs a different commit,
   # stop and ask; do not silently move an existing tag.
   git push origin v1.0.0
   ```

2. Create the release from the tag. Title: `Voice Now v1.0.0 — self-hosted AI
   agents for WhatsApp`. Paste the **GitHub Release** section of
   [release-posts.md](release-posts.md) as the body.
3. Attach the demo video (mp4, 1080p) or link the hosted version, and fill
   `<video-url>` / `<demo-url>` in the social drafts before posting.
4. Tick **Set as the latest release** and pin the release.
5. `CHANGELOG.md` already contains the prepared `v1.0.0` section. Add the
   release date to that heading when the tag is published; do not paste the
   marketing copy from `release-posts.md` into it.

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

- Re-run every gate on the release commit.
- Verify the Render Blueprint URL with a throwaway account and follow the
  Railway config-as-code / Coolify guide once from a clean clone.
- Stage all posts with the final URL, demo link and screenshots; confirm
  `<video-url>` / `<demo-url>` are filled where used.
- Confirm licenses and asset attributions.

### D-0 — launch day

| Time | Action |
| --- | --- |
| 00:01 PT | Product Hunt launch goes live (only if using PH). |
| 07:00 PT | Publish the GitHub release and pin it. |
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

- Keep the previous release tagged and deployable.
- If a launch blocker appears, edit the release notes to add a known-issues
  note and publish a patch release; do not delete the release.
- For deployment regressions, point users at the previous tag in the pinned
  issue and link the fix.

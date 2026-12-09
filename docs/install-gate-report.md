# Clean-install gate fixes

Branch `fix/install-gate`, based on `refs/vn/merged17` (`03aaada`), which
already contains `f1ed447` (the gate run) and the later merges that removed the
persona step. `main` (`20a122f`) diverged earlier and does not contain those
merges, so the integration ref given in the task was used as the base.

## Commits

| Commit | Subject |
| --- | --- |
| `67a7fb7` | fix(web): learn endpoints at runtime so a port change needs no rebuild |
| `1746ab9` | test(onboarding): walk the wizard calls in order and fail on a 404 |
| `4c91e0a` | fix(settings): never print the internal MCP URL |
| `67c7ebe` | fix(meta): align the wizard with the verified Meta checklist |
| (this file) | docs: install-gate fix report |

`git diff --stat 03aaada..HEAD`:

```
 docs/install-gate-report.md                        | 184 +++++++++++++++++++++
 .env.example                                       |  24 +++-
 README.md                                          |  24 ++++
 deploy/coolify/docker-compose.yml                  |   5 +
 docker-compose.yml                                 |   7 +
 docs/setup/whatsapp-manual.md                      |  25 ++++
 src/unified_server_mcp_routes.py                   |   2 +
 tests/test_mcp_server.py                           |  23 ++++
 tests/test_meta_wizard_copy.py                     |  91 +++++++++++++
 tests/test_wizard_api_order.py                     |  33 +++++
 web/Dockerfile                                     |  13 +-
 web/app/layout.tsx                                 |   5 +
 web/components/auth/auth-gate.tsx                  |  13 +-
 web/components/integrations/guided-meta-wizard.tsx | 134 ++++++++++++-------
 web/components/marketing/call-session-provider.tsx |   3 +-
 web/components/settings/agent-tokens-panel.tsx     |  52 +++++++-
 web/lib/api.ts                                     |   7 +-
 web/lib/env.ts                                     |  27 ++--
 web/lib/mcp-endpoint.ts                            | 113 ++++++++++++++++
 web/lib/post-auth-routing.ts                       |   4 +-
 web/lib/runtime-env.server.ts                      |  30 +++++
 web/lib/runtime-env.ts                             |  98 ++++++++++++++
 web/lib/supabase.ts                                |  25 ++--
 web/next.config.js                                 |  17 ++-
 web/tests/mcp-endpoint.test.mjs                    |  90 +++++++++++++
 web/tests/runtime-env.test.mjs                     | 144 +++++++++++++++++++++
26 files changed, 1097 insertions(+), 97 deletions(-)
```

## Fix 1 — runtime endpoints

The root layout (`web/app/layout.tsx`) reads `PUBLIC_*` from the process serving
the request and injects `window.__ENV__` before hydration. `web/lib/runtime-env.ts`
resolves each value with this precedence:

1. the injected runtime value, including an explicit empty string, which means
   same-origin;
2. the `NEXT_PUBLIC_*` build-time value when the runtime key is absent;
3. the existing local default.

The Supabase client and every API helper read through those resolvers. Session
storage is pinned to the build-time project so moving to the same-origin proxy
does not sign existing users out. `web/next.config.js` now proxies `/auth/v1`
and `/rest/v1` next to the existing `/api` and `/control` rewrites, and the
Compose/Coolify templates pass `SUPABASE_INTERNAL_URL` plus the runtime
`PUBLIC_*` values. `PUBLIC_SUPABASE_URL`/`PUBLIC_API_BASE_URL` default to empty,
so the browser only talks to the dashboard origin.

Documented in `.env.example`, `README.md` and `docs/setup/whatsapp-manual.md`:
which values are public (anon key, optional URLs, `PUBLIC_BASE_URL`) and that a
published-port change needs `docker compose up -d`, not a rebuild.

Evidence:

- `web/tests/runtime-env.test.mjs`: 11 tests, runtime-wins, build-time fallback,
  explicit empty = same-origin, server `PUBLIC_*` precedence, script escaping.
- Built dashboard started on `:3999` with `PUBLIC_SUPABASE_URL=` and a runtime
  anon key; `/login` HTML contained
  `window.__ENV__={"supabaseUrl":"","supabaseAnonKey":"runtime-anon-key","apiBaseUrl":""}`.
- `/auth/v1/health` and `/rest/v1/profiles` answered 500 with a proxy log of
  `connect ECONNREFUSED 127.0.0.1:54321` (rewrites active, Supabase not running);
  `/api/install/state` logged `ECONNREFUSED 127.0.0.1:3000`.
- `docker compose --env-file .env.example config` resolves the web service to
  `PUBLIC_SUPABASE_URL: ""`, the runtime anon key, and
  `SUPABASE_INTERNAL_URL: http://kong:8000`.

## Fix 2 — onboarding dead end

Already fixed by the later merges: the wizard does not call `/api/personas`
(no `usePersonas`), `/start/voice` is only a redirect for old bookmarks, and no
wizard page links to it. `tests/test_wizard_api_order.py` already walked the
calls against the FastAPI route table; this branch adds the literal in-order
walk that stops at the first unregistered call and a guard against re-linking
the retired step.

Evidence: `14 passed` for that file; the full suite below.

## Fix 3 — agent-token MCP URL

`GET/POST /api/settings/agent-tokens` now returns `origin_configured`, so the
panel can tell a `PUBLIC_BASE_URL` URL from the internal `request.base_url`.
`web/lib/mcp-endpoint.ts` implements the required order: configured public
`PUBLIC_BASE_URL` → browser origin → placeholder plus a visible warning, and
rejects loopback/private/single-label hosts. The panel renders the full URL with
its copy button and names `PUBLIC_BASE_URL` when it is wrong. The image default
for `API_INTERNAL_URL` is now loopback, so `grep -rn "api:3000" web/ src/` is
empty.

Evidence: `web/tests/mcp-endpoint.test.mjs` (8 tests: order, internal rejection,
localhost warning, plain HTTP), `tests/test_mcp_server.py` (new
`origin_configured` assertions), `grep` exit 1 with no output.

## Fix 4 — Meta wizard copy

`PREPARE_STEPS` now follows `docs/setup/meta-app-checklist.md`: Meta app →
**App settings → Basic**; **Use cases → Connect with customers through
WhatsApp** (no separate WhatsApp menu); **WhatsApp Manager → Phone numbers**
with `CONNECTED`; token from **Step 1. Try it out** or System Users (`EAA…`,
about 200 characters; 32 characters is a secret/verify token); server values
first with `docker compose up -d` (restart does not reload `.env`); subscription
`POST /{waba_id}/subscribed_apps`; webhook callback + `messages` /
`message_template_status_update`. The Verify tab uses the same page names and
adds the subscription-is-the-real-blocker and unpublished-is-fine warnings.

Evidence: `tests/test_meta_wizard_copy.py` (5 tests: required page names and
order, required warnings, forbidden “WhatsApp product” copy, no quoted
32-character token example).

## Verification output

```
$ uvx ruff@0.16.8 check --select E9,F63,F7,F82 .
All checks passed!

$ bash scripts/check-internal-identifiers.sh
OK: no internal identifiers found.
OK: no commercial plan/trial/signup copy found in src/.

$ uv run pytest -q
1113 passed, 1 skipped in 68.94s

$ cd web && npm run typecheck   # exit 0
$ cd web && npm run lint
✖ 90 problems (0 errors, 90 warnings)   # base ref also has 90
$ cd web && npm run build       # exit 0

$ node --test tests/runtime-env.test.mjs tests/mcp-endpoint.test.mjs
19 pass, 0 fail

$ grep -rn "api:3000" web/ src/
(no output, exit 1)
```

The first baseline run of the untouched tree reported `1100 passed, 1 skipped,
4 errors`; the errors were `disk I/O error` in `tests/test_tickets_api.py`,
which hard-codes `/tmp/test-pr1-api.db`. Another worktree running the suite at
the same time deletes that shared file. The file passes alone and the final
full run is clean; the test isolation bug is reported below rather than fixed.

## Still needs a real install / browser

- `docker compose up -d` on a clean checkout: build the standalone images, then
  confirm the container runtime injection and the live `/auth/v1` + `/rest/v1`
  proxy against Kong (signup, sign-in, token refresh, password-reset link).
  Only `next start` + `curl` was possible here; Docker projects were not
  started.
- A real browser: signup after changing `SUPABASE_PORT`/`WEB_PORT` (the original
  “Failed to fetch”), and that switching to the proxy keeps an existing session.
- The Meta wizard rendered in a browser: copy order/layout, copy buttons, and
  the token guidance against the real console.
- The agent-token panel in a browser with and without `PUBLIC_BASE_URL`,
  including clipboard behaviour, and one real MCP client connecting to the
  copied URL.
- A browser click-through of `/start` (route registration was walked, not the
  UI).

## Problems found but not fixed (reported, not touched)

1. `docs/setup/whatsapp-manual.md` still says “Paste both in **Meta app dashboard
   → WhatsApp → Configuration → Webhook**”. That contradicts
   `meta-app-checklist.md` (“no WhatsApp menu”), the same contradiction Fix 4
   removed from the wizard.
2. `tests/test_tickets_api.py` hard-codes `/tmp/test-pr1-api.db`, so two
   worktrees running pytest concurrently delete each other's database and the
   suite fails with `sqlite3.OperationalError: disk I/O error`.

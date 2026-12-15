# Finish the WhatsApp setup inside the app (Graph API verify)

After the business wizard on `/setup` (also in **Settings → Channels**; the
setup sidebar on `/connect` links to it) has saved your own Meta app, three
things still have to be true before WhatsApp messages reach this install:

1. **Your app is subscribed to the WhatsApp Business Account (WABA).** Meta only
   sends webhooks to apps it lists under `subscribed_apps`.
2. **The number is usable.** It must exist on that WABA and Meta must report it
   as `CONNECTED`.
3. **Meta knows your callback URL and verify token.** Both are per business.

There are three ways to get there. They are alternatives, not steps you must do
one after another.

| Route | Who does the webhook configuration | Needs an MCP client | Works fully offline from Meta's tools |
| --- | --- | --- | --- |
| **MCP agent** | Your AI agent, through Meta's beta WhatsApp Business Tools MCP server | Yes (Claude Code/Desktop, ChatGPT, Codex) | No |
| **In-app Graph verify** (this page) | Voice Now's backend, with your stored System User token | No | Yes, one click |
| **Full manual** | You, in Meta Business Suite and WhatsApp Manager | No | Yes, by hand |

The in-app route is the default for a self-hoster: it needs no MCP client and no
extra tooling, and it shows the two values Meta asks for.

## 1. Verify connection

Open `/setup` (or **Settings → Channels**), complete the wizard's **Prepare →
Credentials** steps, save, and stay on the **Verify** tab. Press **Verify
connection**. The backend then runs
four Graph API calls with the encrypted System User token of your business — the
token never leaves the server, is sent only in an `Authorization` header, and is
never written to a log or returned to the browser:

| Call | What it proves |
| --- | --- |
| `POST /{waba_id}/subscribed_apps` | This app is subscribed, so Meta will deliver events |
| `GET /{waba_id}/subscribed_apps` | The subscription really exists (read back, not assumed) |
| `GET /{waba_id}/phone_numbers` | The number belongs to this WABA; lists display number, verified name, quality rating and status |
| `GET /{phone_number_id}?fields=display_phone_number,verified_name,quality_rating,code_verification_status` | The stored Phone Number ID resolves, with its quality and code-verification state |

Press **Re-check** at any time. The action is idempotent: subscribing again is a
no-op at Meta, nothing accumulates in this install, and the report is identical
apart from its timestamp. The panel also refreshes itself with a read-only poll
(`GET /api/integrations/meta/graph-status`) every 30 seconds while the tab is
open, so you can change something in Meta and watch it clear without resubmitting
anything.

### What the report means

The report has one block per check plus the webhook values.

| State | Shown as | Meaning |
| --- | --- | --- |
| `ok` | Subscribed / Usable | The check passed |
| `attention` | Not subscribed / Action needed | Meta answered, but the setup is incomplete (no subscription, wrong number, number not `CONNECTED`) |
| `failed` | Check failed | Meta rejected the call; the mapped message and next step are shown |
| `skipped` | Skipped | An earlier failure (expired token, Meta unreachable) made this call pointless |

Each block carries the plain-language detail from Meta and a **What to do next**
line, so a failing step never leaves you guessing.

### What Meta needs from you

The **Webhook values for Meta** block shows both values with copy buttons:

* **Callback URL** — `<your public origin>/api/meta/webhook`, computed from
  `PUBLIC_BASE_URL` when set, else the origin you opened the dashboard on.
* **Verify token** — generated per business the first time the panel opens.
  Reveal it, copy it, and paste it into Meta's webhook configuration. Rotating it
  is available in the **Set up with your AI agent (Meta MCP)** panel on `/setup`
  (or via `POST /api/integrations/meta/webhook-token/rotate`); update Meta right
  after, because the old value stops matching immediately.

Paste both in **Meta app dashboard → Webhooks** (`/apps/<APP_ID>/use_cases/customize/webhooks/`),
select the **Whatsapp Business Account** product tab, then **Verify and save**. There is no
"WhatsApp → Configuration" item in the current dashboard; the WhatsApp *use case* is where
the token lives (Step 1. Try it out). After saving, subscribe the `messages` field (and
`message_template_status_update` if you use templates) on that same tab, and make sure the
app is subscribed to the WABA (`POST /{waba_id}/subscribed_apps`) — without that step no
events are delivered at all, however correct the callback is.

Two environment values must be present on the server, and the panel says so
plainly when they are not:

| Variable | Why |
| --- | --- |
| `META_APP_SECRET` | Validates Meta's `X-Hub-Signature-256` header on every event |
| `PUBLIC_BASE_URL` | Gives Meta a public HTTPS callback instead of an internal address |

An install on `localhost` cannot receive webhooks; the panel warns about it. Put
the stack behind a public HTTPS domain (or a tunnel) and set `PUBLIC_BASE_URL`.

### Dashboard endpoints and changed ports

The browser does not keep a copy of the host ports from build time. On every
request the dashboard injects the endpoints that are true for the running
container, so changing `API_PORT`, `WEB_PORT` or `SUPABASE_PORT` in `.env` only
needs `docker compose up -d` (recreate); no image rebuild. The browser stays on
the dashboard origin and the Next.js server proxies `/api`, `/control`,
`/auth/v1` and `/rest/v1` to the internal services.

These endpoint values are **public** — every visitor can read them — and are
not secrets:

| Variable | Public? | Purpose |
| --- | --- | --- |
| `PUBLIC_SUPABASE_URL` | Public | Empty (default) uses the same-origin `/auth/v1` + `/rest/v1` proxy |
| `PUBLIC_SUPABASE_ANON_KEY` | Public | The Supabase anon key; defaults to `NEXT_PUBLIC_SUPABASE_ANON_KEY` |
| `PUBLIC_API_BASE_URL` | Public | Empty (default) uses the same-origin `/api` proxy |
| `PUBLIC_BASE_URL` | Public | The public HTTPS origin Meta must reach |
| `META_APP_SECRET` | Private | Validates the webhook signature |
| `META_TOKEN_ENCRYPTION_KEY` | Private | Encrypts the stored System User token |
| `SUPABASE_SERVICE_ROLE_KEY`, `JWT_SECRET` | Private | Server-only credentials |

After editing any of them, `docker compose up -d` is required because
`docker compose restart` keeps the environment the container already has.

## 2. Error mapping

The backend maps Meta's error envelope to one actionable message. The token,
`appsecret_proof` and raw request headers are never part of that message.

| Graph error | Kind | What the panel says | What to do |
| --- | --- | --- | --- |
| `190` | `token_expired` | Your access token expired or is invalid: generate a new system-user token | Business Settings → Users → System users → new token with `whatsapp_business_management` and `whatsapp_business_messaging`, save it in step 2 |
| `100` | `invalid_parameter` | Meta rejected a parameter, quoting Meta's own message | Compare App ID, WABA ID and Phone Number ID with Meta |
| `200`, `10` | `missing_permission` | The access token is missing the `whatsapp_business_management` permission | Grant the permission to the System User, generate a new token |
| 5xx (3 bounded attempts) | `provider_unavailable` | Meta Graph API could not be reached | Check this server's outbound HTTPS access, then re-check |
| transport failure | `ProviderUnavailable` (typed) | Meta Graph API could not be reached | Same as above |

Retries apply to 5xx responses only; a request Meta rejected is never retried.

## 3. API surface

Both endpoints are owner-only, derive the business from the signed-in session
(never from the client), and return `Cache-Control: no-store`.

| Endpoint | Method | Writes | Purpose |
| --- | --- | --- | --- |
| `/api/integrations/meta/verify` | `POST` | Subscribes the app at Meta, provisions this business's verify token | The **Verify connection** / **Re-check** action |
| `/api/integrations/meta/graph-status` | `GET` | Nothing | Read-only poll for the panel |

A browser never sends an app id, WABA id, phone number id or token to these
endpoints: the API reads them from the encrypted credential vault of the session
business. `401` means no session, `403` means the session is not the owner,
`404` means no Meta channel is bound yet, `422` means the stored binding is
malformed.

## 4. Full manual route

If you prefer to do every step in Meta's own consoles, the in-app wizard only
needs the values at the end. The step-by-step version — the exact page, what
each step must show before you continue, and the Meta error → cause → fix table
— is [`meta-app-checklist.md`](meta-app-checklist.md).

1. Create the Meta app, open **Use cases → Connect with customers through
   WhatsApp** (the current console has no separate **WhatsApp** menu), create a
   System User with `whatsapp_business_management` and
   `whatsapp_business_messaging`, and generate a System User token.
2. In **WhatsApp Manager → Phone numbers**, confirm the number shows
   `CONNECTED` and note its Phone Number ID and the WABA ID.
3. Subscribe the app to the WABA. This is normally done for you when you add the
   app to the business; the Graph call is
   `POST https://graph.facebook.com/<version>/<WABA_ID>/subscribed_apps` with the
   System User token as a Bearer credential. Without this subscription Meta
   delivers no events, even when the callback verifies and `messages` is
   subscribed.
4. In the app dashboard's **Webhooks** page
   (`/apps/<APP_ID>/use_cases/customize/webhooks/`), select the **Whatsapp
   Business Account** product tab, set the callback URL to
   `<your public origin>/api/meta/webhook` and the verify token to the value the
   dashboard shows (or to `META_WEBHOOK_VERIFY_TOKEN` if you prefer one
   operator-wide value), then subscribe the `messages` field.
5. Save the two ids and the token in the wizard. Press **Verify connection** to
   confirm all of the above from this install.

## Relation to the other two routes

* **MCP agent** — your agent configures Meta with OAuth; this install never sees
  your Meta login. See
  [`whatsapp-mcp.md`](whatsapp-mcp.md) for the MCP client setup and prompts.
  You can then use **Verify connection** here to confirm the values it set.
* **VoiceNow MCP server** — lets that same agent bind the channel and publish a
  flow without copying ids; see [`agent-mcp.md`](agent-mcp.md).

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `META_GRAPH_VERSION` | `v21.0` | Graph API version; an invalid value falls back to the default |
| `META_GRAPH_BASE_URL` | `https://graph.facebook.com` | Optional Graph base URL (proxy, or a local stub server in tests) |
| `META_TOKEN_ENCRYPTION_KEY` | — | Fernet key that encrypts the System User token at rest |
| `META_APP_SECRET` | — | Validates webhook signatures |
| `PUBLIC_BASE_URL` | request origin | Public HTTPS origin Meta has to reach |
| `META_WEBHOOK_VERIFY_TOKEN` | — | Optional operator-wide verify-token fallback |
| `META_BYO_ENABLED` | `1` | Switches self-hosted BYO onboarding off when set to `0` |

## Troubleshooting

| Symptom | Likely cause |
| --- | --- |
| Subscription says "Not subscribed" right after a save | The `POST` was never accepted: run **Verify connection** (the read-only poll never subscribes) |
| Subscription says another app is subscribed | The App ID saved in the wizard is not the app that owns the token |
| Number is "Action needed" with `PENDING` | Finish the number's verification in WhatsApp Manager; it must show `CONNECTED` |
| `token_expired` | The System User token was revoked, expired, or regenerated elsewhere |
| `missing_permission` | The System User lost `whatsapp_business_management` (or `whatsapp_business_messaging` for sending) |
| `provider_unavailable` | This server cannot reach `graph.facebook.com` over HTTPS |
| `404 no Meta binding to verify` | No channel is bound for this business yet; save the wizard first |
| Callback URL points at `localhost` or an internal host | Set `PUBLIC_BASE_URL` and restart the API |

Related: [the manual Meta app checklist](meta-app-checklist.md),
[agent-operated setup](agent-setup.md),
[Bring your own Meta app](../../README.md#bring-your-own-meta-app),
[set up with Meta's MCP server](whatsapp-mcp.md), [the VoiceNow MCP server](agent-mcp.md).

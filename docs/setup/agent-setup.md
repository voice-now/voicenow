# Agent-operated setup (ordered calls and stop conditions)

This page is written for the AI agent that operates Voice Now, not for the
operator reading a dashboard. It lists the exact calls to make, what each
response has to contain before the next call is allowed, and the conditions
under which the agent must stop and hand control back to a human.

This setup uses two MCP servers: **Meta's WhatsApp Business Tools** server (the
agent configures Meta as the operator, over OAuth) and **Voice Now's own
server** at `/api/mcp` (the agent binds the channel and publishes the flow).
Meta's optional Social Technologies server can be connected alongside them for
inspecting developer configuration, but the procedure below needs only these
two. Voice Now's tools never accept, return or log the WhatsApp access token;
the human pastes it into a one-time dashboard link.

The human-facing version of the same setup, with the exact Meta pages and the
error table, is [`meta-app-checklist.md`](meta-app-checklist.md).

## Stop conditions

These are hard stops. Do not work around them, and do not ask for a value that
belongs to the human:

1. **Never ask the user to paste a token into the chat.** If a token is needed,
   call `voicenow_token_link` (or `voicenow_bind_whatsapp`, which returns the
   same one-time link when no token is stored) and give the human the link. The
   token is typed into the signed-in dashboard, never into the conversation.
2. **Never log, echo, repeat or store a token.** Not in a tool argument, not in
   a file, not in a commit, not in an error message, not in a summary. When you
   must mention one, reduce it to `EA…`. The same rule covers the app secret,
   the verify token and `appsecret_proof`.
3. **Stop at any login, OAuth consent, 2FA or password prompt.** Ask the human
   to complete it and wait. Never try to solve a challenge, reuse a session, or
   drive a browser through it.
4. **Stop if `PUBLIC_BASE_URL` is `localhost`, an internal host or plain HTTP.**
   Meta cannot reach the callback, so nothing later can succeed. Report what
   the setting is and that it must be a public HTTPS origin, then stop.
5. **Stop on a `4xx`.** A rejected Graph call is not transient; retrying it
   unchanged only repeats the rejection. Only `5xx` is retried by the backend,
   bounded to three attempts, and only it is worth a retry.
6. **Stop before changing the verify token in Meta unless our side already
   matches.** Set `META_WEBHOOK_VERIFY_TOKEN` on the server, reload with
   `docker compose up -d`, and only then paste it into Meta. `docker compose
   restart` does not reload `.env`.
7. **Stop before publishing the Meta app for testing.** An unpublished app
   receives real messages on its own subscribed WABA. Publishing is for serving
   arbitrary external users, and it is the operator's decision.

## Prerequisites to confirm first

Read these from the install; do not ask the human unless one is missing.

| Requirement | How to confirm | If missing |
| --- | --- | --- |
| Public HTTPS origin | `PUBLIC_BASE_URL` starts with `https://` and is not a loopback or private host | Stop and report (stop condition 4) |
| App secret | `META_APP_SECRET` is set and is the app's 32-character secret, not a token | Stop and report; every webhook delivery is `403` without it |
| Verify token | `META_WEBHOOK_VERIFY_TOKEN` is set, or the business has its own token (the dashboard's **Verify connection** provisions one) | Set it, then `docker compose up -d` |
| Token encryption key | `META_TOKEN_ENCRYPTION_KEY` is set | Stop and report; the one-time link page cannot store the token |
| BYO onboarding enabled | `META_BYO_ENABLED` is not `0` | Stop and report |
| Owner session | The dashboard session belongs to the business owner; tools are owner-only | Stop and ask the human to sign in as the owner |
| Agent token scopes | `read`, `channels:write`, and `flows:publish` if publishing | Ask for a token with the missing scope |
| Reloaded environment | The API container was recreated after the last `.env` edit | Tell the human to run `docker compose up -d` |

Values the human or Meta supplies, always as placeholders in your output:

| Placeholder | Shape |
| --- | --- |
| `<APP_ID>` | Meta app id, digits only |
| `<WABA_ID>` | WhatsApp Business Account id, digits only |
| `<PHONE_NUMBER_ID>` | Phone Number id, digits only |
| `<SYSTEM_USER_TOKEN>` | Starts with `EA` followed by an uppercase letter (such as `EAA` or `EAG`), over 100 characters, about 200 characters |

## Ordered calls

### 0. Read the webhook values

Call `voicenow_webhook_settings` (scope `read`), which returns the callback URL
Meta needs and this business's verify token.

**Must contain before continuing:**

- `callback_url` is absolute, HTTPS, and ends in `/api/meta/webhook`;
- `verify_token` is non-empty, or the report says an operator env fallback is
  configured.

If the callback is a localhost or internal URL, stop (stop condition 4). Never
print `verify_token` in a summary; say that it was read.

### 1. Prove the number with `GET /{waba_id}/phone_numbers`

```http
GET https://graph.facebook.com/v21.0/<WABA_ID>/phone_numbers
    ?fields=display_phone_number,verified_name,quality_rating,status
Authorization: Bearer <SYSTEM_USER_TOKEN>
```

This is the authoritative proof that the number belongs to the WABA, and the
only list that yields the `<PHONE_NUMBER_ID>` to bind.

**Must contain before continuing:**

- a non-empty `data` array;
- one entry whose `id` equals `<PHONE_NUMBER_ID>`;
- that entry's `status` is `CONNECTED`.

If the id is absent, stop: the number is not on that WABA. If `status` is
`PENDING` or anything other than `CONNECTED`, stop: number verification in
WhatsApp Manager has to be finished first. Do not guess a different
`<PHONE_NUMBER_ID>` from the list; ask which number is intended.

### 2. Subscribe the app to the WABA

```http
POST https://graph.facebook.com/v21.0/<WABA_ID>/subscribed_apps
Authorization: Bearer <SYSTEM_USER_TOKEN>
```

**Must contain before continuing:** `{"success": true}`.

Then read it back — never assume the write:

```http
GET https://graph.facebook.com/v21.0/<WABA_ID>/subscribed_apps
Authorization: Bearer <SYSTEM_USER_TOKEN>
```

**Must contain before continuing:** a `data` array that lists `<APP_ID>`. The
entry may be nested under `whatsapp_business_api_data`. An empty array, or a
different app id, means Meta will not deliver this WABA's events to this app;
stop and report it (the saved App ID is probably not the app that owns the
token).

This subscription is the step that makes delivery possible at all. A verify
handshake and a subscribed `messages` field are necessary but not sufficient
without it.

### 3. Run the verify connection endpoint

```http
POST /api/integrations/meta/verify
```

This is the action behind **Verify connection**. It is owner-only, reads the
ids and the token from this business's encrypted binding, and runs subscribe,
subscription read-back, `phone_numbers` and the phone-detail check in one
report. It is idempotent: a second call returns the same report apart from
`checked_at`. The read-only variant is `GET /api/integrations/meta/graph-status`,
which never subscribes.

**Must contain before continuing:**

| Field | Required value |
| --- | --- |
| `ok` | `true` |
| `ready` | `true` |
| `subscription.state` | `ok` (and `subscription.subscribed` is `true`) |
| `phone_numbers.bound_phone_listed` | `true` |
| `phone_number.state` | `ok` |
| `webhook.ready` | `true` |
| `webhook.callback_url` | HTTPS, ends in `/api/meta/webhook` |

Also check that `webhook.app_secret_configured` is `true`; if it is `false`,
every delivery will be rejected with `403` even though the checks above pass.

A `401` means no session, `403` means the session is not the owner, `404`
means no Meta channel is bound for this business yet, and `422` means the
stored binding is malformed. Each one is a stop, not a retry.

### 4. Configure Meta's webhook

With Meta's MCP server connected, configure the callback URL and verify token
from step 0, then subscribe the `messages` field (and
`message_template_status_update` when templates are used). If that server is
not connected, stop and ask the human to do it in Meta's console — the manual
steps are in [`meta-app-checklist.md`](meta-app-checklist.md) (step 7).

**Must contain before continuing:** the agent reports the webhook as configured
for that callback URL, and Meta's callback verification succeeds. Do not
continue on an OAuth scope prompt; stop at it (stop condition 3). Approving
`whatsapp_business_management` covers the webhook; sending additionally needs
`whatsapp_business_messaging`.

### 5. Bind the channel

Call `voicenow_bind_whatsapp` with **ids only** — `app_id`, `waba_id`,
`phone_number_id`. Never pass a token; the tool has no argument for one.

If no token is stored, the tool refuses with a one-time link
(`<origin>/connect/whatsapp-token#vnl_…`). Give the link to the human, wait for
them to paste the token there, then retry the same call.

**Must contain before continuing:** the tool reports the channel as bound for
those three ids. The link is single use and expires after 15 minutes
(`MCP_TOKEN_LINK_TTL_MINUTES`); if it expired, ask for a fresh one with
`voicenow_token_link` — do not reuse the old link.

### 6. Publish the flow

Call `voicenow_publish_flow` (scope `flows:publish`). It promotes the current
draft and returns only the resulting prompt length.

**Must contain before continuing:** a published-flow confirmation. If the tool
refuses for a missing scope, stop and ask for a token that has
`flows:publish`; do not try another tool to publish.

### 7. Confirm the finished state

Call `voicenow_channel_status` and `voicenow_webhook_settings` once more.

**Must contain:** the WhatsApp channel is listed as bound, its provider is
ready, and the callback URL matches step 0. Then send nothing to the customer
number yourself; ask the human to send one test message and report what they
see.

## Gate summary

| Before this | Required evidence |
| --- | --- |
| Any Meta call | `META_APP_SECRET` set, HTTPS public origin, token not pasted in chat |
| `POST /{waba_id}/subscribed_apps` | `GET /{waba_id}/phone_numbers` lists `<PHONE_NUMBER_ID>` with `CONNECTED` |
| Configure Meta's webhook | Subscription read-back lists `<APP_ID>` |
| Bind the channel | Verify report has `ok`, `ready`, `webhook_ready` all `true` |
| Publish the flow | Channel bound with the three ids |
| Report success | `voicenow_channel_status` shows a ready channel and a live callback |

## Failure → what to do

| Response | Kind | What the agent does |
| --- | --- | --- |
| `190`, Meta's own message is “Cannot parse access token” | `token_expired` | The value is not a Cloud API token: 32 characters means an app secret or verify token. Ask the human for an `EA…` token (such as `EAA…` or `EAG…`) through the one-time link; never ask for it in chat |
| `190`, expired or revoked | `token_expired` | Stop; ask the human to generate a new System User token and paste it through a fresh one-time link |
| `200` or `10` | `missing_permission` | Stop; the System User needs `whatsapp_business_management` (and `whatsapp_business_messaging` to send) |
| `100` | `invalid_parameter` | Compare `<APP_ID>`, `<WABA_ID>` and `<PHONE_NUMBER_ID>` with Meta; quote Meta's own message, never the request |
| `5xx`, after three bounded attempts | `provider_unavailable` | Check the install's outbound HTTPS; then report and stop. Retrying past three attempts is not allowed |
| Transport failure naming `Network is unreachable` | IPv6 route missing | Report that the host must force IPv4 for `graph.facebook.com`; do not loop the call |
| Subscription read-back lists another app | Wrong App ID for the token | Stop; the human must save the App ID that owns the token |
| `403` on a delivery | Signature rejected | `META_APP_SECRET` is missing or wrong; stop and report, do not ask for the secret in chat |
| `404 no Meta binding to verify` | Nothing saved yet | Save the ids and the token-link value first, then retry |

## Tools referenced above

Voice Now's MCP server (`/api/mcp`, Streamable HTTP, `Authorization: Bearer
vna_…`) exposes these tools; use them by name and do not look for others:

| Tool | Scope | Use in this procedure |
| --- | --- | --- |
| `voicenow_webhook_settings` | `read` | Step 0: callback URL and verify token |
| `voicenow_channel_status` | `read` | Step 7: bound channels and provider readiness |
| `voicenow_list_conversations` | `read` | Step 7: confirm the test message landed |
| `voicenow_classify_lead_intent` | `read` | Not required for setup; optional read-only lead classification |
| `voicenow_bind_whatsapp` | `channels:write` | Step 5: bind the three ids; refuses with a one-time link |
| `voicenow_token_link` | `channels:write` | Step 5: a fresh one-time link when the old one expired |
| `voicenow_set_lead_tag` | `channels:write` | Not required for setup; optional lead tag write |
| `voicenow_publish_flow` | `flows:publish` | Step 6: publish the draft |

`tools/list` is static and carries no tenant data. A token without a tool's
scope gets a refusal that names the missing scope, and no data is read.

Related: [the same setup for a human](meta-app-checklist.md), [the in-app
verify route](whatsapp-manual.md), [Meta's MCP server](whatsapp-mcp.md), [the
Voice Now MCP server and one worked prompt](agent-mcp.md).

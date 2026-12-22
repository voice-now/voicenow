# Meta app checklist (manual route)

This is the fully manual route: every value comes from Meta's own consoles and
every step says what you must see before you continue. It was walked end to end
by hand on 2026-12-09 against Meta's current app dashboard and WhatsApp
Manager, and it is the reference the other two routes are checked against:
the in-app **Verify connection** action and Meta's MCP server.

The one blocker worth knowing up front: **an app that is not subscribed to the
WhatsApp Business Account receives no events**, even when Meta's webhook
callback verifies and the `messages` field is subscribed. If messages never
arrive, read [step 6](#6-subscribe-the-app-to-the-waba) first. The in-app
**Verify connection** button runs that subscribe call for you.

At the end of this page three things are true:

1. Your app is subscribed to the WABA (`POST /{waba_id}/subscribed_apps`).
2. The number is on that WABA and Meta reports it as `CONNECTED`.
3. Meta has your callback URL and a verify token that this install also knows,
   and every delivery passes `X-Hub-Signature-256`.

## What you need

| Value | Placeholder | Where it comes from |
| --- | --- | --- |
| App ID | `<APP_ID>` | Meta app dashboard → **App settings → Basic** |
| App secret | `<APP_SECRET>` | Same page → **App secret** |
| WABA ID | `<WABA_ID>` | WhatsApp Manager |
| Phone Number ID | `<PHONE_NUMBER_ID>` | WhatsApp Manager → **Phone numbers** |
| System User access token | `<SYSTEM_USER_TOKEN>` | The use-case panel (step 4, route A) or Business Settings (route B) |
| Webhook verify token | `<VERIFY_TOKEN>` | You choose it; set it on the server **first** (step 5) |

Never paste a real token or app secret into a ticket, a chat with an agent, a
commit or a screenshot. Keep it in `.env` on the server and in the wizard's
password field only.

## 1. Create the Meta app

**Page:** <https://developers.facebook.com/apps/> → **Create app**.

1. Choose the **Business** type and give it a name.
2. Open **App settings → Basic** and copy the **App ID** and **App secret**.

**You should see** a numeric App ID (all digits, like the wizard's placeholder)
and an App secret hidden behind **Show**. Both are needed later.

## 2. Open the WhatsApp use case

**Page:** the same app dashboard → left sidebar → **Use cases** → **Connect
with customers through WhatsApp**.

**You should see** a use-case page whose **Step 1. Try it out** panel shows the
WhatsApp API setup and a token you can copy. That panel is where the Cloud API
token lives in the current console — the sidebar has no separate **WhatsApp**
menu. If your dashboard still shows a **WhatsApp** product group, the same
values are under it. More detail: [the “no WhatsApp menu” section](#the-no-whatsapp-menu-problem).

## 3. Confirm the number and note its IDs

**Page:** <https://business.facebook.com/wa/manage/phone-numbers/>.

1. Find your number in the list.
2. Copy its **Phone Number ID**, and note the **WABA ID** of the account it
   belongs to.
3. Check the status.

**You should see** the number with status **`CONNECTED`**, a verified display
name and a quality rating. `PENDING` means the number's verification is not
finished; events cannot flow yet. This list is the same one the Graph call
`GET /{waba_id}/phone_numbers` returns, and it is the authoritative proof that
the number belongs to that WABA and that `<PHONE_NUMBER_ID>` is the right id.

## 4. Get the access token

**Route A — the use-case panel.** **Use cases → Connect with customers through
WhatsApp → Step 1. Try it out**: copy the token the panel shows. This is the
shortest path and it works for your own number while the app is still
unpublished.

**Route B — a System User token.** <https://business.facebook.com/settings/system-users>:

1. **Add** a System User (or select an existing one).
2. Assign it the Meta app and the WhatsApp Business Account.
3. **Generate new token**, select `whatsapp_business_messaging` and
   `whatsapp_business_management`, choose an expiry where the form offers one,
   and copy the value. It is shown once.

**You should see** a string that starts with `EA` followed by an uppercase
letter (for example `EAA` or `EAG`) and is long — over 100 characters, roughly
200. A 32-character value is an **app secret or a verify token**, not a Cloud
API token; Meta answers `190 "Cannot parse access token"` for it, which is a
different failure from an expired token.

## 5. Set the server values first

Put these in `.env` on the install **before** touching Meta's webhook form, so
the value you paste into Meta already matches:

```dotenv
META_APP_SECRET=<APP_SECRET>
META_WEBHOOK_VERIFY_TOKEN=<VERIFY_TOKEN>
META_TOKEN_ENCRYPTION_KEY=<fernet key>
PUBLIC_BASE_URL=https://your-public-origin.example
```

Generate the Fernet key once and keep it stable:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Reload the stack with:

```bash
docker compose up -d
```

**`docker compose restart` does not reload `.env`.** It restarts the existing
containers with the environment they already have; only `up -d` recreates them
from the edited file. This bites every operator once: the wizard keeps
reporting the old value while `.env` looks right.

**You should see** the API container carrying the value. Check without
printing the secret:

```bash
docker compose exec api printenv META_WEBHOOK_VERIFY_TOKEN | wc -c
```

A number above 1 means it is set. There is no need to change Meta's verify-token
field later: ours is authoritative, and pasting the same value into Meta keeps
the handshake working.

## 6. Subscribe the app to the WABA

The subscription is a Graph call, and it is the step that decides whether Meta
delivers anything:

```bash
curl -sS -X POST \
  "https://graph.facebook.com/v21.0/<WABA_ID>/subscribed_apps" \
  -H "Authorization: Bearer <SYSTEM_USER_TOKEN>"
```

**You should see** `{"success":true}`. Read it back — never assume it:

```bash
curl -sS \
  "https://graph.facebook.com/v21.0/<WABA_ID>/subscribed_apps" \
  -H "Authorization: Bearer <SYSTEM_USER_TOKEN>"
```

**You should see** a `data` array that lists `<APP_ID>` (the payload may nest
the app under `whatsapp_business_api_data`). If the array is empty, or lists a
different app, the subscription did not happen for *this* app and no events
will arrive.

In the dashboard, **Verify connection** on the **Verify** tab performs the same
`POST` with the stored token, then reads the subscription back, so you do not
need `curl` for this step when the wizard already has the token.

## 7. Point Meta's webhook at this install

**Page:** the app dashboard → **Use cases → Connect with customers through
WhatsApp** (webhook configuration is part of that use-case setup), or the
**Webhooks** entry if your app dashboard shows one.

1. **Callback URL:** `<PUBLIC_BASE_URL>/api/meta/webhook` — the
   **Webhook values for Meta** block in the wizard shows it with a copy button.
2. **Verify token:** `<VERIFY_TOKEN>` from step 5.
3. Save, then subscribe the fields: **`messages`**, plus
   **`message_template_status_update`** if you use message templates.

**You should see** Meta accept the callback after it fetches the challenge
(`GET /api/meta/webhook?hub.mode=subscribe&...` answered `200` with the
challenge echoed), and a test event return `200`. Subscribe the `messages`
field explicitly; a verified callback with no field subscription still
delivers nothing.

## 8. Prove the number from Graph

```bash
curl -sS \
  "https://graph.facebook.com/v21.0/<WABA_ID>/phone_numbers?fields=display_phone_number,verified_name,quality_rating,status" \
  -H "Authorization: Bearer <SYSTEM_USER_TOKEN>"
```

**You should see** a `data` array with one entry whose `id` is
`<PHONE_NUMBER_ID>`, `status` is `CONNECTED`, and which carries the same display
number and verified name you saw in step 3. If the id is missing from the
array, the number is not on that WABA and no binding will work.

## 9. Send a real message

Send a WhatsApp message to the bound number from a phone.

**You should see** the delivery in the API log with HTTP `200`, a row in the
inbox, and the agent's answer (or the handoff reason) in the conversation. A
`403` here means the signature check rejected the delivery — see the table
below. No request at all means the subscription from step 6 or the field
subscription from step 7 is missing.

## 10. Publishing is a separate decision

An unpublished app **still receives real messages on its own subscribed WABA**,
so you can finish and test your own number without publishing. Publishing is
only needed to serve arbitrary external users (for example, other businesses
installing your app). Do not publish just to make your test number work; if
messages do not arrive, the cause is steps 5–7, not the publish state.

## The “no WhatsApp menu” problem

The current Meta console has no **WhatsApp** menu in the app dashboard sidebar.
What used to be there now lives in two places:

| You need | Where it is now |
| --- | --- |
| Cloud API token, test setup | **Use cases → Connect with customers through WhatsApp → Step 1. Try it out** |
| Webhook callback + fields | The same use-case flow, or the **Webhooks** entry when your dashboard shows one |
| A durable token with chosen permissions | **Business Settings → System users → Generate new token** with `whatsapp_business_messaging` and `whatsapp_business_management` |
| Number status and IDs | **WhatsApp Manager → Phone numbers** |

Do not go looking for a **WhatsApp → Configuration → Webhook** page that is not
in your sidebar; the two destinations above are the current equivalents. Menu
labels do change between console rollouts, so match on what a page shows (a
token, a callback form, a number with a status) rather than on an exact label.

## Error → cause → fix

| What you see | Cause | Fix |
| --- | --- | --- |
| Webhook callback verifies in Meta, but the app receives nothing | The app is not in `GET /{waba_id}/subscribed_apps` | Run step 6 (`POST /{waba_id}/subscribed_apps`, or **Verify connection**), then read it back |
| Every delivery answers `403` | `META_APP_SECRET` is missing, a placeholder, or from another app, so `X-Hub-Signature-256` never matches | Put the real **App secret** from **App settings → Basic** in `.env` and run `docker compose up -d` |
| Meta answers `190 "Cannot parse access token"` | A 32-character value was pasted: an app secret or a verify token, not a Cloud API token | Paste the `EA…` token from step 4 (for example `EAA…` or `EAG…`, over 100 characters and about 200 characters long) |
| Meta answers `190` about an expired or invalid token | The System User token was revoked, expired, or regenerated elsewhere | Generate a new token (step 4) and save it again in the wizard |
| Meta answers `200` / `10` (missing permission) | The token lacks `whatsapp_business_management` (or `whatsapp_business_messaging` for sending) | Grant the permission to the System User and generate a new token |
| Meta cannot verify the callback at all | The install is on `localhost`, is plain HTTP, or `PUBLIC_BASE_URL` points somewhere else | Put the stack behind a public HTTPS origin, set `PUBLIC_BASE_URL`, run `docker compose up -d` |
| The handshake fails after you changed `.env` | `docker compose restart` kept the old environment | `docker compose up -d`, then paste the same `<VERIFY_TOKEN>` into Meta |
| The wizard shows the old verify token after a restart | Same cause: the container still has the previous environment | `docker compose up -d` |
| The number is `PENDING` / “Action needed” | Number verification in WhatsApp Manager is not finished | Finish it there; it must show `CONNECTED` |
| “Not connected” with another app listed as subscribed | The saved App ID is not the app that owns the token | Save the App ID whose token you are using and re-check |
| `curl`/Graph failure mentioning `Network is unreachable`, or connections that hang after DNS | The host has no IPv6 route: DNS returns the `AAAA` record first for `graph.facebook.com` and the connection never leaves the machine | Force IPv4 — `curl -4` for hand checks, and make the system resolver prefer IPv4 for that host (`precedence ::ffff:0:0/96 100` in `/etc/gai.conf`, or pin its A record in `/etc/hosts`) |
| Messages arrive but no reply is sent | The turn failed after ingest (provider or model unavailable) | Read the API log for the typed error; the message is still in the inbox and can be answered there |

## What this isolates, in one place

- **Subscription is the real blocker.** The callback handshake, the
  `messages` field and a valid token are all necessary, and still not
  sufficient: without `subscribed_apps`, Meta delivers nothing.
- **`phone_numbers` is the proof.** It is the only list that proves the number
  belongs to that WABA and yields the `<PHONE_NUMBER_ID>` the binding needs.
- **Ours first, then Meta.** Set `META_WEBHOOK_VERIFY_TOKEN` on the server and
  reload before pasting it into Meta; the comparison happens on our side and a
  matching value needs no further change in Meta.
- **`.env` is read by `up -d`, not by `restart`.**
- **Signature first, payload second.** With no usable `META_APP_SECRET`, every
  event is rejected with `403` before anything is parsed.
- **Token shape matters.** A token starting with `EA` followed by an uppercase
  letter (such as `EAA…` or `EAG…`), over 100 characters, is a real Cloud API
  token; 32 characters is a secret and produces the parse error above.
- **IPv6-only routing breaks Graph calls** on hosts without an IPv6 route.
- **Unpublished is fine for your own number.** Publishing is for serving other
  businesses' numbers.

## Where to go next

- The same setup from inside the app, with the four checks the backend runs and
  the report states: [`whatsapp-manual.md`](whatsapp-manual.md).
- The same setup operated by an AI agent, with ordered calls and response
  gates: [`agent-setup.md`](agent-setup.md).
- Let Meta's own MCP server configure the webhook:
  [`whatsapp-mcp.md`](whatsapp-mcp.md).
- Let an agent bind the WABA and publish the flow through Voice Now's MCP
  server: [`agent-mcp.md`](agent-mcp.md).
- Environment reference: [`.env.example`](../../.env.example); product
  overview: [`README.md`](../../README.md#bring-your-own-meta-app).

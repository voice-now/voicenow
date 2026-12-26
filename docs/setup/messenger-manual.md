# Connect Messenger with your own Meta Page (manual setup)

This guide connects a Facebook Page to your self-hosted Voice Now install
using your own Meta App and a **Page access token**. No Meta Tech Provider
approval or Embedded Signup is required. The MVP handles text only:

1. a customer sends a Messenger text message to your Page;
2. Voice Now stores it in the Human Inbox (and optionally lets the AI reply);
3. staff reply from the Human Inbox or take over the conversation;
4. a staff takeover/handoff moves the thread to `needs_human` as usual.

Attachments, broadcasts, message tags and voice notes are outside the MVP.

## 1. Create and configure the Meta App

1. Open [Meta for Developers](https://developers.facebook.com/apps/) and create
   an app of type **Business** (or **Other → Business**).
2. Add the **Messenger** product to the app.
3. In **App settings → Basic**, copy the **App ID** and **App secret**.
4. In **Messenger → Messenger API settings**, connect the Facebook Page you
   want to answer. The Page must be one you manage in Meta Business Suite.
5. Note the **Page ID** (Page settings → About / Page transparency, or the
   Page profile URL). It is a 1–32 digit number.

### Required permissions

Generate a **Page access token** for that Page with these permissions:

| Permission | Why it is required |
| --- | --- |
| `pages_show_list` | Read the Page the token belongs to and confirm the Page ID |
| `pages_manage_metadata` | Subscribe the Page to `messages` and `messaging_postbacks` |
| `pages_messaging` | Read inbound messages and send standard replies |

A valid Meta access token starts with `EA` followed by an uppercase letter
(`EAA`, `EAG`, …), is over 100 characters, and uses only letters, digits, `_`
or `-`. A 32-character value is usually an App secret or verify token, not a
Page access token. In Graph API Explorer or Meta Business Suite, make sure the
token is a **Page token for this Page**, not a user token for another asset.

## 2. Set the server values

Put these values in `.env` and recreate the containers
(`docker compose up -d`; `restart` does not reload `.env`):

| Variable | Purpose |
| --- | --- |
| `META_APP_SECRET` | Validates `X-Hub-Signature-256` on every webhook POST (fail-closed) |
| `META_TOKEN_ENCRYPTION_KEY` | Fernet key that encrypts the Page access token at rest |
| `PUBLIC_BASE_URL` | Public `https://` origin Meta can reach for the webhook callback |
| `META_WEBHOOK_VERIFY_TOKEN` | Optional operator-wide handshake fallback; the dashboard also shows a per-business token |

`PUBLIC_BASE_URL` must be a public HTTPS origin. A `localhost` URL cannot be
reached by Meta, and the wizard says so instead of pretending the webhook is
ready.

## 3. Save and verify inside Voice Now

Open **Settings → Channels** (or `/integrations`, or `/setup` under
**Messenger**). The manual Messenger panel asks for:

- **Page ID** — the numeric ID of the Page;
- **Page access token** — the Page token generated in step 1;
- **Callback URL** — shown read-only, `<PUBLIC_BASE_URL>/api/meta/webhook`;
- **Verify token** — shown read-only for the Meta webhook form.

Press **Save credentials**. The token is sent once to the backend, encrypted
with the same Fernet scheme as WhatsApp credentials, cleared from the form,
and never returned again. The binding starts **Verification needed**; it is
never marked connected just because credentials were saved.

Press **Verify connection**. The backend runs live Graph API calls with the
stored token (the token only ever travels in the `Authorization` header, and
error text is redacted):

| Check | Graph call | What must pass |
| --- | --- | --- |
| Page & token | `GET /{page_id}?fields=id,name` and `GET /me?fields=id,name` | The Page resolves and the token belongs to that Page |
| Permissions | `GET /me/permissions` | `pages_show_list`, `pages_manage_metadata`, `pages_messaging` are granted |
| Webhook subscription | `POST /{page_id}/subscribed_apps` (`subscribed_fields=messages,messaging_postbacks`) then `GET /{page_id}/subscribed_apps` | Meta accepts the subscription and lists a subscribed app |
| Webhook readiness | Local check | Public HTTPS callback, `META_APP_SECRET`, and verify token are configured |

Only when all four pass does the binding become **Connected**. A failed check
stays **Verification needed** and shows the failing reason and next step.

### API surface

All endpoints are owner-only, derive the business from the signed-in session,
and answer with `Cache-Control: no-store`:

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/api/integrations/meta/messenger` | `GET` | Current binding, callback URL, verify token, honest readiness |
| `/api/integrations/meta/messenger/save` | `POST` | Validate and encrypt Page ID + Page access token |
| `/api/integrations/meta/messenger/verify` | `POST` | Run the live Graph checks and activate only when ready |
| `/api/meta/webhook` | `GET`/`POST` | Shared Meta verify handshake and signed event receiver |

## 4. Configure the Meta webhook

1. In the Meta App Dashboard open **Messenger → Messenger API settings →
   Webhooks**, or **Use cases → Messenger → Webhooks**.
2. Set **Callback URL** to the value shown in the panel:
   `<PUBLIC_BASE_URL>/api/meta/webhook`.
3. Set **Verify token** to the value shown in the panel (or your
   `META_WEBHOOK_VERIFY_TOKEN` if you prefer one operator-wide value).
4. Click **Verify and save**. Voice Now answers the `hub.challenge` GET
   handshake only when the token matches.
5. Subscribe the Page object to both fields:
   - `messages`
   - `messaging_postbacks`
6. Press **Verify connection** again if you changed the subscription.

Every `POST /api/meta/webhook` is verified against the raw body with
`X-Hub-Signature-256` (HMAC-SHA256 using the App secret). A missing, malformed
or wrong signature returns `403` and is never processed. Unknown or malformed
payloads are ignored gracefully so Meta does not retry the whole batch.

## 5. Runtime behavior to expect

### Conversation identity and deduplication

Messenger threads are keyed by the tuple
`(channel='messenger', asset_id=page_id, peer_id=psid)`; the stored
conversation id is `messenger:<page_id>:<psid>`. This keeps two Pages on one
install separate and is the same shape Instagram DM will use.

Inbound events are deduplicated by the platform `mid` (`message.mid`),
asset-scoped as `<asset_id>:<mid>`, in the adapter and by the Human Inbox's
idempotency key. A webhook retry that repeats the same `mid` does not create a
second message, AI reply or usage charge.

### Staff echoes

Meta webhooks include echoes of messages sent by the Page itself and the app.
Events with `message.is_echo == true`, or where the sender is the Page, are
treated as staff echoes: the webhook notes them as an `unknown/echo` outcome
and ignores them without creating a Human Inbox message, and they **never**
enter the AI auto-reply path. The Human Inbox already stores the reply that
Voice Now sent, so no duplicate customer bubble or AI loop is created.

### 24-hour messaging window

Messenger standard replies are allowed only while the customer's last inbound
message is inside the 24-hour window.

- Inside the window, a staff or AI text reply is sent with
  `messaging_type: "RESPONSE"`.
- Outside the window (or when no inbound timestamp is known), Voice Now refuses
  the send locally with the typed result
  `status="template_required", error_code="window_closed"` and makes no Graph
  call. The Inbox API surfaces that as `409 official_window_closed`.
- If Meta itself rejects a send because the window closed (for example
  subcode `2018278`), the adapter maps it to the same typed result.

There is no message-tag or policy bypass in this MVP. If you need to re-open a
conversation outside 24 hours, the customer must message the Page first, or a
future release must add an approved template/tag flow.

### Human handoff

The Messenger thread appears in **Human Inbox** with a Messenger badge,
inbound text, outbound replies, sanitized provider errors capped at 240
characters, and the normal **Take over / Return to AI / Close** controls. A
staff takeover or failed delivery moves the thread to `needs_human` with its
handoff reason.

## 6. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Save says the token is invalid | Not an `EA[A-Z]…` token over 100 characters, or an App secret/verify token was pasted | Generate a Page access token and paste it again |
| Save returns `409` page already bound | Another business already owns that Page ID | Use a different test Page or remove the old binding |
| Verify says the token belongs to another asset | A user token or another Page token was pasted | Generate a Page access token for this exact Page |
| Verify says missing permissions | The token lacks `pages_show_list`, `pages_manage_metadata` or `pages_messaging` | Grant the permissions, regenerate the Page token, save and verify |
| Verification never becomes Connected | `PUBLIC_BASE_URL` is not public HTTPS, or `META_APP_SECRET` is unset | Set both, run `docker compose up -d`, then verify again |
| Meta webhook verify fails | Verify token in Meta differs from the panel value (or env fallback) | Copy the panel value into Meta and click Verify and save |
| Webhook POST always returns `403` | App secret missing or belongs to another Meta App | Put the real App secret in `META_APP_SECRET` and recreate containers |
| Inbound message never appears | Page is not subscribed to `messages`; no binding is active; server cannot reach Meta | Press Verify connection, confirm subscription and test with a real Page message |
| Staff reply returns `409 official_window_closed` | More than 24 hours passed since the customer's last message | Ask the customer to send a new message first |
| No AI reply, thread appears in Inbox | AI is paused/handoff or the agent is not configured | Open the thread; staff can still reply inside the window |
| `Graph rejected the message` | Meta rejected the send; the Inbox stores the sanitized Graph error code while the HTTP `502` response returns the bounded, redacted explanation | Read the provider error in the thread; tokens, app secret and verify token are redacted from the HTTP detail |

## 7. Owner checkpoint (real Meta Page required)

Everything above can be implemented and tested without real credentials:
signature checks, parsing, dedup, echo suppression, 24-hour window, mocked
Graph verify/send and UI states are covered by automated tests.

Connecting a **real Facebook Page** requires an owner checkpoint:

1. the owner creates/owns the Meta App and Page (use a test Page separate from
   production WhatsApp assets);
2. the owner generates the real Page access token with the three permissions
   and approves the Page role/app access;
3. the owner sets the real `META_APP_SECRET` and public HTTPS
   `PUBLIC_BASE_URL` on a test install;
4. the owner completes the Meta webhook Verify and save, then sends a real
   Messenger text message and a staff reply from the Human Inbox;
5. publishing the Meta App, App Review, or any live cutover remains a separate
   owner decision.

Wave 2 QA owns the live Messenger end-to-end run against that test Page and
records the evidence; this repository never stores real Page credentials.

## Related

- [Connect Instagram DM with your own Meta Page](instagram-manual.md)
- [Finish the WhatsApp setup inside the app](whatsapp-manual.md)
- [Manual Meta app checklist](meta-app-checklist.md)
- [Privacy and data](privacy-and-data.md)

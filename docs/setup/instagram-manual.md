# Connect Instagram DM with your own Meta Page (manual setup)

This guide connects an **Instagram Professional account linked to a Facebook
Page** to your self-hosted Voice Now install using your own Meta App and a
**Page access token**. No Meta Tech Provider approval or Embedded Signup is
required. The MVP handles text only:

1. a customer sends an Instagram direct message to your Professional account;
2. Voice Now stores it in the Human Inbox (and optionally lets the AI reply);
3. staff reply from the Human Inbox inside the 24-hour window or take over;
4. a staff takeover/handoff moves the thread to `needs_human` as usual.

Attachments, broadcasts, message tags and voice notes are outside the MVP.
**Instagram Login without a Facebook Page** (`instagram_business_*`
permissions / `graph.instagram.com`) is explicitly out of scope and deferred to
a later phase; only Page-linked Professional accounts are accepted here.

## 1. Create and configure the Meta App

1. Open [Meta for Developers](https://developers.facebook.com/apps/) and create
   an app of type **Business** (or **Other → Business**).
2. Add the **Messenger** product (for the Page access token and Page webhook
   subscription) and the **Instagram** product to the app.
3. In **App settings → Basic**, copy the **App ID** and **App secret**.
4. Convert the target Instagram account to a **Professional** account
   (Business or Creator) in the Instagram app → Settings → Account type.
5. Link that Instagram Professional account to your Facebook Page in **Meta
   Business Suite → Settings → Linked accounts → Instagram** (or the Page's
   linked accounts). A personal Instagram account or an unlinked account
   cannot receive Instagram DMs through this path.
6. Note two numeric IDs:
   - **Linked Page ID** — the classic **Graph Page ID** of the Facebook Page
     (1–32 digits; Page settings → About / Page transparency, the OAuth asset
     picker, or the Page profile URL). New Pages Experience profile IDs starting
     with `615…` are **not** Graph Page IDs and will be rejected.
   - **Instagram Professional Account ID (`ig_id`)** — the numeric Graph
     `instagram_business_account.id` (the Accounts Center ID for the account),
     **not** the internal Meta Business Suite `instagram-account-v2` asset ID.
     You can confirm the ID with `GET /{ig_id}?fields=id,username` using a Page
     access token, or by copying the account ID shown in the OAuth asset picker.

### Getting a Page access token

The recommended path is **Meta App Dashboard → Messenger API Settings →
Generate access tokens → select this Page → Generate**. Meta shows the token
once; copy it directly into the Voice Now setup panel. This works for New
Pages Experience Pages where **Graph API Explorer → Get Page Access Token** has
no selectable Page (`GET /me/accounts` can return `[]`).

### Required permissions

Generate a **Page access token** for the Facebook Page with these permissions:

| Permission | Why it is required |
| --- | --- |
| `instagram_basic` | Read the Instagram Professional account linked to the Page |
| `instagram_manage_messages` | Read inbound Instagram DMs and send replies |
| `pages_show_list` | Confirm the Page and the token belong to that Page |
| `pages_manage_metadata` | Subscribe the Page to the `messages` webhook field |

### `pages_read_engagement` on Graph `v27.0`

On current Graph versions (`v19.0`–`v27.0`), reading the Page node
(`GET /{page_id}?fields=instagram_business_account{id,username}` and
`GET /me?fields=id,name`) requires the `pages_read_engagement` permission (or
the Page Public Content Access / Page Public Metadata Access feature). With
only the four permissions above, Meta answers HTTP `400`, Graph code `100` and
says `pages_read_engagement` is required. On a Development Mode app,
`pages_read_engagement` may only be available through **Add to App Review**,
not **Ready for testing**, so a test token cannot request it.

Voice Now handles both cases:

- If the token has `pages_read_engagement` (for example after App Review or on
  an app where it is Ready for testing), verification uses the strict Page
  node check and requires the exact linked Page ID, token ownership, and
  `instagram_business_account.id == ig_id`.
- If Meta returns that specific `400` / code `100` / `pages_read_engagement`
  refusal, verification can fall back to Meta's **`debug_token`** endpoint with
  `META_APP_ID` and `META_APP_SECRET`. The fallback is fail-closed: it requires
  `is_valid=true`, `type="PAGE"`, a matching App ID, all required scopes, and
  `granular_scopes` whose `target_ids` equal exactly this Page ID for the Page
  permissions and exactly this `ig_id` for the Instagram permissions. It also
  reads `GET /{ig_id}?fields=id,username` (permitted with the Page token) and
  requires the returned ID to equal the saved `ig_id`.
- The fallback cannot read the Page's `instagram_business_account` link field
  without `pages_read_engagement`; it proves both assets are granted to the
  same Meta app and Page token, confirms the Instagram node identity, and still
  requires the Page webhook subscription and webhook readiness before
  **Connected**.
- Even when the strict Page node check passes, Meta can reject
  `GET /me/permissions` for a Page access token with `(#100) Tried accessing
  nonexisting field (permissions)`. In that case Voice Now confirms the
  required scopes from app-authenticated `debug_token` (`is_valid=true`,
  `type="PAGE"`, matching App ID) when `META_APP_ID` and `META_APP_SECRET` are
  configured; without them it fails closed with `permissions_unverified`.
- Without `pages_read_engagement` **and** without `META_APP_ID` /
  `META_APP_SECRET`, verification fails closed with an actionable
  `pages_read_engagement_required` error. It never marks the channel connected
  on a guess, and a token for another Page or Instagram account fails
  `granular_scopes` or `app_mismatch`.

A valid Meta access token starts with `EA` followed by an uppercase letter
(`EAA`, `EAG`, …), is over 100 characters, and uses only letters, digits, `_`
or `-`. A 32-character value is usually an App secret or verify token, not a
Page access token. In Graph API Explorer or Meta Business Suite, make sure the
token is a **Page token for the linked Page**, not a user token for another
asset or an Instagram Login token.

## 2. Set the server values

Put these values in `.env` and recreate the containers
(`docker compose up -d`; `restart` does not reload `.env`; `docker-compose.yml`
passes `META_APP_ID` and `META_APP_SECRET` from `.env` into the `api` service):

| Variable | Purpose |
| --- | --- |
| `META_APP_ID` | Meta App ID paired with `META_APP_SECRET` for the `debug_token` fallback when `pages_read_engagement` is not granted (not a secret) |
| `META_APP_SECRET` | Validates `X-Hub-Signature-256` on every webhook POST (fail-closed) and authenticates the app-only `debug_token` fallback call |
| `META_TOKEN_ENCRYPTION_KEY` | Fernet key that encrypts the Page access token at rest |
| `PUBLIC_BASE_URL` | Public `https://` origin Meta can reach for the webhook callback |
| `META_WEBHOOK_VERIFY_TOKEN` | Optional operator-wide handshake fallback; the dashboard also shows a per-business token |

`PUBLIC_BASE_URL` must be a public HTTPS origin. A `localhost` URL cannot be
reached by Meta, and the wizard says so instead of pretending the webhook is
ready.

The linked Page ID is stored separately from the Instagram account ID by the
strictly additive migration `migrations/0018_instagram_dm_page_link.sql`
(`channel_bindings.page_id`). It adds one nullable column and creates no new
tables.

## 3. Save and verify inside Voice Now

Open **Settings → Channels** (or `/integrations`, or `/setup` under
**Instagram DM**). The manual Instagram DM panel asks for:

- **Linked Page ID** — the numeric ID of the Facebook Page;
- **Instagram Professional Account ID** — the numeric ID of the linked
  Professional account (`ig_id`);
- **Page access token** — the Page token generated in step 1;
- **Callback URL** — shown read-only, `<PUBLIC_BASE_URL>/api/meta/webhook`;
- **Verify token** — shown read-only for the Meta webhook form.

Press **Save credentials**. The token is sent once to the backend, encrypted
with the same Fernet scheme as WhatsApp credentials, cleared from the form,
and never returned again. The binding starts **Verification needed**; it is
never marked connected just because credentials were saved.

Press **Verify connection**. The backend runs live Graph API calls with the
stored Page token (the token only ever travels in the `Authorization` header,
and error text is redacted):

| Check | Graph call | What must pass |
| --- | --- | --- |
| Page & Instagram link | Primary: `GET /{page_id}?fields=instagram_business_account{id,username}` and `GET /me?fields=id,name`. Fallback after the `pages_read_engagement` error: `GET /debug_token?input_token=…` with app-only `app_id\|app_secret` auth, then `GET /{ig_id}?fields=id,username` | Primary: exact Page ID, token ownership, and linked `instagram_business_account.id == ig_id`. Fallback: valid `PAGE` token for this App ID with every required scope and `granular_scopes.target_ids` exactly matching this Page ID and this `ig_id`, and the Instagram node returning the exact `ig_id` |
| Permissions | Primary: `GET /me/permissions`; if Meta rejects it on a Page token (`400` / code `100` nonexisting field), `debug_token` `scopes` when `META_APP_ID` + `META_APP_SECRET` are configured. Fallback: `debug_token` `scopes` | `instagram_basic`, `instagram_manage_messages`, `pages_show_list`, and `pages_manage_metadata` are granted |
| Webhook subscription | `POST /{page_id}/subscribed_apps` (`subscribed_fields=messages,messaging_postbacks`) then `GET /{page_id}/subscribed_apps` | Meta accepts the Page subscription and lists a subscribed app with `messages` and `messaging_postbacks` (these are the Page-object fields shared with Messenger; the app-level `instagram` object subscribes to `messages`) |
| Webhook readiness | Local check | Public HTTPS callback, `META_APP_SECRET`, and verify token are configured |

The report records `verification_mode` as `page_node` or
`fallback_granular_and_subscription`, and `pages_read_engagement_absent` as a
boolean. Every fallback check is fail-closed: empty or foreign `target_ids`, a
`USER` token, a different App ID, a missing scope, a mismatched Instagram node,
a failed subscription or a failed `debug_token` call leave the binding
**Verification needed**. Every secret in the report is redacted and every
detail is bounded to 240 characters.

Verification **fails closed** with a typed `asset` error when:

- the Page has no linked Instagram Professional account (`instagram_not_linked`),
  for example when the Instagram account is still personal or not linked to the
  Page;
- the Page is linked to a different Instagram account than the saved `ig_id`
  (`instagram_mismatch`);
- the Page ID does not match Meta's response or the token belongs to another
  asset (`invalid_parameter` / `wrong_asset`).

The failing step shows the reason and next step, permissions and subscription
are skipped, and the binding stays **Verification needed**.

Only when all four pass does the binding become **Connected**.

### API surface

All endpoints are owner-only, derive the business from the signed-in session,
and answer with `Cache-Control: no-store`:

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/api/integrations/meta/instagram` | `GET` | Current binding (linked Page ID, `ig_id`), callback URL, verify token, honest readiness |
| `/api/integrations/meta/instagram/save` | `POST` | Validate and encrypt linked Page ID + Instagram account ID + Page access token |
| `/api/integrations/meta/instagram/verify` | `POST` | Run the live Graph checks and activate only when ready |
| `/api/meta/webhook` | `GET`/`POST` | Shared Meta verify handshake and signed event receiver |

## 4. Configure the Meta webhook

1. In the Meta App Dashboard open **Messenger → Messenger API settings →
   Webhooks** (or **Use cases → Messenger → Webhooks**).
2. Set **Callback URL** to the value shown in the panel:
   `<PUBLIC_BASE_URL>/api/meta/webhook`.
3. Set **Verify token** to the value shown in the panel (or your
   `META_WEBHOOK_VERIFY_TOKEN` if you prefer one operator-wide value).
4. Click **Verify and save**. Voice Now answers the `hub.challenge` GET
   handshake only when the token matches.
5. In the **Instagram** product's **Webhooks** settings, ensure the `instagram`
   object is subscribed to the `messages` field. Then subscribe the Page
   object to `messages` (the verification step `POST /{page_id}/subscribed_apps`
   does this for you, and reads it back).
6. Press **Verify connection** again if you changed the subscription.

Every `POST /api/meta/webhook` is verified against the raw body with
`X-Hub-Signature-256` (HMAC-SHA256 using the App secret). This signature check
is shared by Messenger and Instagram deliveries and is fail-closed: a missing,
malformed or wrong signature returns `403`, and no inbox rows are written.
Unknown or malformed payloads are ignored gracefully so Meta does not retry
the whole batch.

## 5. Runtime behavior to expect

### Conversation identity and deduplication

Instagram threads are keyed by the tuple
`(channel='instagram', asset_id=ig_account_id, peer_id=igsid)`; the stored
conversation id is `instagram:<ig_account_id>:<igsid>`. The `peer_id` in the
webhook is the Instagram-scoped ID (IGSID) of the customer, while the asset ID
is your Professional account (`ig_id`). This keeps two Instagram accounts on
one install separate and uses the same shared Meta-social seam as Messenger.

Inbound events are deduplicated by the platform `mid` (`message.mid`),
asset-scoped as `<ig_account_id>:<mid>`, in the adapter and by the Human Inbox's
idempotency key. A webhook retry that repeats the same `mid` does not create a
second message, AI reply or usage charge, and the same `mid` on two different
Instagram assets does not collide.

### Staff echoes

Meta webhooks include echoes of messages sent by the Professional account and
the app. Events with `message.is_echo == true`, or where the sender is the
Instagram business account (`sender.id == ig_id`), are treated as staff echoes:
the webhook notes them as an `unknown/echo` outcome and ignores them without
creating a Human Inbox message, and they **never** enter the AI auto-reply
path. The Human Inbox already stores the reply that Voice Now sent, so no
duplicate customer bubble or AI loop is created.

### 24-hour messaging window

Instagram standard replies are allowed only while the customer's last inbound
message is inside the 24-hour window.

- Inside the window, a staff or AI text reply is sent with
  `messaging_type: "RESPONSE"`.
- Outside the window (or when no inbound timestamp is known), Voice Now refuses
  the send locally with the typed result
  `status="template_required", error_code="window_closed"` and makes no Graph
  call. The Inbox API surfaces that as `409 official_window_closed`.
- If Meta itself rejects a send because the window closed (for example code
  `10` with subcode `2018278`, whether Meta sends the subcode as a number or a
  numeric string), the adapter maps it to the same typed result.

There is no message-tag or policy bypass in this MVP. If you need to re-open a
conversation outside 24 hours, the customer must message the account first, or
a future release must add an approved template/tag flow.

### Human handoff

The Instagram thread appears in **Human Inbox** with an **IG** badge,
inbound text, outbound replies, sanitized provider errors capped at 240
characters, and the normal **Take over / Return to AI / Close** controls. A
staff takeover or failed delivery moves the thread to `needs_human` with its
handoff reason. Provider errors never contain the Page access token, the
per-business verify token, or the App secret.

## 6. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Save says the token is invalid | Not an `EA[A-Z]…` token over 100 characters, or an App secret/verify token was pasted | Generate a Page access token and paste it again |
| Save returns `409` account already bound | Another business already owns that Instagram account ID | Use a different test Instagram Professional account or remove the old binding |
| Verify reports `pages_read_engagement_required` | Graph `400` / code `100` says the token lacks `pages_read_engagement`, and `META_APP_ID`/`META_APP_SECRET` are missing or invalid | Grant `pages_read_engagement` to the app (Ready for testing or App Review), or set `META_APP_ID` and `META_APP_SECRET` and recreate containers |
| Verify reports `debug_token_failed` | Wrong App secret, wrong App ID, or `debug_token` rejected the token | Set the App ID and App secret of the Meta app that issued this Page token, run `docker compose up -d`, and verify again |
| Verify reports `permissions_unverified` | The Page token cannot call `GET /me/permissions`, and `META_APP_ID`/`META_APP_SECRET` are missing or invalid | Set `META_APP_ID` and `META_APP_SECRET`, run `docker compose up -d`, then verify again |
| Verify reports `app_mismatch` | The saved App ID or token belongs to a different Meta app | Use a Page access token from the same app as `META_APP_ID` and `META_APP_SECRET` |
| Verify rejects `granular_scopes` or `instagram_mismatch` | The token targets a different Page or Instagram account, or `target_ids` is empty | Generate a new Page access token for this exact Page and Instagram account only, and check the saved `ig_id` is the Graph `instagram_business_account.id` |
| `GET /me/accounts` returns `[]` | New Pages Experience is not listed by Graph Explorer | Generate the Page token from **Messenger API Settings → Generate access tokens** instead |
| Meta rejects the Page ID or `ig_id` | A New Pages profile ID (`615…`) or Meta Business Suite `instagram-account-v2` asset ID was pasted | Use the classic Graph Page ID and the Graph `instagram_business_account.id` (`GET /{ig_id}?fields=id,username` can confirm the Instagram ID) |
| Verify says `instagram_not_linked` | The Instagram account is personal or not linked to the saved Page | Convert it to a Professional account, link it to the Page in Meta Business Suite, save and verify again |
| Verify says `instagram_mismatch` | The saved `ig_id` differs from the Instagram account linked to the Page | Copy the linked account ID from Meta Business Suite or link the correct account, then save and verify |
| Verify says the token belongs to another asset | A user token or another Page token was pasted | Generate a Page access token for the linked Page |
| Verify says missing permissions | The token lacks `instagram_basic`, `instagram_manage_messages`, `pages_show_list` or `pages_manage_metadata` | Grant the permissions, regenerate the Page token, save and verify |
| Verification never becomes Connected | `PUBLIC_BASE_URL` is not public HTTPS, `META_APP_SECRET` is unset, or the Page subscription failed | Set the values, run `docker compose up -d`, fix the subscription, then verify again |
| Meta webhook verify fails | Verify token in Meta differs from the panel value (or env fallback) | Copy the panel value into Meta and click Verify and save |
| Webhook POST always returns `403` | App secret missing or belongs to another Meta App | Put the real App secret in `META_APP_SECRET` and recreate containers |
| Inbound DM never appears | The Instagram object is not subscribed to `messages`, the Page subscription is missing, no binding is active, or the server cannot reach Meta | Press Verify connection, confirm both subscriptions, and send a real DM from a test account |
| Staff reply returns `409 official_window_closed` | More than 24 hours passed since the customer's last message | Ask the customer to send a new DM first |
| No AI reply, thread appears in Inbox | AI is paused/handoff or the agent is not configured | Open the thread; staff can still reply inside the window |
| `Graph rejected the message` | Meta rejected the send; the Inbox stores the sanitized Graph error code while the HTTP `502` response returns the bounded, redacted explanation | Read the provider error in the thread; tokens, app secret and verify token are redacted from the HTTP detail |

## 7. Owner checkpoint (real Page + Instagram Professional account required)

Everything above can be implemented and tested without real credentials:
signature checks, parsing, identity normalization, dedup, echo suppression,
24-hour window, mocked Graph verify/send and UI states are covered by automated
tests.

Connecting a **real Facebook Page and linked Instagram Professional account**
requires an owner checkpoint:

1. the owner creates/owns the Meta App, a test Facebook Page, and a test
   Instagram Professional account linked to that Page (separate from
   production WhatsApp assets and the production Instagram account);
2. the owner converts the test Instagram account to Professional, links it to
   the test Page in Meta Business Suite, and records the Page ID and
   `instagram_business_account.id` (classic Graph Page ID and Graph Instagram
   ID, not the `615…` profile ID or the Meta Business Suite asset ID);
3. the owner generates the real Page access token with `instagram_basic`,
   `instagram_manage_messages`, `pages_show_list` and `pages_manage_metadata`
   (preferably via **Messenger API Settings → Generate access tokens**) and
   approves the Page role/app access;
4. the owner sets the real `META_APP_ID`, `META_APP_SECRET` and public HTTPS
   `PUBLIC_BASE_URL` on a test install (or grants `pages_read_engagement` to
   the app so the primary Page node check can pass);
5. the owner saves and verifies the linked Page ID + `ig_id` + token in the
   Instagram DM panel, completes the Meta webhook Verify and save, then sends a
   real Instagram DM from a test customer account and a staff reply from the
   Human Inbox;
6. publishing the Meta App, App Review, or any live cutover remains a separate
   owner decision.

Wave 2 QA owns the live Instagram DM end-to-end run against that test Page and
Instagram Professional account and records the evidence; this repository never
stores real Page or Instagram credentials.

## Related

- [Connect Messenger with your own Meta Page](messenger-manual.md)
- [Finish the WhatsApp setup inside the app](whatsapp-manual.md)
- [Manual Meta app checklist](meta-app-checklist.md)
- [Privacy and data](privacy-and-data.md)

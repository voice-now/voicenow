# Set up WhatsApp with your own AI agent (Meta MCP)

Meta ships a **beta** MCP server that exposes WhatsApp Business Tools to an AI
agent. You can connect it in Claude Code/Desktop, ChatGPT or the Codex CLI/app,
ask it to configure your webhook, and keep using this self-hosted install. The
agent acts **as you**, with OAuth — Voice Now is not the MCP client and never
receives your Meta login.

This is an optional shortcut. The manual wizard on `/setup` (also in
**Settings → Channels**) still works exactly the same; nothing here is required
to run Voice Now.

Prefer not to run an MCP client at all? The same three things this agent does —
subscribing the app to the WABA, confirming the number, and reading the webhook
values — can be done from the dashboard's **Verify connection** action, which
calls Meta's Graph API from this install's backend. See
[`whatsapp-manual.md`](whatsapp-manual.md) for the in-app and the fully manual
routes.

## What the agent can and cannot do

| The agent can | The agent cannot |
| --- | --- |
| Configure the webhook callback URL and verify token | Read or store your Cloud API access token |
| Subscribe the WABA to the `messages` and `message_template_status_update` fields | Answer customer messages for you |
| List your WhatsApp accounts, phone numbers and templates | Receive events on our behalf |
| Send messages as your business | Replace this install's `/api/meta/webhook` endpoint |

Your agent only configures Meta to call **your** callback URL. Voice Now keeps
receiving and answering messages as before.

## Prerequisites

Meta requires the following (all from Meta's own WhatsApp Business Tools MCP
documentation):

- You hold the **MANAGE** role on the business in Meta Business Suite.
- You are an **admin** on a Meta app that has the WhatsApp product enabled.
- You accepted the **Cloud API Terms of Service** for that business.
- A supported MCP client: **Claude Code / Claude Desktop**, **ChatGPT**, or the
  **Codex CLI / Codex app**. Other clients are not supported today.
- This install is reachable from the public internet over **HTTPS**. Meta must
  be able to open `<your origin>/api/meta/webhook`.

The MCP server and its clients are in beta; Meta may change the menus, tool
names and requirements.

## 1. Copy the two values from the dashboard

Open **`/setup`** and find **“Set up with your AI agent (Meta MCP)”** under the
manual wizard.

1. **Callback URL** — computed from the origin you opened the dashboard on
   (or `PUBLIC_BASE_URL` when set). It looks like
   `https://your-domain.example/api/meta/webhook`.
2. **Verify token** — generated per business, masked by default. Reveal it and
   copy. **Rotate token** replaces it immediately; the old value stops
   working, so update Meta through your agent right after rotating.

If the panel warns that the install is on `localhost`, Meta cannot reach it.
Put the stack behind a public HTTPS domain (or a tunnel), set
`PUBLIC_BASE_URL=https://your-domain.example` in `.env`, restart the API, and
reload the dashboard.

The operator env value `META_WEBHOOK_VERIFY_TOKEN` keeps working as a fallback.
You do not need it when you use the per-business token, and you never need to
edit `.env` to make the MCP path work. Event delivery still requires
`META_APP_SECRET`, which is what validates Meta's `X-Hub-Signature-256` header.

## 2. Connect the MCP server

Server URL:

```text
https://mcp.facebook.com/whatsapp_business_tools
```

Add it as a remote/HTTP MCP server in your client, then approve the OAuth
prompt in the browser. The agent then sees your business as you.

Claude Code:

```bash
claude mcp add --transport http whatsapp_business_tools https://mcp.facebook.com/whatsapp_business_tools
```

Claude Desktop: **Settings → Connectors → Add custom connector**, paste the URL,
and sign in.

ChatGPT: **Settings → Connectors**, add a custom connector with the same URL,
and authorize it.

Codex CLI/app:

```toml
# ~/.codex/config.toml
[mcp_servers.whatsapp_business_tools]
url = "https://mcp.facebook.com/whatsapp_business_tools"
```

The exact menu or key name depends on your client version. If a client only
offers local (stdio) servers, use its remote-MCP option instead of wrapping this
URL in a local process.

## 3. Ask your agent

Paste these three prompts, in order. Replace `<CALLBACK_URL>` and
`<VERIFY_TOKEN>` with the values you copied; the dashboard's copy buttons for
the prompts already do that for you.

1. Configure the webhook and its fields:

   ```text
   Configure webhooks for my WhatsApp business with callback <CALLBACK_URL> and verify token <VERIFY_TOKEN>, and subscribe the messages and message_template_status_update fields.
   ```

2. Confirm the subscription:

   ```text
   Subscribe this WhatsApp account to webhooks.
   ```

3. Read back the account and number details:

   ```text
   List my WhatsApp accounts and phone numbers with their ids and status.
   ```

The agent should report the webhook as configured and return a WABA ID and a
phone number ID. If it asks you to approve an OAuth scope, approve
`whatsapp_business_management` (webhook + account management). Sending
messages additionally needs `whatsapp_business_messaging`.

## 4. Bring the values back into Voice Now

The manual wizard still writes the channel binding; the MCP path only
configures Meta. From your agent and Meta Business Suite collect:

| Value | Where it comes from |
| --- | --- |
| **App ID** | The Meta app dashboard (App settings → Basic) |
| **WABA ID** | Prompt 3's output, or WhatsApp Manager |
| **Phone Number ID** | Prompt 3's output, or WhatsApp Manager → Phone numbers |
| **System User access token** | Generated by **you** (next section) |

Enter them in the manual wizard on `/setup` (or **Settings → Channels**) and
save. Voice Now stores the access token encrypted with
`META_TOKEN_ENCRYPTION_KEY` and never returns it.

After saving, press **Verify connection** on the same page. Voice Now then
subscribes this app to the WABA itself, reads the number back from Meta, and
shows the callback URL and this business's verify token to paste into Meta — so
the MCP path and the in-app path agree instead of relying on what the agent
reported. Details, states and error meanings: [`whatsapp-manual.md`](whatsapp-manual.md).

### Generate a System User token

Meta's MCP guide exposes a **`whatsapp_biz_system_user_token`** deep link: ask
your agent for a system-user token and it returns a link straight into
Business Settings where you create or select the System User and approve the
token. If your client cannot open that link, do the same thing by hand:

1. Open **Business Settings → Users → System users** at
   <https://business.facebook.com/settings/system-users>.
2. Create (or select) a System User and assign it the Meta app and the
   WhatsApp Business Account.
3. Generate a token with `whatsapp_business_messaging` and
   `whatsapp_business_management`, choose an expiration, and copy it.

The token is shown once and is treated like a password:

- **You** paste it into the Voice Now wizard; Voice Now never asks Meta for a
  token on your behalf and the MCP agent never needs to see it.
- Do not commit it to Git, paste it into an issue, or send it in chat with the
  agent. If it leaks, revoke it in Business Settings and generate a new one.

## Troubleshooting

| Symptom | Likely cause |
| --- | --- |
| Meta says the callback URL could not be verified | The dashboard origin is `localhost`, the domain is not HTTPS, or `PUBLIC_BASE_URL` points somewhere else |
| Handshake fails after rotation | The agent still holds the old verify token; push the new one with prompt 1 |
| Webhook verifies but no messages arrive | `META_APP_SECRET` is missing, so `POST /api/meta/webhook` rejects the signature |
| The agent cannot see the business | Missing the MANAGE role on the business, or the app is not WhatsApp-enabled / Cloud API ToS not accepted |
| “Only the business owner can read the webhook setup values” | The MCP panel is owner-only; sign in as the business owner |

Related: [Bring your own Meta app](../../README.md#bring-your-own-meta-app) and
the deploy guides under [`docs/deploy/`](../deploy/README.md).

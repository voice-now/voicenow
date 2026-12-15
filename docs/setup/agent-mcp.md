# Finish WhatsApp setup from your own agent (VoiceNow MCP)

VoiceNow runs its own **MCP server** at `/api/mcp`. Your AI agent can connect to
it, Meta's beta **WhatsApp Business Tools** server
(`https://mcp.facebook.com/whatsapp_business_tools`) and Meta's
**Social Technologies** developer server (`https://mcp.facebook.com/devtools`)
at the same time: Meta gets the webhook configured and the WABA subscribed, and
VoiceNow finishes the binding and publishes the flow — one prompt, one
conversation.

This is an optional path. The manual wizard on `/setup` (also in
**Settings → Channels**) keeps working exactly as before.

## The rule that shapes this feature

Agent tool arguments are written to the agent's transcript and to the model
provider's logs. So:

**The WhatsApp access token is never a tool argument.**

Binding accepts ids only (`app_id`, `waba_id`, `phone_number_id`). When no access
token is stored yet, the tool refuses with an actionable message and returns a
**one-time link**. You open that link in the signed-in dashboard and paste the
token there. The token goes from your browser to VoiceNow, is encrypted with the
same `META_TOKEN_ENCRYPTION_KEY` scheme the BYO wizard uses, and is never
returned by a tool, echoed in a response, written to an audit row, or sent back
to the agent.

## Prerequisites

- A running VoiceNow install reachable by your agent.
- `PUBLIC_BASE_URL` set to the public origin of the dashboard (for example
  `https://voice.example.com`) so the webhook callback URL and the one-time links
  are absolute.
- `META_TOKEN_ENCRYPTION_KEY` set (see `.env.example`). Without it the one-time
  link page cannot store the token.
- You are signed in as the **business owner**: agent tokens, revocation and the
  token link page are owner-only.

## 1. Create an agent token

Dashboard → **Settings → Agents & API**.

1. Name the token after the client that will use it (`Claude Code`, `Codex`,
   `ChatGPT`). The name is for you; it is never shown to the agent.
2. Choose scopes:
   - `read` — webhook settings, channel status, conversation list, lead
     classification.
   - `channels:write` — bind WhatsApp, create a one-time token link, tag
     conversations.
   - `flows:publish` — publish the current agent flow draft.

   A new token gets `read` + `channels:write`. Add `flows:publish` only if you
   want the agent to publish without opening the dashboard.
3. Optionally set an expiry in days.
4. Copy the token. It is shown **once**; VoiceNow stores only its SHA-256 hash.
   Revoke it with the same panel at any time — the next request is refused.

## 2. Connect your agent

The endpoint is always:

```text
<public origin>/api/mcp
```

for example `https://voice.example.com/api/mcp`. It speaks **Streamable HTTP**
and requires `Authorization: Bearer vna_...` on every request. A request without
a valid token gets `401` and no data.

### Claude Code

```bash
claude mcp add --transport http voicenow https://voice.example.com/api/mcp \
  --header "Authorization: Bearer vna_your_token_here"
```

### Claude Desktop

**Settings → Connectors → Add custom connector**, or in
`~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "voicenow": {
      "type": "http",
      "url": "https://voice.example.com/api/mcp",
      "headers": { "Authorization": "Bearer vna_your_token_here" }
    }
  }
}
```

### Codex CLI / app

`~/.codex/config.toml`:

```toml
[mcp_servers.voicenow]
url = "https://voice.example.com/api/mcp"
bearer_token_env_var = "VOICENOW_AGENT_TOKEN"
```

Export `VOICENOW_AGENT_TOKEN=vna_your_token_here` in the shell that starts Codex
so the value stays out of the config file. Menu and key names differ between
client versions; if your version wants headers instead of an env var, use the
Claude Desktop shape above.

### Meta's WhatsApp Business Tools server

Keep the servers connected. Meta's server is the one that changes Meta's own
configuration:

```bash
claude mcp add --transport http whatsapp_business_tools \
  https://mcp.facebook.com/whatsapp_business_tools
```

Approve the OAuth prompt in the browser; the agent then acts as you on Meta.

### Meta's Social Technologies server

Meta also ships a broader developer-tools MCP server. It is useful for reading
your app and business configuration while you set WhatsApp up, but it does not
replace the WhatsApp Business Tools server: only that one subscribes the WABA
and confirms the phone number.

```bash
claude mcp add --transport http meta_social_technologies \
  https://mcp.facebook.com/devtools
```

Approve the OAuth prompt as you did for WhatsApp Business Tools. All three servers stay
independent: VoiceNow never receives your Meta login, and VoiceNow's own tools
never call Meta's MCP servers. Use the Social Technologies server only when you
want to inspect or manage Meta developer configuration in the same conversation;
the VoiceNow setup below needs the WhatsApp Business Tools server (OAuth) and
VoiceNow's `/api/mcp` (a VoiceNow agent token, never a Meta login).

## 3. One prompt for the whole setup

With VoiceNow and Meta's WhatsApp Business Tools connected, paste:

```text
Read VoiceNow's webhook settings, configure my Meta WhatsApp webhook with that
callback and verify token, subscribe messages, then bind WABA <WABA_ID> and
phone number <PHONE_NUMBER_ID> to VoiceNow, and finally publish the flow.
```

Replace the two ids with the values Meta's server lists (or that your agent
reports when you ask it to list your WhatsApp accounts).

What happens, step by step:

1. The agent calls `voicenow_webhook_settings` and gets the callback URL —
   `<public origin>/api/meta/webhook` — plus your tenant verify token.
2. It configures the same callback and verify token on Meta's server and
   subscribes the `messages` field.
3. It calls `voicenow_bind_whatsapp` with `app_id`, `waba_id` and
   `phone_number_id`. With no access token stored yet, the tool **refuses** and
   returns a link like
   `https://voice.example.com/connect/whatsapp-token#vnl_...`.
4. The agent shows you the link. Open it, paste your WhatsApp System User access
   token, and save. The link is single use and expires after 15 minutes
   (`MCP_TOKEN_LINK_TTL_MINUTES`).
5. The agent retries `voicenow_bind_whatsapp`. It is now bound, but not yet
   verified: ask the owner to open **Meta Setup** and press **Verify
   connection** so Meta accepts the token and webhook settings.
6. Call `voicenow_channel_status` to confirm `verified` and `provider_ready`
   are true, then `voicenow_publish_flow`, which promotes the current draft and
   returns only the resulting prompt length.

You never paste the access token into the chat with the agent.

## Tools and scopes

| Tool | Scope | What it does |
| --- | --- | --- |
| `voicenow_webhook_settings` | `read` | Callback URL for Meta and the tenant verify token |
| `voicenow_channel_status` | `read` | Bound channels, provider readiness, last inbound/outbound timestamps |
| `voicenow_list_conversations` | `read` | Bounded conversation list with a short preview, never full bodies |
| `voicenow_classify_lead_intent` | `read` | Classify one inbound message into a Sales Lite lead tag without writing it; requires `conversation_id`, optional `text` and `channel` |
| `voicenow_bind_whatsapp` | `channels:write` | Bind `app_id` + `waba_id` + `phone_number_id`; refuses with a one-time link without a stored token |
| `voicenow_token_link` | `channels:write` | Create a one-time link to paste the access token beforehand |
| `voicenow_set_lead_tag` | `channels:write` | Attach or clear a Sales Lite lead tag with optional JSON evidence |
| `voicenow_publish_flow` | `flows:publish` | Publish the current draft; returns the prompt length only |

A token without the tool's scope gets a refusal that names the missing scope;
no data is read. `tools/list` is static and carries no tenant data.

## Security model

- Tokens are shown once and stored as SHA-256 hashes, per business, with a name,
  optional expiry, scopes and an immediate revoke.
- Every tool call writes one audit row: tenant, tool, actor token id, outcome.
  No token material is ever part of it.
- Requests are rate limited per token (`MCP_RATE_LIMIT_PER_MINUTE`, default 60);
  the endpoint answers `429` with `Retry-After`.
- The MCP transport is stateless: each request is authenticated on its own, so
  two tokens can never share an MCP session.
- `/api/mcp` is exempt from the dashboard's Supabase-JWT middleware only because
  it authenticates the agent token itself before the transport runs.

## Troubleshooting

| Symptom | Likely cause |
| --- | --- |
| `401 {"detail": "missing bearer token"}` | The client is not sending `Authorization: Bearer vna_...` |
| `401 {"detail": "invalid or expired agent token"}` | Token revoked, expired, deleted business, or copied with a typo |
| Tool returns `isError` naming a scope | The token lacks that scope; add it in Settings and give the agent the new token |
| Tool says "No WhatsApp access token is stored" | Expected on first bind: open the link it returns and paste the token |
| Link page says "expired or was already used" | Links are single use and expire after 15 minutes; ask the agent for a new one |
| Callback URL points at `localhost` or an internal host | Set `PUBLIC_BASE_URL` and restart the API |
| `429 rate limit exceeded` | More than `MCP_RATE_LIMIT_PER_MINUTE` requests in a minute for that token |
| `500`/`503` from the endpoint | The MCP transport did not start (API log says `MCP transport not started`) or the database is unreachable |

Related: [Set up WhatsApp with Meta's own MCP server](whatsapp-mcp.md).

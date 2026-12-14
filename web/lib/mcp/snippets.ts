/**
 * Copyable MCP client snippets shared by `/start/model` Step 3 and the
 * `agent-tokens-panel` used in Settings.
 *
 * Three servers are always listed together: the VoiceNow server (bearer token)
 * and the two Meta-hosted servers, which authenticate with client-side OAuth
 * and therefore cannot be proxied by this install. The token is never stored
 * here; it is interpolated into the text the owner copies.
 */

import type { ProviderDestinationId } from '@/lib/model/providers';

export type McpClient =
  | 'claude-code'
  | 'claude-desktop'
  | 'codex'
  | 'cursor'
  | 'gemini-cli'
  | 'opencode-openclaw'
  | 'universal';

/** The five harness tabs the Step 3 wizard offers. */
export type HarnessId = 'universal' | 'claude-code' | 'codex' | 'gemini-cli' | 'opencode-openclaw';

export const HARNESS_IDS: readonly HarnessId[] = [
  'universal',
  'claude-code',
  'codex',
  'gemini-cli',
  'opencode-openclaw',
];

export const TOKEN_PLACEHOLDER = '<token>';

/** The two Meta-hosted MCP servers. They authenticate with client-side OAuth. */
export const META_MCP_SERVERS = {
  whatsapp_business_tools: 'https://mcp.facebook.com/whatsapp_business_tools',
  meta_social_technologies: 'https://mcp.facebook.com/devtools',
} as const;

/**
 * Which harness to preselect for a Step 1 destination. The wizard keeps
 * following the LLM choice until the person presses a harness tab themselves.
 */
export function defaultHarnessForProvider(providerId: ProviderDestinationId | string | null | undefined): HarnessId {
  switch (providerId) {
    case 'openai':
      return 'codex';
    case 'anthropic':
      return 'claude-code';
    case 'gemini':
      return 'gemini-cli';
    case 'opencode_go':
      return 'opencode-openclaw';
    default:
      return 'universal';
  }
}

/** The server config an MCP client needs, as copyable text per client. */
export function buildMcpClientSnippet(client: McpClient, endpointUrl: string, token = ''): string {
  const bearer = token || TOKEN_PLACEHOLDER;
  const voicenow = endpointUrl || `${'https://your-public-origin.example'}/api/mcp`;
  const { whatsapp_business_tools: whatsapp, meta_social_technologies: meta } = META_MCP_SERVERS;

  if (client === 'claude-code') {
    return [
      `claude mcp add --transport http voicenow ${voicenow} --header "Authorization: Bearer ${bearer}"`,
      `claude mcp add --transport http whatsapp_business_tools ${whatsapp}`,
      `claude mcp add --transport http meta_social_technologies ${meta}`,
    ].join('\n');
  }
  if (client === 'codex') {
    return [
      '[mcp_servers.voicenow]',
      `url = "${voicenow}"`,
      `http_headers = { Authorization = "Bearer ${bearer}" }`,
      '',
      '[mcp_servers.whatsapp_business_tools]',
      `url = "${whatsapp}"`,
      '',
      '[mcp_servers.meta_social_technologies]',
      `url = "${meta}"`,
    ].join('\n');
  }
  if (client === 'gemini-cli') {
    return [
      `gemini mcp add --transport http --header "Authorization: Bearer ${bearer}" voicenow ${voicenow}`,
      `gemini mcp add --transport http whatsapp_business_tools ${whatsapp}`,
      `gemini mcp add --transport http meta_social_technologies ${meta}`,
    ].join('\n');
  }
  if (client === 'opencode-openclaw') {
    return [
      `opencode mcp add voicenow --url ${voicenow} --header "Authorization=Bearer ${bearer}"`,
      `openclaw mcp add voicenow --url ${voicenow} --bearer "${bearer}"`,
      `hermes mcp add voicenow --url ${voicenow} --header "Authorization: Bearer ${bearer}"`,
    ].join('\n');
  }
  // Universal JSON, also used by Claude Desktop and Cursor: one shape every
  // JSON-configured MCP client accepts (`.mcp.json`, Cursor, Windsurf, Cline).
  return JSON.stringify(
    {
      mcpServers: {
        voicenow: {
          type: 'http',
          url: voicenow,
          headers: { Authorization: `Bearer ${bearer}` },
        },
        whatsapp_business_tools: { type: 'http', url: whatsapp },
        meta_social_technologies: { type: 'http', url: meta },
      },
    },
    null,
    2,
  );
}

/** One prompt that drives all three servers in order. */
export function buildWhatsAppSetupPrompt(template: string, endpointUrl: string, token = ''): string {
  return template
    .replaceAll('{endpoint}', endpointUrl)
    .replaceAll('{token}', token || TOKEN_PLACEHOLDER);
}

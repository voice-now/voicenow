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

export type AgentPromptCopy = {
  intro: string;
  serversHeading: string;
  restartNote: string;
  actionsHeading: string;
  setupTemplate: string;
  browserHeading?: string;
  browserNote?: string;
};

const ALL_HARNESS_ORDER: readonly HarnessId[] = [
  'claude-code',
  'codex',
  'universal',
  'gemini-cli',
  'opencode-openclaw',
];

/**
 * Build ONE self-contained prompt that instructs the user's agent (Claude Code,
 * Codex, Gemini CLI, OpenCode/OpenClaw/Hermes, or JSON-based MCP clients) to
 * register VoiceNow + both Meta MCP servers and run WABA/flow setup.
 */
export function buildAgentOneShotPrompt(
  copy: AgentPromptCopy,
  endpointUrl: string,
  token = '',
  preferredHarness: HarnessId = 'claude-code',
): string {
  const bearer = token || TOKEN_PLACEHOLDER;
  const voicenow = endpointUrl || `${'https://your-public-origin.example'}/api/mcp`;
  const originUrl = voicenow.replace(/\/api\/mcp\/?$/, '');
  const { whatsapp_business_tools: whatsapp, meta_social_technologies: meta } = META_MCP_SERVERS;

  const sections: Record<HarnessId, { title: string; body: string }> = {
    'claude-code': {
      title: 'Claude Code CLI',
      body: buildMcpClientSnippet('claude-code', voicenow, bearer),
    },
    codex: {
      title: 'Codex (~/.codex/config.toml)',
      body: buildMcpClientSnippet('codex', voicenow, bearer),
    },
    'gemini-cli': {
      title: 'Gemini CLI',
      body: buildMcpClientSnippet('gemini-cli', voicenow, bearer),
    },
    'opencode-openclaw': {
      title: 'OpenCode / OpenClaw / Hermes',
      body: [
        buildMcpClientSnippet('opencode-openclaw', voicenow, bearer),
        `Meta MCP URLs: whatsapp_business_tools=${whatsapp} , meta_social_technologies=${meta}`,
      ].join('\n'),
    },
    universal: {
      title: 'Universal MCP JSON (.mcp.json / Cursor / Claude Desktop)',
      body: buildMcpClientSnippet('universal', voicenow, bearer),
    },
  };

  const ordered: HarnessId[] = preferredHarness === 'universal'
    ? [...ALL_HARNESS_ORDER]
    : [preferredHarness, ...ALL_HARNESS_ORDER.filter((id) => id !== preferredHarness)];

  const setupSteps = copy.setupTemplate
    .replaceAll('{endpoint}/api/meta/webhook', `${originUrl}/api/meta/webhook`)
    .replaceAll('{endpoint}', voicenow)
    .replaceAll('{token}', bearer);

  const browserSection = copy.browserNote
    ? [
        '',
        ...(copy.browserHeading ? [copy.browserHeading] : []),
        copy.browserNote,
      ]
    : [];

  return [
    copy.intro,
    '',
    copy.serversHeading,
    ...ordered.flatMap((id) => [`[${sections[id].title}]`, sections[id].body, '']),
    copy.restartNote,
    '',
    copy.actionsHeading,
    setupSteps,
    ...browserSection,
  ].join('\n');
}

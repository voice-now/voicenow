/**
 * Copyable MCP client snippets shared by `/start/model` Step 3 and the
 * `agent-tokens-panel` used in Settings.
 *
 * `voicenow` (`/api/mcp` with bearer auth) works across every local harness.
 * The two Meta-hosted servers authenticate with client-side OAuth Dynamic
 * Client Registration and only accept Meta-supported clients out-of-the-box
 * (Claude Code, Claude Desktop, ChatGPT, Codex CLI/app; Cursor for devtools).
 * The token is never stored here; it is interpolated into the text copied.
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
    return `gemini mcp add --transport http --header "Authorization: Bearer ${bearer}" voicenow ${voicenow}`;
  }
  if (client === 'opencode-openclaw') {
    return [
      `opencode mcp add voicenow --url ${voicenow} --header "Authorization=Bearer ${bearer}"`,
      `openclaw mcp add voicenow --url ${voicenow} --bearer "${bearer}"`,
      `hermes mcp add voicenow --url ${voicenow} --header "Authorization: Bearer ${bearer}"`,
    ].join('\n');
  }
  if (client === 'claude-desktop' || client === 'cursor') {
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
  // Universal `.mcp.json` snippet: keep VoiceNow only because Meta OAuth
  // rejects unlisted clients unless manually configured with a custom App ID.
  return JSON.stringify(
    {
      mcpServers: {
        voicenow: {
          type: 'http',
          url: voicenow,
          headers: { Authorization: `Bearer ${bearer}` },
        },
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
 * Build ONE self-contained prompt that instructs the user's agent to register
 * MCP servers appropriately for its harness (3 servers for Meta-trusted clients
 * like Claude Code / Codex / Claude Desktop, `voicenow` only for unlisted CLI/JSON
 * harnesses) and execute or guide WhatsApp & flow setup.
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
      title: 'Gemini CLI (VoiceNow only)',
      body: buildMcpClientSnippet('gemini-cli', voicenow, bearer),
    },
    'opencode-openclaw': {
      title: 'OpenCode / OpenClaw / Hermes (VoiceNow only)',
      body: buildMcpClientSnippet('opencode-openclaw', voicenow, bearer),
    },
    universal: {
      title: 'Universal MCP JSON (.mcp.json - VoiceNow only)',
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
    '[Claude Desktop / Cursor (.mcp.json)]',
    buildMcpClientSnippet('claude-desktop', voicenow, bearer),
    '',
    copy.restartNote,
    '',
    copy.actionsHeading,
    setupSteps,
    ...browserSection,
  ].join('\n');
}

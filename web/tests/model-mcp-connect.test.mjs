/**
 * Focused contracts for the onboarding MCP disclosure, the shared token API and
 * the three-server client snippets.
 * Run: cd web && node --test web/tests/model-mcp-connect.test.mjs
 */
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { renderToStaticMarkup } from 'react-dom/server';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const React = require('react');
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function read(relative) {
  return readFileSync(path.join(ROOT, relative), 'utf8');
}

function load(relative, imports = {}) {
  const filename = path.join(ROOT, relative);
  const source = readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, (id) => {
    if (id in imports) return imports[id];
    if (id.startsWith('.')) {
      const target = path.resolve(path.dirname(filename), id);
      const resolved = existsSync(target) ? target : `${target}.ts`;
      return load(path.relative(ROOT, resolved), imports);
    }
    return require(id);
  });
  return evaluated.exports;
}

const tokenModule = load('lib/mcp/agent-tokens.ts', {
  '@/lib/api': { apiFetch: async () => ({}), ApiError: class extends Error {} },
});

const snippets = load('lib/mcp/snippets.ts');

const mcpUi = {
  react: React,
  'next/link': { default: ({ children, ...props }) => React.createElement('a', props, children) },
  'lucide-react': new Proxy({}, { get: () => () => null }),
  '@/components/ui/button': { Button: () => null },
  '@/lib/i18n/use-t': { useT: () => ({ t: { onboarding: { start: { mcp: { title: 'x', prompt: '' } } } } }) },
  '@/lib/api': { ApiError: class extends Error {} },
  '@/lib/mcp-endpoint': {
    isMcpEndpointUsable: () => true,
    resolveMcpEndpoint: () => ({ url: '', isPublic: true, isPlaceholder: false }),
  },
  '@/lib/mcp/agent-tokens': tokenModule,
  '@/lib/mcp/snippets': snippets,
};
const mcp = load('components/model/model-mcp-connect.tsx', mcpUi);

test('the MCP disclosure is a sibling, not a nested form', () => {
  const source = read('components/model/model-mcp-connect.tsx');
  assert.match(source, /<details/);
  assert.doesNotMatch(source, /<form/);
  assert.match(source, /listAgentTokens/);
  assert.match(source, /createAgentToken/);
  assert.match(source, /scopesForPreset/);
  assert.match(source, /expires_in_days: ONBOARDING_TOKEN_DAYS/);
  assert.match(source, /setToken\(''\)/);
  assert.match(source, /\/settings#set-agents/);
  assert.doesNotMatch(source, /localStorage|sessionStorage|document\.cookie|indexedDB/);
  assert.doesNotMatch(source, /console\.(log|info|debug|warn|error)/);
  assert.doesNotMatch(source, /Connected/);
  assert.match(source, /navigator\.clipboard/);
  assert.match(source, /isMcpEndpointUsable/);
  const snippetsSource = read('lib/mcp/snippets.ts');
  for (const server of ['whatsapp_business_tools', 'meta_social_technologies']) {
    assert.match(snippetsSource, new RegExp(server));
  }
  assert.match(snippetsSource, /https:\/\/mcp\.facebook\.com\/whatsapp_business_tools/);
  assert.match(snippetsSource, /https:\/\/mcp\.facebook\.com\/devtools/);
  assert.match(source, /from '@\/lib\/mcp\/snippets'/);

  const page = read('app/(auth)/start/model/page.tsx');
  assert.match(page, /StartModelWizard/);
  assert.doesNotMatch(page, /ModelMcpConnect|ModelSettingsForm|VoiceSetup/);
  const form = read('components/model/model-settings-form.tsx');
  assert.doesNotMatch(form, /ModelMcpConnect/);
  assert.doesNotMatch(form, /settings#set-agents/);
});

test('the shared token module keeps read-only as the default and offers the setup preset', () => {
  assert.equal(tokenModule.READ_ONLY_SCOPE, 'read');
  assert.equal(tokenModule.ONBOARDING_TOKEN_DAYS, 7);
  assert.deepEqual(tokenModule.READ_ONLY_SCOPE, 'read');
  assert.deepEqual(tokenModule.readOnlyScopes({ available_scopes: ['read', 'channels:write'] }), ['read']);
  assert.deepEqual(tokenModule.readOnlyScopes({ available_scopes: ['channels:write'] }), []);
  assert.deepEqual(tokenModule.readOnlyScopes(null), []);
  assert.deepEqual(
    tokenModule.setupScopes({ available_scopes: ['read', 'channels:write', 'flows:publish'] }),
    ['read', 'channels:write', 'flows:publish'],
  );
  assert.deepEqual(tokenModule.setupScopes({ available_scopes: ['read', 'channels:write'] }), []);
  assert.deepEqual(tokenModule.scopesForPreset({ available_scopes: ['read', 'channels:write', 'flows:publish'] }, 'read'), ['read']);
  assert.deepEqual(
    tokenModule.scopesForPreset({ available_scopes: ['read', 'channels:write', 'flows:publish'] }, 'setup'),
    ['read', 'channels:write', 'flows:publish'],
  );
  // The Settings panel is owned by AB-FE-CONSOLE in Wave 2; this branch only
  // owns the shared module it may import, so the export contract is what stays
  // pinned here.
  assert.equal(typeof tokenModule.listAgentTokens, 'function');
  assert.equal(typeof tokenModule.createAgentToken, 'function');
  assert.equal(typeof tokenModule.revokeAgentToken, 'function');
});

test('every client config names all three servers and a token placeholder', () => {
  const endpoint = 'https://vps8.example/api/mcp';
  const tokens = mcp.buildMcpClientSnippet('claude-code', endpoint);
  assert.match(tokens, /claude mcp add --transport http voicenow https:\/\/vps8\.example\/api\/mcp/);
  assert.match(tokens, /Bearer <token>/);
  assert.match(tokens, /whatsapp_business_tools https:\/\/mcp\.facebook\.com\/whatsapp_business_tools/);
  assert.match(tokens, /meta_social_technologies https:\/\/mcp\.facebook\.com\/devtools/);

  for (const client of ['claude-desktop', 'cursor']) {
    const config = JSON.parse(mcp.buildMcpClientSnippet(client, endpoint, 'vn_live_123'));
    assert.deepEqual(Object.keys(config.mcpServers).sort(), [
      'meta_social_technologies', 'voicenow', 'whatsapp_business_tools',
    ]);
    assert.equal(config.mcpServers.voicenow.url, endpoint);
    assert.equal(config.mcpServers.voicenow.headers.Authorization, 'Bearer vn_live_123');
    assert.equal(config.mcpServers.whatsapp_business_tools.type, 'http');
    assert.equal(config.mcpServers.meta_social_technologies.url, 'https://mcp.facebook.com/devtools');
  }

  const codex = mcp.buildMcpClientSnippet('codex', endpoint);
  assert.match(codex, /\[mcp_servers\.voicenow\]/);
  assert.match(codex, /\[mcp_servers\.whatsapp_business_tools\]/);
  assert.match(codex, /\[mcp_servers\.meta_social_technologies\]/);
  assert.match(codex, /Authorization = "Bearer <token>"/);
});

test('the five harness tabs cover universal, Claude, Codex, Gemini and OpenCode', () => {
  const endpoint = 'https://vps8.example/api/mcp';
  assert.deepEqual(snippets.HARNESS_IDS, [
    'universal', 'claude-code', 'codex', 'gemini-cli', 'opencode-openclaw',
  ]);
  assert.equal(snippets.defaultHarnessForProvider('openai'), 'codex');
  assert.equal(snippets.defaultHarnessForProvider('anthropic'), 'claude-code');
  assert.equal(snippets.defaultHarnessForProvider('gemini'), 'gemini-cli');
  assert.equal(snippets.defaultHarnessForProvider('opencode_go'), 'opencode-openclaw');
  for (const provider of ['minimax', 'deepseek', 'custom_openai', 'bundled_ollama', null]) {
    assert.equal(snippets.defaultHarnessForProvider(provider), 'universal');
  }

  const universal = JSON.parse(mcp.buildMcpClientSnippet('universal', endpoint, 'vn_live_123'));
  assert.deepEqual(Object.keys(universal.mcpServers), ['voicenow']);
  assert.equal(universal.mcpServers.voicenow.headers.Authorization, 'Bearer vn_live_123');

  const gemini = mcp.buildMcpClientSnippet('gemini-cli', endpoint);
  assert.match(gemini, /gemini mcp add --transport http --header "Authorization: Bearer <token>" voicenow https:\/\/vps8\.example\/api\/mcp/);
  assert.doesNotMatch(gemini, /whatsapp_business_tools|meta_social_technologies/);

  const opencode = mcp.buildMcpClientSnippet('opencode-openclaw', endpoint);
  assert.match(opencode, /opencode mcp add voicenow --url/);
  assert.match(opencode, /openclaw mcp add voicenow --url/);
  assert.match(opencode, /hermes mcp add voicenow --url/);
  assert.doesNotMatch(opencode, /whatsapp_business_tools|meta_social_technologies/);
});

test('the one-shot prompt drives webhook, WABA binding and publishing in order', () => {
  const template = 'endpoint {endpoint} token {token}';
  assert.equal(
    mcp.buildWhatsAppSetupPrompt(template, 'https://vps8.example/api/mcp'),
    'endpoint https://vps8.example/api/mcp token <token>',
  );
  assert.equal(
    mcp.buildWhatsAppSetupPrompt(template, 'https://vps8.example/api/mcp', 'vn_live_123'),
    'endpoint https://vps8.example/api/mcp token vn_live_123',
  );
  const en = load('lib/i18n/dictionaries/onboarding.en.ts').onboardingEn.start;
  for (const phrase of ['webhook', 'WABA', 'publish', 'meta_social_technologies', 'whatsapp_business_tools', 'voicenow']) {
    assert.match(en.mcp.prompt, new RegExp(phrase, 'i'), `prompt is missing ${phrase}`);
  }
  for (const tool of ['voicenow_channel_status', 'voicenow_bind_whatsapp', 'voicenow_publish_flow']) {
    assert.match(en.mcp.prompt, new RegExp(tool), `prompt is missing ${tool}`);
    assert.match(
      load('lib/i18n/dictionaries/onboarding.id.ts').onboardingId.start.mcp.prompt,
      new RegExp(tool),
      `ID prompt is missing ${tool}`,
    );
  }
  assert.match(en.mcp.prompt, /\{endpoint\}/);
  assert.match(en.mcp.prompt, /\{token\}/);
  assert.deepEqual(Object.keys(en.mcp).sort(), Object.keys(load('lib/i18n/dictionaries/onboarding.id.ts').onboardingId.start.mcp).sort());

  const combined = snippets.buildAgentOneShotPrompt(
    {
      intro: en.modelWizard.mcp.promptSetupIntro,
      serversHeading: en.modelWizard.mcp.promptServersHeading,
      restartNote: en.modelWizard.mcp.promptRestartNote,
      actionsHeading: en.modelWizard.mcp.promptActionsHeading,
      setupTemplate: en.mcp.prompt,
      browserHeading: en.modelWizard.mcp.promptBrowserHeading,
      browserNote: en.modelWizard.mcp.promptBrowserNote,
    },
    'https://vps8.example/api/mcp',
    'vn_live_987',
    'codex',
  );
  assert.match(combined, /claude mcp add --transport http voicenow https:\/\/vps8\.example\/api\/mcp/);
  assert.match(combined, /claude mcp add --transport http whatsapp_business_tools https:\/\/mcp\.facebook\.com\/whatsapp_business_tools/);
  assert.match(combined, /claude mcp add --transport http meta_social_technologies https:\/\/mcp\.facebook\.com\/devtools/);
  assert.match(combined, /\[mcp_servers\.voicenow\]/);
  assert.match(combined, /Authorization: Bearer vn_live_987/);
  assert.match(combined, /https:\/\/vps8\.example\/api\/meta\/webhook/);
  assert.doesNotMatch(combined, /\/api\/mcp\/api\/meta\/webhook/);
  assert.match(combined, /browser control or computer use/i);
  assert.match(combined, /after my approval/i);
  assert.match(combined, /chatgpt\.com or claude\.ai/i);
  assert.match(combined, /Claude Desktop \/ Cursor/);
  assert.match(combined, /Gemini CLI \(VoiceNow only\)/);
  assert.match(combined, /OpenCode \/ OpenClaw \/ Hermes \(VoiceNow only\)/);
  assert.doesNotMatch(combined, /Meta MCP URLs:/);
  assert.match(combined, /Meta OAuth rejects automatic client registration/i);
  assert.match(combined, /codex mcp login whatsapp_business_tools/);
  assert.match(combined, /codex mcp login meta_social_technologies/);
  assert.match(combined, /read-only child `codex exec` probe/i);
  assert.match(combined, /ask my explicit permission before/i);
  assert.match(combined, /claude mcp login whatsapp_business_tools/);
  assert.match(combined, /\/mcp` -> Authenticate/);
  assert.doesNotMatch(combined, /unset CLAUDECODE/i);
  assert.ok(combined.indexOf('[Codex') < combined.indexOf('[Claude Code CLI]'), 'preferred harness section comes first');

  const id = load('lib/i18n/dictionaries/onboarding.id.ts').onboardingId.start;
  const combinedId = snippets.buildAgentOneShotPrompt(
    {
      intro: id.modelWizard.mcp.promptSetupIntro,
      serversHeading: id.modelWizard.mcp.promptServersHeading,
      restartNote: id.modelWizard.mcp.promptRestartNote,
      actionsHeading: id.modelWizard.mcp.promptActionsHeading,
      setupTemplate: id.mcp.prompt,
      browserHeading: id.modelWizard.mcp.promptBrowserHeading,
      browserNote: id.modelWizard.mcp.promptBrowserNote,
    },
    'https://vps8.example/api/mcp',
    'vn_live_987',
    'claude-code',
  );
  assert.match(combinedId, /browser control atau computer use/i);
  assert.match(combinedId, /chatgpt\.com atau claude\.ai/i);
  assert.match(combinedId, /OAuth Meta menolak registrasi otomatis/i);
  assert.match(combinedId, /codex mcp login whatsapp_business_tools/);
  assert.match(combinedId, /child process read-only lewat `codex exec`/i);
  assert.match(combinedId, /minta izin eksplisit saya sebelum/i);
  assert.match(combinedId, /claude mcp login whatsapp_business_tools/);
  assert.match(combinedId, /\/mcp` -> Authenticate/);
  assert.doesNotMatch(combinedId, /unset CLAUDECODE/i);
  assert.match(id.modelWizard.mcp.promptLocalHint, /Claude Code[\s\S]*ChatGPT[\s\S]*Codex[\s\S]*Cursor/i);
  assert.match(en.modelWizard.mcp.promptLocalHint, /Claude Code[\s\S]*ChatGPT[\s\S]*Codex[\s\S]*Cursor/i);
  assert.match(id.modelWizard.mcp.voiceNowOnlyHint, /Claude Code[\s\S]*ChatGPT[\s\S]*Codex[\s\S]*Cursor/i);
  assert.match(en.modelWizard.mcp.voiceNowOnlyHint, /Claude Code[\s\S]*ChatGPT[\s\S]*Codex[\s\S]*Cursor/i);
});

test('the MCP disclosure renders its closed section without the API', () => {
  const en = load('lib/i18n/dictionaries/onboarding.en.ts').onboardingEn;
  const withCopy = load('components/model/model-mcp-connect.tsx', {
    ...mcpUi,
    '@/lib/i18n/use-t': { useT: () => ({ t: { onboarding: { start: { mcp: en.start.mcp } } } }) },
  }).ModelMcpConnect;
  const markup = renderToStaticMarkup(React.createElement(withCopy));
  assert.match(markup, /data-testid="mcp-connect"/);
  assert.match(markup, /<details/);
  assert.match(markup, /VoiceNow &amp; Meta MCP/);
  assert.doesNotMatch(markup, /<form/);
});

test('the endpoint resolver hides a non-public loopback origin', () => {
  const { resolveMcpEndpoint } = load('lib/mcp-endpoint.ts');
  const loopback = resolveMcpEndpoint({ browserOrigin: 'http://localhost:3000' });
  assert.equal(loopback.isPublic, false);
  const https = resolveMcpEndpoint({ browserOrigin: 'https://app.example' });
  assert.equal(https.isPublic, true);
  const fixture = resolveMcpEndpoint({
    endpoint: 'https://mcp.preview.example/api/mcp',
    originConfigured: true,
    browserOrigin: 'https://console.example.com',
  });
  assert.equal(fixture.url, 'https://mcp.preview.example/api/mcp');
  assert.equal(fixture.isPublic, true);
  const { isMcpEndpointUsable } = load('lib/mcp-endpoint.ts');
  assert.equal(isMcpEndpointUsable(null), false);
  assert.equal(isMcpEndpointUsable({ url: 'x', isPublic: false, isPlaceholder: false }), false);
  assert.equal(isMcpEndpointUsable({ url: 'x', isPublic: true, isPlaceholder: true }), false);
  assert.equal(isMcpEndpointUsable({ url: 'x', isPublic: true, isPlaceholder: false }), true);
});

test('Anthropic is a dormant preset branch, not an injected provider', () => {
  const form = read('components/model/model-settings-form.tsx');
  assert.match(form, /preset\.id === 'anthropic'/);
  assert.match(form, /preset\.id === 'openai'/);
  assert.doesNotMatch(form, /anthropicPreset/);
  const en = load('lib/i18n/dictionaries/onboarding.en.ts').onboardingEn.start;
  const id = load('lib/i18n/dictionaries/onboarding.id.ts').onboardingId.start;
  assert.equal(en.modelProviders.anthropic.name, 'Anthropic');
  assert.equal(id.modelProviders.anthropic.name, 'Anthropic');
  assert.match(en.modelRemoteDisclosure, /\{provider\} receives/);
  assert.match(id.modelRemoteDisclosure, /\{provider\} menerima/);
  assert.match(en.modelKeyLabel, /\{provider\}/);
});

/**
 * First-run completion and the persistent AI Model settings surface.
 *
 * These are source-contract tests: the pages are client components whose
 * behaviour lives in effects, so the assertions pin the wiring that must not
 * drift (no consent write, one shared form, one owner API client) and the copy
 * keys both surfaces render.
 *
 * Run: cd web && node --test tests/model-settings.test.mjs
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function read(relative) {
  return readFileSync(path.join(ROOT, relative), 'utf8');
}

function load(relative, imports = {}) {
  const filename = path.join(ROOT, relative);
  const source = readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, (id) => (
    id in imports ? imports[id] : require(id)
  ));
  return evaluated.exports;
}

test('first-run completion comes from setup progress, not a consent row', () => {
  const source = read('lib/start/tenant.ts');
  assert.doesNotMatch(source, /from\('consents'\)/);
  assert.match(source, /onboarding_step/);
  assert.match(source, /step >= 5/);
});

test('completion accepts setup progress and published installs only', () => {
  const { hasCompletedStart } = load('lib/start/tenant.ts', {
    '@/lib/supabase': { getSupabase: () => ({}) },
  });
  const draft = (step) => ({ status: 'draft', agent_config: { onboarding_step: step } });
  assert.equal(hasCompletedStart(draft(1)), false);
  assert.equal(hasCompletedStart(draft(5)), true);
  assert.equal(hasCompletedStart({ status: 'active', agent_config: null }), true);
  assert.equal(hasCompletedStart({ status: 'draft', config_published_at: '2026-12-01T00:00:00Z', agent_config: null }), true);
});

test('the legacy consent URL resolves without recording consent', () => {
  const source = read('app/(auth)/start/consent/page.tsx');
  assert.doesNotMatch(source, /recordConsent|ConsentCard|inboxDisclosure/);
  assert.match(source, /router\.replace/);
  assert.match(source, /'\/dashboard'/);
  assert.match(source, /'\/start\/model'/);
  assert.doesNotMatch(source, /const target = destination/);
});

test('the WhatsApp connect surface keeps a scoped consent gate', () => {
  const page = read('app/(app)/connect/page.tsx');
  assert.match(page, /ConnectFlow/);
  const source = read('components/onboarding/connect-flow.tsx');
  assert.match(source, /ConsentDialog/);
  assert.match(source, /hasCurrentWhatsAppConsent/);
  assert.match(source, /router\.push\(declineTo\)/);
  assert.match(source, /declineTo = '\/dashboard'/);
});

test('the connect consent check compares the current policy tuple and fails closed', async () => {
  const policy = { consent_version: 'c1', terms_version: 'v1', privacy_version: 'v1' };
  const withRow = (row, policyOk = true) => load('lib/start/consent.ts', {
    '@/lib/policy': { readPolicy: async () => (policyOk
      ? { ok: true, result: { policy, source: 'api' } }
      : { ok: false, failure: { kind: 'unreachable' } }) },
    '@/lib/supabase': {
      getSupabase: () => ({
        from: () => ({
          select: () => ({
            eq: () => ({ eq: () => ({ eq: () => ({ order: () => ({ limit: async () => ({ data: row ? [row] : [], error: null }) }) }) }) }),
          }),
        }),
      }),
    },
  }).hasCurrentWhatsAppConsent;
  assert.equal(await withRow({ doc_version: 'c1', terms_version: 'v1', privacy_version: 'v1' })('t1', 'u1'), true);
  assert.equal(await withRow({ doc_version: 'c1', terms_version: 'v0', privacy_version: 'v1' })('t1', 'u1'), false);
  assert.equal(await withRow({ doc_version: 'c1', terms_version: 'v1', privacy_version: 'v1' }, false)('t1', 'u1'), false);
});

test('the template step always opens the model choice, even when a model is ready', () => {
  const source = read('app/(auth)/start/template/page.tsx');
  assert.doesNotMatch(source, /fetchModelStatus|isModelReady|markModelStep/);
  assert.doesNotMatch(source, /\/start\/consent/);
  assert.match(source, /router\.push\('\/start\/model'\)/);
});

test('the model step uses the 3-substep wizard and lands on the WhatsApp step', () => {
  const source = read('app/(auth)/start/model/page.tsx');
  assert.match(source, /StartModelWizard/);
  assert.match(source, /'\/start\/whatsapp'/);
  assert.match(source, /markModelStep/);
  assert.doesNotMatch(source, /\/start\/consent/);
  assert.doesNotMatch(source, /ModelSettingsForm|VoiceSetup|ModelMcpConnect/);
  const wizard = read('components/start/model-wizard/start-model-wizard.tsx');
  assert.match(wizard, /saveModelSetup/);
  assert.match(wizard, /testModelSetup/);
  assert.match(wizard, /saveVoiceCall/);
  assert.match(wizard, /fetchModelCatalog/);
});

test('settings has a persistent AI Model section that shares the form', () => {
  const source = read('app/(app)/settings/page.tsx');
  assert.match(source, /id="set-model"/);
  assert.match(source, /<ModelSettingsForm variant="settings" \/>/);
  assert.match(source, /<VoiceSetup \/>/);
  assert.match(source, /'model'/);
  assert.match(source, /set-model/);
  assert.match(source, /actor\?\.role === 'owner'/);
});

test('the dashboard shows one AI Model status card linking to settings', () => {
  const dashboard = read('app/(app)/dashboard/page.tsx');
  assert.match(dashboard, /ModelStatusCard/);
  const card = read('components/model/model-status-card.tsx');
  assert.match(card, /\/settings#set-model/);
  assert.match(card, /fetchModelStatus|useModelStatus/);
});

test('the shared model form tests the endpoint and keeps the key out of the browser store', () => {
  const source = read('components/model/model-settings-form.tsx');
  assert.match(source, /testModelSetup/);
  assert.match(source, /saveModelSetup/);
  assert.match(source, /type="password"/);
  assert.match(source, /autoComplete="new-password"/);
  assert.doesNotMatch(source, /localStorage|sessionStorage|document\.cookie|indexedDB/);
  assert.match(source, /modelTest/);
  assert.match(source, /modelRemoteDisclosure/);
  assert.match(source, /modelSources/);
  assert.match(source, /modelContinue/);
  assert.match(source, /modelChange/);
  assert.doesNotMatch(source, /modelAgentHint/);
  assert.doesNotMatch(source, /modelAgentLink/);
  assert.doesNotMatch(source, /settings#set-agents/);
  assert.match(source, /modelErrorModel/);
  assert.match(source, /aria-describedby=\{modelDescribedBy\}/);
  assert.match(source, /variant === 'settings'[\s\S]*modelHelp/);
  assert.match(source, /copy\.modelKeyLabel\.replace\('\{provider\}'/);
  assert.match(source, /preset\.id === 'anthropic'/);
  assert.match(source, /modelRemoteDisclosure\.replace\('\{provider\}'/);
  assert.match(source, /variant === 'settings'[\s\S]*modelSources/);
});

test('the new copy keys exist in both onboarding dictionaries', () => {
  const en = load('lib/i18n/dictionaries/onboarding.en.ts').onboardingEn;
  const id = load('lib/i18n/dictionaries/onboarding.id.ts').onboardingId;
  const keys = [
    'modelContinue',
    'modelChange',
    'modelCancel',
    'modelTest',
    'modelTesting',
    'modelTestOk',
    'modelTestFailed',
    'modelSaveSettings',
    'modelSaved',
    'modelSources',
    'modelRemoteDisclosure',
    'modelSourceLabel',
    'modelSourceOperator',
    'modelSourceSaved',
    'modelSourceBundled',
    'modelSourceNone',
    'modelStateVerified',
    'modelStateNotConfigured',
    'modelStateUnreachable',
    'modelStateLoading',
    'modelStateInvalidKey',
    'modelStateModelMissing',
    'modelReadOnly',
    'whatsappTitle',
    'redirectTitle',
    'redirectLead',
  ];
  for (const key of keys) {
    assert.equal(typeof en.start[key], 'string', `missing EN ${key}`);
    assert.equal(typeof id.start[key], 'string', `missing ID ${key}`);
  }
  // The MCP disclosure and voice credentials are nested groups on this branch.
  const mcpKeys = [
    'title', 'loading', 'endpointLabel', 'copy', 'copied', 'copyFailed',
    'createReadOnly', 'createSetup', 'creating', 'readOnlyExpiry', 'tokenOnce',
    'copyToken', 'revoke', 'openSettings', 'unavailable', 'ownerOnly',
    'loadFailed', 'createFailed', 'retry', 'tokenName', 'setupTokenName',
    'scopeTitle', 'scopeRead', 'scopeReadDesc', 'scopeSetup', 'scopeSetupDesc',
    'scopeUnavailable', 'snippetsTitle', 'clientClaudeCode', 'clientClaudeDesktop',
    'clientCodex', 'clientCursor', 'copySnippet', 'promptTitle', 'promptLead',
    'copyPrompt', 'publicWebhookNote',
  ];
  for (const key of mcpKeys) {
    assert.equal(typeof en.start.mcp[key], 'string', `missing EN mcp.${key}`);
    assert.equal(typeof id.start.mcp[key], 'string', `missing ID mcp.${key}`);
  }
  // The one-shot prompt is one copyable string, in both languages.
  assert.equal(typeof en.start.mcp.prompt, 'string');
  assert.equal(typeof id.start.mcp.prompt, 'string');
  const voiceKeys = [
    'title', 'loading', 'loadFailed', 'retry', 'storageMissing', 'notesTitle',
    'callsTitle', 'active', 'ready', 'off', 'notesToggle', 'whatsappCall',
    'webCall', 'architecture', 'cascade', 'speechToSpeech', 'provider', 'model',
    'voiceLabel', 'apiKey', 'keySaved', 'chatModel', 'custom', 'stt', 'tts',
    'llm', 'saveNotes', 'saveCalls', 'saving', 'saved', 'saveFailed', 'select',
    'transportPending', 'transportReady', 'transportOff',
  ];
  for (const key of voiceKeys) {
    assert.equal(typeof en.start.voice[key], 'string', `missing EN voice.${key}`);
    assert.equal(typeof id.start.voice[key], 'string', `missing ID voice.${key}`);
  }
  assert.equal(typeof en.connect.gateError, 'string');
  assert.equal(typeof id.connect.gateError, 'string');
});

test('the first view is one concise task and keeps advanced copy in Settings', () => {
  const en = load('lib/i18n/dictionaries/onboarding.en.ts').onboardingEn.start;
  const id = load('lib/i18n/dictionaries/onboarding.id.ts').onboardingId.start;
  assert.equal(en.modelTitle, 'Chat & Inbox model');
  assert.equal(en.modelContinue, 'Continue');
  assert.equal(en.modelChange, 'Change');
  assert.equal(en.modelSkip, 'Skip for now');
  assert.match(en.modelErrorModel, /exact model name/);
  assert.match(en.modelKeyLabel, /\{provider\}/);
  assert.match(en.modelRemoteDisclosure, /\{provider\} receives/);
  assert.equal(en.modelProviders.anthropic.name, 'Anthropic');
  assert.equal('modelAgentHint' in en, false);
  assert.match(en.modelHelp, /exact model name/);
  // The owner-facing MCP disclosure is one collapsed group, not a second page.
  assert.equal(en.mcp.title, 'VoiceNow & Meta MCP');
  assert.equal(en.mcp.createReadOnly, 'Create read-only token');
  assert.match(en.mcp.readOnlyExpiry, /7 days/);
  assert.match(en.mcp.snippetsTitle, /three servers/);
  assert.match(en.mcp.promptLead, /registers the webhook/);
  // Voice copy says plainly that live calling media is not on yet.
  assert.equal(en.voice.title, 'Voice AI credentials');
  assert.match(en.voice.transportOff, /media transport/);
  assert.match(en.voice.transportPending, /not active yet/);
  assert.equal(en.whatsappTitle, 'Connect WhatsApp');
  assert.equal(id.modelTitle, 'Model chat & Inbox');
  assert.equal(id.modelContinue, 'Lanjut');
  assert.equal(id.voice.title, 'Kredensial suara');
  assert.equal(id.whatsappTitle, 'Hubungkan WhatsApp');
});

test('the MCP action uses the real owner settings route and destination how-to', () => {
  const mcp = read('components/model/model-mcp-connect.tsx');
  assert.match(mcp, /\/settings#set-agents/);
  assert.doesNotMatch(mcp, /modelAgentHint/);
  assert.match(mcp, /listAgentTokens/);
  assert.match(mcp, /createAgentToken/);
  assert.match(mcp, /scopesForPreset|readOnlyScopes/);
  assert.match(mcp, /setupScopes/);
  // Draft owners can open the console: the app layout has no onboarding redirect,
  // and AuthGate only checks that a session exists.
  const layout = read('app/(app)/layout.tsx');
  assert.doesNotMatch(layout, /redirect\(['"]\/start/);
  const settings = read('app/(app)/settings/page.tsx');
  assert.match(settings, /id="set-agents"/);
  assert.match(settings, /AgentTokensPanel/);
  const panel = read('components/settings/agent-tokens-panel.tsx');
  assert.match(panel, /Streamable HTTP MCP/);
  assert.match(panel, /copyValue/);
  // Settings carries one compact three-server bundle, not a second wizard.
  assert.match(panel, /buildMcpClientSnippet/);
  assert.match(panel, /mcp-client-bundle/);
  for (const label of ['Claude Code', 'Claude Desktop', 'Codex CLI', 'Cursor JSON']) {
    assert.match(panel, new RegExp(label), `${label} must stay a bundle choice`);
  }
});

test('the dashboard model card copy exists in both dictionaries', () => {
  const en = load('lib/i18n/dictionaries/dashboard.en.ts').dashboardEn;
  const id = load('lib/i18n/dictionaries/dashboard.id.ts').dashboardId;
  for (const key of ['modelTitle', 'modelSub', 'modelManage', 'modelSetUp', 'modelLoading', 'modelError']) {
    assert.equal(typeof en.v3[key], 'string', `missing EN v3.${key}`);
    assert.equal(typeof id.v3[key], 'string', `missing ID v3.${key}`);
  }
});

test('the connect gate fails closed and keeps the routing decisions', async () => {
  const { resolveConnectGate } = load('lib/start/connect-gate.ts');
  const session = (id = 'u1') => async () => ({ data: { session: { user: { id } } }, error: null });
  const deps = (overrides = {}) => ({
    getSession: session(),
    loadTenant: async () => ({ id: 't1' }),
    hasConsent: async () => true,
    teamRole: async () => 'owner',
    ...overrides,
  });

  assert.deepEqual(await resolveConnectGate(deps()), {
    status: 'ready', tenantId: 't1', consentCurrent: true,
  });
  assert.deepEqual(await resolveConnectGate(deps({ hasConsent: async () => false })), {
    status: 'ready', tenantId: 't1', consentCurrent: false,
  });
  // A returned auth error and a rejected auth read are both "unreadable", not "signed out".
  assert.deepEqual(
    await resolveConnectGate(deps({ getSession: async () => ({ data: { session: { user: { id: 'u1' } } }, error: new Error('auth down') }) })),
    { status: 'error' },
  );
  assert.deepEqual(
    await resolveConnectGate(deps({ getSession: async () => { throw new Error('network'); } })),
    { status: 'error' },
  );
  // Only a confirmed empty session redirects to login.
  assert.deepEqual(
    await resolveConnectGate(deps({ getSession: async () => ({ data: { session: null }, error: null }) })),
    { status: 'redirect', to: '/login' },
  );
  // A tenant read failure is retryable, not a missing workspace.
  assert.deepEqual(
    await resolveConnectGate(deps({ loadTenant: async () => { throw new Error('db'); } })),
    { status: 'error' },
  );
  assert.deepEqual(
    await resolveConnectGate(deps({ loadTenant: async () => null, teamRole: async () => 'staff' })),
    { status: 'redirect', to: '/dashboard' },
  );
  assert.deepEqual(
    await resolveConnectGate(deps({ loadTenant: async () => null, teamRole: async () => null })),
    { status: 'redirect', to: '/start' },
  );
  // A consent read rejection still shows the notice.
  assert.deepEqual(
    await resolveConnectGate(deps({ hasConsent: async () => { throw new Error('rls'); } })),
    { status: 'ready', tenantId: 't1', consentCurrent: false },
  );
});

test('the shared connect flow retries a failed bootstrap and withholds the wizard', () => {
  const page = read('app/(app)/connect/page.tsx');
  assert.match(page, /ConnectFlow/);
  assert.match(page, /fromStart/);
  const source = read('components/onboarding/connect-flow.tsx');
  assert.match(source, /resolveConnectGate/);
  assert.match(source, /catch \{[\s\S]*next = \{ status: 'error' \}/, 'an unexpected throw still lands on the retry screen');
  assert.match(source, /function retry/);
  assert.match(source, /gate\.status === 'error'/);
  assert.match(source, /gate\.status !== 'ready'/);
  assert.match(source, /hasCurrentWhatsAppConsent/);
  const wizard = source.indexOf('<ConnectWizard');
  assert.ok(wizard > 0, 'the ready branch renders the wizard');
  assert.ok(source.indexOf("gate.status !== 'ready'") < wizard, 'the wizard only renders after the gate is ready');
});

test('WhatsApp stays in the onboarding shell without a new stored step id', () => {
  const page = read('app/(auth)/start/whatsapp/page.tsx');
  assert.match(page, /StartShell/);
  assert.match(page, /ConnectFlow/);
  assert.match(page, /embedded/);
  assert.match(page, /fromStart/);
  assert.doesNotMatch(page, /onboarding_step|markModelStep/);
  const flow = read('components/onboarding/connect-flow.tsx');
  assert.match(flow, /ConnectWizard/);
  assert.match(flow, /ConsentDialog/);
  assert.match(flow, /declineTo/);
  const model = read('app/(auth)/start/model/page.tsx');
  assert.match(model, /router\.push\('\/start\/whatsapp'\)/);
  assert.match(model, /markModelStep/);
  assert.match(model, /StartModelWizard/);
  assert.doesNotMatch(model, /VoiceSetup/);
  const wizard = read('components/onboarding/connect-wizard.tsx');
  assert.match(wizard, /embedded/);
});

test('the voice section names both transports honestly and keeps keys out of browser storage', () => {
  const voice = read('components/start/voice-setup.tsx');
  assert.match(voice, /t\.onboarding\.start\.voice/);
  assert.match(voice, /transportPending/);
  assert.match(voice, /transportReady/);
  assert.match(voice, /transportOff/);
  assert.match(voice, /isCallTransportReady/);
  assert.doesNotMatch(voice, /localStorage\.(?:set|get)Item|sessionStorage\.(?:set|get)Item|document\.cookie\s*=|indexedDB\.open/);
  // Step 3 keeps calls only; Settings remains the one surface with voice notes.
  const model = read('app/(auth)/start/model/page.tsx');
  assert.doesNotMatch(model, /VoiceSetup/);
  assert.doesNotMatch(model, /onboarding_step\s*=\s*6|onboarding_step\s*=\s*7/);
  const step = read('components/start/model-wizard/voice-call-step.tsx');
  assert.doesNotMatch(step, /saveVoiceNote|notesToggle/);
  assert.match(step, /onToggle/);
  const settings = read('app/(app)/settings/page.tsx');
  assert.match(settings, /<VoiceSetup \/>/);
});

test('the model loading state keeps a skip escape without claiming readiness', () => {
  const form = read('components/model/model-settings-form.tsx');
  const loadingBlock = form.slice(form.indexOf('if (loading)'), form.indexOf('if (loadFailed'));
  assert.match(loadingBlock, /copy\.modelSkip/);
  assert.match(loadingBlock, /variant === 'onboarding'/);
  assert.doesNotMatch(loadingBlock, /verified|ready|configured/i);
  const page = read('app/(auth)/start/model/page.tsx');
  assert.match(page, /advancingRef\.current/);
  assert.match(page, /markModelStep/);
});

test('settings keeps the model section owner-only without a setState effect or tabs', () => {
  const source = read('app/(app)/settings/page.tsx');
  const nav = read('components/app-shell/settings-nav-pane.tsx');
  assert.doesNotMatch(source, /if \(!canManageModel && active === 'model'\) setActive/);
  assert.match(source, /const section = active === 'model' && !canManageModel \? 'business' : active/);
  // Tab-free Settings: Panel 2 vertical navigation, active section only in Panel 3.
  assert.doesNotMatch(source, /from '@\/components\/ui\/tabs'/);
  assert.doesNotMatch(source, /TabsList|TabsTrigger|TabsContent/);
  assert.match(source, /\{section === 'model' && \(/);
  assert.match(source, /id="set-model"/);
  assert.doesNotMatch(source, /\.settings-nav\b/, 'legacy .settings-nav left rail CSS must not return');
  assert.match(source, /actor\?\.role === 'owner'/);
  assert.match(source, /if \(canManageModel\) \{/);
  assert.match(nav, /export function SettingsNavPane/);
  assert.match(nav, /queryKey: \['team-self'\]/);
  assert.match(nav, /vn-settings-section/);
  assert.match(nav, /'model'/);
});

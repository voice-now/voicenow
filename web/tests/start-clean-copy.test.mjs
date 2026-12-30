/**
 * Clean microcopy in the first-run auth and onboarding screens.
 *
 * These assertions pin the review outcome: the small helper sentences that
 * repeated the heading or the field label are gone, while the copy that carries
 * real meaning (verification checks, technical details, invite notes, phone
 * validation, transport honesty) stays.
 *
 * Run: cd web && node --test web/tests/start-clean-copy.test.mjs
 */
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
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

function load(relative) {
  const filename = path.join(ROOT, relative);
  const source = readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, (id) => {
    if (id.startsWith('.')) {
      const target = path.resolve(path.dirname(filename), id);
      const resolved = existsSync(target) ? target : `${target}.ts`;
      return load(path.relative(ROOT, resolved));
    }
    return require(id);
  });
  return evaluated.exports;
}

const en = load('lib/i18n/dictionaries/onboarding.en.ts').onboardingEn;
const id = load('lib/i18n/dictionaries/onboarding.id.ts').onboardingId;

// ---------------------------------------------------------------------------
// Login + first-run banner
// ---------------------------------------------------------------------------

test('the login card drops the repeated footnote and the sign-in lead', () => {
  const login = read('app/(auth)/login/page.tsx');
  assert.doesNotMatch(login, /firstRunCopy\.footnote/);
  assert.doesNotMatch(login, /firstRunCopy\.signInLead/);
  assert.doesNotMatch(login, /footnote=\{tl\.trust\}/);
  assert.doesNotMatch(login, /<CardDescription>\{tl\.subtitle\}<\/CardDescription>/);
  // Kept on purpose: the one-line prospect, the step trail and the banner slot.
  assert.match(login, /firstRunCopy\.lead/);
  assert.match(login, /<AuthStepLine/);
  assert.match(login, /FirstRunBannerSlot/);
});

test('the first-run banner keeps the checks and technical details, not the filler', () => {
  const banner = read('components/onboarding/first-run-banner.tsx');
  assert.doesNotMatch(banner, /b\.checksLabel/);
  assert.doesNotMatch(banner, /b\.next/);
  assert.doesNotMatch(banner, /providerLabels|openaiCompat/);
  assert.doesNotMatch(banner, /row\.detail/);
  assert.match(banner, /b\.title/);
  assert.match(banner, /b\.action/);
  assert.match(banner, /b\.checks\.database/);
  assert.match(banner, /b\.technical\.summary/);
  assert.doesNotMatch(JSON.stringify(en.wizard.banner), /checksLabel|openaiCompat|"next"/);
});

// ---------------------------------------------------------------------------
// Signup
// ---------------------------------------------------------------------------

test('signup keeps one heading and drops the subtitle and email hint', () => {
  const signup = read('app/(auth)/signup/page.tsx');
  assert.doesNotMatch(signup, /\{ts\.subtitle\}/);
  assert.doesNotMatch(signup, /\{ts\.emailHint\}/);
  assert.doesNotMatch(signup, /emailHint/);
  // Real states stay: blocked copy, invite/staff notes and field validation.
  assert.match(signup, /blockedMessage/);
  assert.match(signup, /ts\.inviteNote/);
  assert.match(signup, /ts\.staffNote/);
  assert.match(signup, /fieldErrs\.email/);
  assert.match(signup, /FieldError/);
});

// ---------------------------------------------------------------------------
// /start and /start/template
// ---------------------------------------------------------------------------

test('the business step lets the tiles speak for themselves', () => {
  const page = read('app/(auth)/start/page.tsx');
  assert.doesNotMatch(page, /businessLead/);
  assert.doesNotMatch(page, /verticals\[id\]\.desc/);
  assert.match(page, /fields\.verticals\[id\]\.label/);
  assert.equal('businessLead' in en.start, false);
  assert.equal('businessLead' in id.start, false);
});

test('the template step removes its draft-contents block, phone help and card descriptions', () => {
  const page = read('app/(auth)/start/template/page.tsx');
  assert.doesNotMatch(page, /start-draft-contents/);
  assert.doesNotMatch(page, /templateIncludes/);
  assert.doesNotMatch(page, /start-phone-help/);
  assert.doesNotMatch(page, /templatePhoneHelp/);
  assert.doesNotMatch(page, /const needs =/);
  assert.doesNotMatch(page, /needLabels/);
  assert.doesNotMatch(page, /const included =/);
  assert.doesNotMatch(page, /Intl\.ListFormat/);
  assert.doesNotMatch(page, /\{label\.desc\}/);
  // The saved-notes banner and phone validation must remain.
  assert.match(page, /notes\.length > 0/);
  assert.match(page, /copy\.templatePhoneRequired/);
  assert.match(page, /copy\.templatePhoneInvalid/);
  assert.match(page, /randomUuid\(\)/);
});

// ---------------------------------------------------------------------------
// Stage 3/4 shell and wizard
// ---------------------------------------------------------------------------

test('the wizard frames make lead optional and stop repeating the step subtitle', () => {
  const parts = read('components/onboarding/wizard-parts.tsx');
  assert.match(parts, /lead\?: string/);
  assert.match(parts, /lead \? <p/);

  const wizard = read('components/onboarding/connect-wizard.tsx');
  assert.doesNotMatch(wizard, /laterHint/);

  const check = read('components/onboarding/connect-app-check.tsx');
  assert.doesNotMatch(check, /w\.intro\.lead/);
  assert.doesNotMatch(check, /c\.lead/);

  const account = read('components/onboarding/connect-account.tsx');
  assert.doesNotMatch(account, /foundVia/);

  const shell = read('components/start/start-shell.tsx');
  assert.doesNotMatch(shell, /setupNote/);
  assert.doesNotMatch(shell, /footnote=/);

  const whatsapp = read('app/(auth)/start/whatsapp/page.tsx');
  assert.doesNotMatch(whatsapp, /whatsappLead|lead=/);
  assert.match(whatsapp, /ConnectFlow fromStart embedded/);
});

test('the removed wizard filler is gone from both dictionaries', () => {
  for (const dictionary of [en, id]) {
    assert.equal('laterHint' in dictionary.wizard, false);
    assert.equal('lead' in dictionary.wizard.intro, false);
    assert.equal('lead' in dictionary.wizard.checklist, false);
    assert.equal('foundVia' in dictionary.wizard.account, false);
    assert.equal('paths' in dictionary.wizard.account, false);
  }
});

test('the model step headings stay concise', () => {
  const page = read('app/(auth)/start/model/page.tsx');
  assert.doesNotMatch(page, /modelLead/);
  assert.match(page, /StartModelWizard/);
  assert.doesNotMatch(page, /ModelSettingsForm|VoiceSetup|ModelMcpConnect/);

  const wizard = read('components/start/model-wizard/start-model-wizard.tsx');
  for (const fluff of ['modelLead', 'media_bridge']) {
    assert.doesNotMatch(wizard, new RegExp(fluff), `Step 3 still repeats ${fluff}`);
  }
  assert.equal(en.start.modelWizard.title, 'Model LLM, Speech & MCP');
  assert.equal(en.start.modelWizard.backTemplate, '<- Back to Template');
  assert.equal(en.start.modelWizard.skip, 'Skip to WhatsApp');
  assert.equal(en.start.modelWizard.nextVoice, 'Next: Speech & voice notes ->');
  assert.equal(en.start.modelWizard.nextMcp, 'Next: Connect MCP ->');
  assert.equal(en.start.modelWizard.finish, 'Save & continue to WhatsApp');
  assert.equal(en.start.voice.title, 'Voice AI credentials');
  assert.equal(en.start.mcp.title, 'VoiceNow & Meta MCP');
  assert.equal('modelLead' in en.start, false);
});

test('Step 3 offers developer API keys and never a consumer OAuth option', () => {
  const files = [
    'components/start/model-wizard/start-model-wizard.tsx',
    'components/start/model-wizard/provider-step.tsx',
    'components/start/model-wizard/model-combobox.tsx',
    'components/start/model-wizard/voice-call-step.tsx',
    'components/start/model-wizard/mcp-connect-step.tsx',
    'lib/model/providers.ts',
  ];
  for (const file of files) {
    const source = read(file);
    assert.doesNotMatch(source, /signInWithOAuth|oauth_|chatgpt_oauth|claude_pro|provider_id:\s*'oauth/i, `${file} offers an OAuth flow`);
    assert.doesNotMatch(source, /dangerouslySetInnerHTML/, `${file} injects raw markup`);
  }
  const catalog = read('lib/model/providers.ts');
  for (const id of [
    'openai', 'anthropic', 'gemini', 'opencode_go', 'kimi_coding', 'kimi_api',
    'minimax', 'qwen', 'deepseek', 'custom_openai', 'custom_anthropic', 'bundled_ollama',
  ]) {
    assert.match(catalog, new RegExp(`id: '${id}'`), `catalog misses ${id}`);
  }
  // No provider tile is a subscription login: every sub line names an API key,
  // a plan-supported API, or an endpoint.
  const copy = en.start.modelWizard.providers;
  for (const entry of Object.values(copy)) {
    assert.doesNotMatch(entry.sub, /log in|login|oauth/i, `${entry.name} advertises a login`);
  }
});

test('the MCP step pairs the agent prompt copy button with a CLI snippet copy icon, create token, and no prompt wall', () => {
  const step = read('components/start/model-wizard/mcp-connect-step.tsx');
  assert.match(step, /<Copy size=\{14\} aria-hidden \/>/);
  assert.match(step, /<Check size=\{14\} aria-hidden \/>/);
  assert.equal((step.match(/copyText\(/g) || []).length, 3, 'one shared copy helper plus two copy actions (prompt and snippet icon)');
  assert.equal((step.match(/<Copy size=/g) || []).length, 2, 'prompt button and snippet corner icon button');
  assert.doesNotMatch(step, /copyUrl|copyToken|copyCode/);
  assert.match(step, /createAgentToken/);
  assert.match(step, /createToken/);
  assert.match(step, /createNewToken/);
  assert.match(step, /buildMcpClientSnippet/);
  assert.match(step, /<code className="break-all">\{snippet\}<\/code>/);
  assert.match(step, /buildAgentOneShotPrompt/);
  assert.doesNotMatch(step, /<code[^>]*>\{prompt\}<\/code>/, 'do not render long prompt text wall on screen');
  assert.doesNotMatch(step, /localStorage|sessionStorage|document\.cookie|indexedDB/);
  // Logos render as plain <img> assets, never as injected SVG markup.
  for (const file of [
    'components/start/model-wizard/provider-step.tsx',
    'components/start/model-wizard/voice-call-step.tsx',
  ]) {
    const source = read(file);
    assert.match(source, /<img/);
    assert.match(source, /className="h-5 w-5 shrink-0 object-contain"/);
    assert.doesNotMatch(source, /dangerouslySetInnerHTML/);
  }
});

// ---------------------------------------------------------------------------
// Dictionary cleanliness and parity
// ---------------------------------------------------------------------------

const REMOVED_START_KEYS = [
  'businessLead', 'consentLead', 'whatsappLead', 'setupNote', 'modelLead',
  'templateIncludes', 'templateNeedLabels', 'templatePhoneHelp',
  'modelAgentLink', 'voiceSetup', 'voiceModesLead', 'voiceRealtime',
  'voicePipeline', 'voiceNotAvailable', 'voiceTracked',
  'mcpLoading', 'mcpTokenName',
  'stepConsent', 'consentTitle', 'consentBack', 'consentAgree', 'consentAgreeTest',
  'consentSaving', 'consentError', 'consentAgreeVoice', 'previewCallConsentLead',
];

test('both start dictionaries drop the retired helper keys', () => {
  for (const key of REMOVED_START_KEYS) {
    assert.equal(key in en.start, false, `EN still has start.${key}`);
    assert.equal(key in id.start, false, `ID still has start.${key}`);
  }
  for (const key of ['consentStale', 'consentMissing', 'consentPolicyUnavailable', 'consentRequired']) {
    assert.equal(key in en.publish.error, false, `EN still has publish.error.${key}`);
    assert.equal(key in id.publish.error, false, `ID still has publish.error.${key}`);
  }
  for (const dictionary of [en, id]) {
    assert.equal('consent' in dictionary, false);
    assert.equal('leadConsent' in dictionary.connect, false);
    assert.equal('stepConsent' in dictionary.connect, false);
  }
  assert.equal('checksLabel' in en.wizard.banner, false);
  assert.equal('next' in en.wizard.banner, false);
  assert.equal('providerLabels' in en.wizard.banner, false);
});

test('the start dictionaries still describe the same screen', () => {
  assert.deepEqual(Object.keys(en.start).sort(), Object.keys(id.start).sort());
  assert.deepEqual(Object.keys(en.start.voice).sort(), Object.keys(id.start.voice).sort());
  assert.deepEqual(Object.keys(en.start.mcp).sort(), Object.keys(id.start.mcp).sort());
  assert.deepEqual(Object.keys(en.start.modelWizard).sort(), Object.keys(id.start.modelWizard).sort());
  assert.deepEqual(Object.keys(en.start.modelWizard.providers).sort(), Object.keys(id.start.modelWizard.providers).sort());
  assert.deepEqual(Object.keys(en.start.modelWizard.destinations).sort(), Object.keys(id.start.modelWizard.destinations).sort());
  assert.deepEqual(Object.keys(en.start.modelWizard.engines).sort(), Object.keys(id.start.modelWizard.engines).sort());
  assert.deepEqual(Object.keys(en.start.modelWizard.provider).sort(), Object.keys(id.start.modelWizard.provider).sort());
  assert.deepEqual(Object.keys(en.start.modelWizard.voice).sort(), Object.keys(id.start.modelWizard.voice).sort());
  assert.deepEqual(Object.keys(en.start.modelWizard.mcp).sort(), Object.keys(id.start.modelWizard.mcp).sort());
  assert.deepEqual(Object.keys(en.start.modelProviders).sort(), Object.keys(id.start.modelProviders).sort());
  assert.deepEqual(Object.keys(en.wizard).sort(), Object.keys(id.wizard).sort());
  for (const key of ['templateTitle', 'templatePhone', 'templatePhoneRequired', 'templatePhoneInvalid']) {
    assert.equal(typeof en.start[key], 'string', key);
  }
});

test('the MCP disclosure names all three servers and its scopes honestly', () => {
  const snippets = read('lib/mcp/snippets.ts');
  assert.match(snippets, /https:\/\/mcp\.facebook\.com\/whatsapp_business_tools/);
  assert.match(snippets, /https:\/\/mcp\.facebook\.com\/devtools/);
  assert.match(snippets, /whatsapp_business_tools/);
  assert.match(snippets, /meta_social_technologies/);
  const mcp = read('components/model/model-mcp-connect.tsx');
  assert.match(mcp, /from '@\/lib\/mcp\/snippets'/);
  assert.match(mcp, /readOnlyScopes|scopesForPreset/);
  assert.match(mcp, /void copyValue/);
  assert.match(mcp, /publicWebhookNote/);
  const tokens = read('lib/mcp/agent-tokens.ts');
  assert.match(tokens, /channels:write/);
  assert.match(tokens, /flows:publish/);
  assert.match(tokens, /readOnlyScopes/);
  assert.equal(en.start.mcp.scopeSetup, 'Read + channels:write + flows:publish');
  assert.match(en.start.mcp.scopeReadDesc, /7 days/);
  assert.match(en.start.mcp.prompt, /\/api\/meta\/webhook/);
});

test('the owned UI files keep the DESIGN.md rules', () => {
  const files = [
    'components/model/model-settings-form.tsx',
    'components/model/model-status-card.tsx',
    'components/model/model-mcp-connect.tsx',
    'components/start/model-wizard/start-model-wizard.tsx',
    'components/start/model-wizard/provider-step.tsx',
    'components/start/model-wizard/model-combobox.tsx',
    'components/start/model-wizard/voice-call-step.tsx',
    'components/start/model-wizard/mcp-connect-step.tsx',
    'components/start/voice-setup.tsx',
    'components/start/start-shell.tsx',
    'components/start/start-draft.tsx',
    'components/onboarding/connect-flow.tsx',
    'components/onboarding/connect-wizard.tsx',
    'components/onboarding/connect-app-check.tsx',
    'components/onboarding/connect-account.tsx',
    'components/onboarding/wizard-parts.tsx',
    'components/dashboard/finish-setup-reminder.tsx',
    'components/integrations/whatsapp-status-card.tsx',
  ];
  for (const file of files) {
    const source = read(file);
    assert.doesNotMatch(source, /#[0-9a-fA-F]{3,8}\b/, `${file} has a raw hex colour`);
    assert.doesNotMatch(source, /\brgba?\s*\(/, `${file} has a raw rgb colour`);
    assert.doesNotMatch(source, /\bshadow-(?:lg|xl|2xl)\b|shadow-\[/, `${file} has a heavy shadow`);
    assert.doesNotMatch(source, /\btransition-all\b/, `${file} animates all properties`);
    assert.doesNotMatch(source, /\b100vw\b/, `${file} uses 100vw`);
  }
});

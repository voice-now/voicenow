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

function load(relative) {
  const filename = path.join(ROOT, relative);
  const source = readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, require);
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
// Stage 3/4 shell, wizard and consent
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

  const consent = read('components/consent/consent-dialog.tsx');
  assert.doesNotMatch(consent, /consentLead/);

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
  const order = ['ModelSettingsForm', 'VoiceSetup', 'ModelMcpConnect'].map((name) => page.indexOf(`<${name}`));
  assert.deepEqual(order.filter((index) => index < 0), [], 'the model step must render all three sections');
  assert.ok(order[0] < order[1] && order[1] < order[2], 'sections render in reading order');
  assert.equal(en.start.modelTitle, 'Chat & Inbox model');
  assert.equal(en.start.voice.title, 'Voice AI credentials');
  assert.equal(en.start.mcp.title, 'VoiceNow & Meta MCP');
  assert.equal('modelLead' in en.start, false);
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
];

test('both start dictionaries drop the retired helper keys', () => {
  for (const key of REMOVED_START_KEYS) {
    assert.equal(key in en.start, false, `EN still has start.${key}`);
    assert.equal(key in id.start, false, `ID still has start.${key}`);
  }
  assert.equal('checksLabel' in en.wizard.banner, false);
  assert.equal('next' in en.wizard.banner, false);
  assert.equal('providerLabels' in en.wizard.banner, false);
});

test('the start dictionaries still describe the same screen', () => {
  assert.deepEqual(Object.keys(en.start).sort(), Object.keys(id.start).sort());
  assert.deepEqual(Object.keys(en.start.voice).sort(), Object.keys(id.start.voice).sort());
  assert.deepEqual(Object.keys(en.start.mcp).sort(), Object.keys(id.start.mcp).sort());
  assert.deepEqual(Object.keys(en.wizard).sort(), Object.keys(id.wizard).sort());
  for (const key of ['templateTitle', 'templatePhone', 'templatePhoneRequired', 'templatePhoneInvalid']) {
    assert.equal(typeof en.start[key], 'string', key);
  }
});

test('the MCP disclosure names all three servers and its scopes honestly', () => {
  const mcp = read('components/model/model-mcp-connect.tsx');
  assert.match(mcp, /https:\/\/mcp\.facebook\.com\/whatsapp_business_tools/);
  assert.match(mcp, /https:\/\/mcp\.facebook\.com\/devtools/);
  assert.match(mcp, /whatsapp_business_tools/);
  assert.match(mcp, /meta_social_technologies/);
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
    'components/start/voice-setup.tsx',
    'components/start/start-shell.tsx',
    'components/start/start-draft.tsx',
    'components/onboarding/connect-flow.tsx',
    'components/onboarding/connect-wizard.tsx',
    'components/onboarding/connect-app-check.tsx',
    'components/onboarding/connect-account.tsx',
    'components/onboarding/wizard-parts.tsx',
    'components/consent/consent-dialog.tsx',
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

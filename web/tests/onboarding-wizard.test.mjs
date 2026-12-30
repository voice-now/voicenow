/**
 * Onboarding + WhatsApp wizard: copy lives in dictionaries, the stepper shows
 * the right branch, and the status card renders its three honest states.
 *
 * Run: cd web && node --test tests/*.test.mjs
 */
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function load(relative, imports = {}) {
  const filename = path.join(ROOT, relative);
  const source = readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
  });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, (id) => {
    if (id in imports) return imports[id];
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
const wizard = en.wizard;

const icon = () => null;
const icons = new Proxy({}, { get: () => icon });
const dict = { onboarding: en, common: { nav: { items: { whatsapp: 'WhatsApp' } } } };

const ui = {
  '@/lib/i18n/use-t': { useT: () => ({ locale: 'en', t: dict }) },
  '@/lib/i18n/use-fmt': { useFmt: () => ({ dateTime: (value) => String(value) }) },
  '@/components/ui/button': {
    Button: ({ children, asChild, loading, ...props }) =>
      React.createElement(asChild ? 'span' : 'button', props, children),
  },
  '@/components/ui/badge': {
    Badge: ({ children, ...props }) => React.createElement('span', props, children),
  },
  '@/components/ui/input': { Input: (props) => React.createElement('input', props) },
  '@/components/ui/label': { Label: ({ children, ...props }) => React.createElement('label', props, children) },
  'lucide-react': icons,
  'next/link': { default: ({ children, ...props }) => React.createElement('a', props, children) },
  'next/navigation': { useRouter: () => ({ push() {} }) },
  '@/components/vn/console-state': { ConsoleIllustration: () => React.createElement('img', { alt: '' }) },
  '@/lib/api': { apiFetch: async () => ({}), ApiError: class ApiError extends Error {} },
  '@/lib/install': { fetchInstallState: async () => null },
  '@/lib/utils': { cn: (...values) => values.filter(Boolean).join(' ') },
};

const wizardParts = load('components/onboarding/wizard-parts.tsx', ui);
const onboardingLib = {
  problemFrom: () => ({ message: '', nextStep: '', kind: '' }),
  fill: (template) => template,
  fetchOnboardingState: async () => null,
  fetchOnboardingStatus: async () => null,
  saveSecrets: async () => null,
  discoverAccounts: async () => null,
  bindAccount: async () => null,
  linkApp: async () => null,
  registerWebhook: async () => null,
  registerNumber: async () => null,
  proveInbound: async () => null,
  resetOnboarding: async () => null,
  skipStep: async () => null,
  disconnectChannel: async () => null,
};
const imports = {
  ...ui,
  '@/components/onboarding/wizard-parts': wizardParts,
  '@/lib/onboarding': onboardingLib,
  '@/components/integrations/meta-hub-connect': {
    MetaHubConnect: ({ status }) =>
      React.createElement('div', { 'data-testid': 'meta-hub-connect-stub' }, status?.connected ? 'hub-connected' : 'hub-ready'),
  },
};

for (const name of ['connect-app-check', 'connect-values', 'connect-account', 'connect-link-webhook', 'connect-number-proof']) {
  imports[`@/components/onboarding/${name}`] = load(`components/onboarding/${name}.tsx`, imports);
}
const ConnectWizard = load('components/onboarding/connect-wizard.tsx', imports).ConnectWizard;
const screenForStage = load('components/onboarding/connect-wizard.tsx', imports).screenForStage;
const WhatsappStatusCard = load('components/integrations/whatsapp-status-card.tsx', imports).WhatsappStatusCard;
const FirstRunBanner = load('components/onboarding/first-run-banner.tsx', imports).FirstRunBanner;

const idleState = {
  ok: true,
  stage: 'idle',
  next_stage: 'secrets_saved',
  missing: [],
  skips: {},
  has_public_url: false,
  token_expiry: { state: 'ok' },
  public_url_ok: false,
  proof: { waiting: true, received: false, replied: false },
  number_registered: false,
};

function wizardMarkup(props) {
  return renderToStaticMarkup(React.createElement(ConnectWizard, props));
}

function cardMarkup(state) {
  return renderToStaticMarkup(
    React.createElement(WhatsappStatusCard, {
      initialStatus: {
        ok: true,
        state,
        connected: state !== 'not_connected',
        stage: 'number_ready',
        expires_at: null,
        hours_remaining: state === 'token_expiring' ? 5 : null,
        never_expires: false,
        public_url_ok: true,
        waba_id: '…1111',
        phone_number_id: '…2222',
        number_registered: true,
        skips: {},
      },
    }),
  );
}

// ---------------------------------------------------------------------------
// Copy
// ---------------------------------------------------------------------------

function shape(value, where = 'wizard') {
  if (Array.isArray(value)) return value.map((item, index) => shape(item, `${where}[${index}]`));
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map((key) => [key, shape(value[key], `${where}.${key}`)]));
  }
  return typeof value;
}

test('the wizard dictionary has the same shape in both languages', () => {
  assert.deepEqual(shape(en.wizard), shape(id.wizard));
  // D11: English copy in both files for now, with the translate marker here.
  const source = readFileSync(path.join(ROOT, 'lib/i18n/dictionaries/onboarding.id.ts'), 'utf8');
  assert.match(source, /TODO\(id\): translate/);
  assert.deepEqual(id.wizard.intro.title, en.wizard.intro.title);
});

test('wizard copy follows the writing rules', () => {
  const text = JSON.stringify(wizard);
  for (const banned of ['—', '–', 'crucial', 'delve', 'showcase', 'seamless', 'powerful', 'effortless', 'Oops', '!']) {
    assert.equal(text.includes(banned), false, `wizard copy contains ${banned}`);
  }
});

const NEW_COMPONENTS = [
  'components/onboarding/wizard-parts.tsx',
  'components/onboarding/connect-wizard.tsx',
  'components/onboarding/connect-app-check.tsx',
  'components/onboarding/connect-values.tsx',
  'components/onboarding/connect-account.tsx',
  'components/onboarding/connect-link-webhook.tsx',
  'components/onboarding/connect-number-proof.tsx',
  'components/onboarding/first-run-banner.tsx',
  'components/integrations/whatsapp-status-card.tsx',
  'lib/onboarding.ts',
];

function jsxTextNodes(relative) {
  const source = readFileSync(path.join(ROOT, relative), 'utf8');
  const parsed = ts.createSourceFile(relative, source, ts.ScriptTarget.ES2022, true, ts.ScriptKind.TSX);
  const found = [];
  const visit = (node) => {
    if (ts.isJsxText(node)) {
      const text = node.text.trim();
      if (text.length >= 6 && /[A-Za-z]{2,}/.test(text)) found.push(text);
    }
    ts.forEachChild(node, visit);
  };
  visit(parsed);
  return found;
}

test('no user-facing sentence is hardcoded in the new components', () => {
  const offenders = [];
  for (const file of NEW_COMPONENTS) {
    if (!file.endsWith('.tsx')) continue;
    for (const text of jsxTextNodes(file)) offenders.push(`${file}: ${text}`);
  }
  assert.deepEqual(offenders, []);
});

test('new components use tokens, no literal teal and no emoji', () => {
  for (const file of NEW_COMPONENTS) {
    const source = readFileSync(path.join(ROOT, file), 'utf8');
    assert.equal(/#0F766E/i.test(source), false, `${file} hardcodes the accent`);
    assert.equal(/\p{Extended_Pictographic}/u.test(source), false, `${file} contains an emoji`);
  }
});

// ---------------------------------------------------------------------------
// /connect branches
// ---------------------------------------------------------------------------

test('the step mapping follows the server stage', () => {
  assert.equal(screenForStage('idle', false), 0);
  assert.equal(screenForStage('token_verified', false), 2);
  assert.equal(screenForStage('waba_resolved', false), 3);
  assert.equal(screenForStage('app_linked', false), 4);
  assert.equal(screenForStage('webhook_registered', false), 5);
  assert.equal(screenForStage('webhook_registered', true), 6);
  assert.equal(screenForStage('inbound_proven', true), 6);
});

test('the first wizard screen asks one question and shows no data fields', () => {
  const html = wizardMarkup({ initial: idleState });
  assert.ok(html.includes(wizard.intro.title));
  assert.ok(html.includes(wizard.intro.no));
  assert.ok(html.includes(wizard.intro.yes));
  assert.equal(html.includes(wizard.values.token), false);
});

test('the "no" branch renders the four-step checklist with deep links', () => {
  const html = wizardMarkup({ initial: idleState, initialScreen: 'checklist' });
  assert.ok(html.includes(wizard.checklist.title));
  for (const item of wizard.checklist.items) {
    assert.ok(html.includes(item.title), item.title);
    assert.ok(html.includes(item.href), item.href);
    assert.equal(item.href.startsWith('https://'), true);
  }
  assert.ok(html.includes(wizard.checklist.done));
});

test('the "yes" branch renders the three-value form', () => {
  const html = wizardMarkup({ initial: idleState, initialScreen: 'values' });
  for (const label of [
    wizard.values.appId,
    wizard.values.appIdLink,
    wizard.values.appSecret,
    wizard.values.appSecretLink,
    wizard.values.token,
    wizard.values.tokenLink,
  ]) {
    assert.ok(html.includes(label), label);
  }
  assert.ok(html.includes('https://developers.facebook.com/apps/'));
  assert.ok(html.includes('https://business.facebook.com/settings/system-users'));
  assert.ok(html.includes(wizard.values.submit));

  const { metaAppSettingsUrl } = imports['@/components/onboarding/connect-values'];
  assert.equal(metaAppSettingsUrl(''), 'https://developers.facebook.com/apps/');
  assert.equal(metaAppSettingsUrl('abc'), 'https://developers.facebook.com/apps/');
  assert.equal(
    metaAppSettingsUrl(' 3183335275189708 '),
    'https://developers.facebook.com/apps/3183335275189708/settings/basic/',
  );
});

test('every stage renders a screen from the same tree', () => {
  const stages = ['idle', 'token_verified', 'waba_resolved', 'app_linked', 'webhook_registered', 'number_ready', 'inbound_proven'];
  for (const stage of stages) {
    const html = wizardMarkup({
      initial: { ...idleState, stage, number_registered: stage === 'number_ready' || stage === 'inbound_proven' },
    });
    assert.ok(html.length > 200, `stage ${stage} rendered nothing`);
    assert.equal(html.includes(wizard.intro.title), stage === 'idle');
  }
});

test('/connect adds the Later action only when it comes from /start', () => {
  assert.equal(wizardMarkup({ initial: idleState }).includes(wizard.later), false);
  assert.ok(wizardMarkup({ initial: idleState, fromStart: true }).includes(wizard.later));
});

test('the embedded wizard leaves the onboarding shell heading in charge', () => {
  const html = wizardMarkup({ initial: idleState, fromStart: true, embedded: true });
  assert.equal(html.includes('<h1'), false);
  assert.ok(html.includes(wizard.later));
  assert.ok(html.includes(wizard.intro.title));
});

test('/connect renders the Hub 1-click flow without the BYO stepper when hub_configured is true', () => {
  const html = wizardMarkup({
    initialHub: { hub_configured: true, connected: false, coexistence_enabled: true },
    fromStart: true,
  });
  assert.ok(html.includes('meta-hub-connect-stub'));
  assert.ok(html.includes('hub-ready'));
  assert.equal(html.includes(wizard.steps.appCheck), false);
});

test('/connect shows the verified state only after Meta verification, not on saved-but-pending credentials', () => {
  const idle = { ok: true, stage: 'idle', skipped: [], public_url: { ok: false }, number_registered: false, proof: { waiting: true }, steps: [] };
  const verified = wizardMarkup({
    initial: idle,
    initialHub: { hub_configured: false, connected: true, verified: true },
  });
  assert.ok(verified.includes('connect-verified'));
  assert.ok(verified.includes(wizard.verifiedTitle));
  assert.equal(verified.includes(wizard.intro.title), false);
  const pending = wizardMarkup({
    initial: idle,
    initialHub: { hub_configured: false, connected: true, verified: false },
  });
  assert.equal(pending.includes('connect-verified'), false);
  assert.ok(pending.includes(wizard.intro.title));
});

// ---------------------------------------------------------------------------
// /login banner (D1)
// ---------------------------------------------------------------------------

test('the first-run banner renders only for an unclaimed install', () => {
  const unclaimed = renderToStaticMarkup(
    React.createElement(FirstRunBanner, {
      state: {
        claimed: false,
        business_name: null,
        tenant_id: null,
        signup_mode: 'owner_only',
        allow_additional_tenants: false,
        signup_open: true,
        refusal_message: '',
        disabled_message: '',
        checks: { database: true, model: { configured: true, provider: 'local' } },
      },
    }),
  );
  assert.ok(unclaimed.includes(wizard.banner.title));
  assert.ok(unclaimed.includes(wizard.banner.action));
  for (const label of Object.values(wizard.banner.checks)) {
    assert.ok(unclaimed.includes(label), label);
  }

  const claimed = renderToStaticMarkup(
    React.createElement(FirstRunBanner, { state: { claimed: true, checks: { database: true, model: { configured: true, provider: null } } } }),
  );
  assert.equal(claimed, '');
});

test('the first-run CTA starts the setup and the copy repeats the owner account twice at most', () => {
  const auth = load('lib/i18n/dictionaries/auth.en.ts').authEn;
  assert.equal(wizard.banner.action, 'Start the setup');
  const firstRunCopy = [
    auth.login.firstRun.lead,
    auth.step.label,
    auth.step.trail,
    wizard.banner.title,
    wizard.banner.action,
  ].join(' ');
  assert.ok((firstRunCopy.match(/owner account/g) || []).length <= 2, firstRunCopy);
});

test('the login page mounts the banner above the existing form', () => {
  const source = readFileSync(path.join(ROOT, 'app/(auth)/login/page.tsx'), 'utf8');
  assert.match(source, /FirstRunBannerSlot/);
  assert.ok(source.indexOf('<FirstRunBannerSlot') < source.indexOf('<form'));
});

// ---------------------------------------------------------------------------
// Status card (D10)
// ---------------------------------------------------------------------------

test('the status card renders connected, not connected and expiring', () => {
  assert.ok(cardMarkup('connected').includes(wizard.status.connected));
  assert.ok(cardMarkup('not_connected').includes(wizard.status.notConnected));
  assert.ok(cardMarkup('token_expiring').includes('Token expires in 5 hours'));
  assert.ok(cardMarkup('connected').includes(wizard.status.disconnect));
  assert.ok(cardMarkup('connected').includes(wizard.status.connect));
});

test('the status card is mounted on the dashboard and /integrations uses SettingsChannelsSection', () => {
  assert.match(readFileSync(path.join(ROOT, 'app/(app)/dashboard/page.tsx'), 'utf8'), /WhatsappStatusCard/);
  assert.match(readFileSync(path.join(ROOT, 'app/(app)/integrations/page.tsx'), 'utf8'), /SettingsChannelsSection/);
  assert.doesNotMatch(readFileSync(path.join(ROOT, 'app/(app)/integrations/page.tsx'), 'utf8'), /WhatsappStatusCard/);
});

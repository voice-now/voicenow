// OSS consent removal: no consent UI, gate, API call or dictionary copy remains,
// and onboarding/connect/publish work without any consent prompt or row.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const REPO = path.resolve(ROOT, '..');

function read(rel) {
  return fs.readFileSync(path.join(ROOT, rel), 'utf8');
}

function exists(rel) {
  return fs.existsSync(path.join(ROOT, rel));
}

function load(relative, imports = {}) {
  const filename = path.join(ROOT, relative);
  const source = fs.readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
  });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, (id) => {
    if (id in imports) return imports[id];
    if (id.startsWith('.')) {
      const target = path.resolve(path.dirname(filename), id);
      const resolved = fs.existsSync(target) ? target : `${target}.ts`;
      return load(path.relative(ROOT, resolved), imports);
    }
    return require(id);
  });
  return evaluated.exports;
}

test('consent components and helpers are removed', () => {
  for (const rel of [
    'components/consent/consent-dialog.tsx',
    'components/onboarding/consent-card.tsx',
    'lib/start/consent.ts',
    'app/(app)/settings/inbox-consent.tsx',
  ]) {
    assert.equal(exists(rel), false, `${rel} must be removed`);
  }
  for (const folder of ['app', 'components', 'lib', 'hooks']) {
    const walk = (dir) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) walk(full);
        else if (/\.(ts|tsx)$/.test(entry.name)) {
          const text = fs.readFileSync(full, 'utf8');
          const rel = path.relative(ROOT, full);
          if (rel === 'app/(auth)/start/consent/page.tsx' || rel === 'components/integrations/connect-whatsapp-dialog.tsx') continue;
          assert.doesNotMatch(text, /ConsentDialog|ConsentCard|recordConsent|hasCurrentWhatsAppConsent/, `${rel} still uses a consent component/helper`);
          assert.doesNotMatch(text, /from\('consents'\)|\/api\/inbox\/consent/, `${rel} still reads/writes a consent row or route`);
          assert.doesNotMatch(text, /consent_stale|consent_required|consent_unverified|preview_consent_required/, `${rel} still handles a consent gate reason`);
        }
      }
    };
    walk(path.join(ROOT, folder));
  }
});

test('onboarding dictionaries have no consent section or consent keys', () => {
  const en = load('lib/i18n/dictionaries/onboarding.en.ts').onboardingEn;
  const id = load('lib/i18n/dictionaries/onboarding.id.ts').onboardingId;
  for (const dict of [en, id]) {
    assert.equal('consent' in dict, false);
    assert.equal('leadConsent' in dict.connect, false);
    assert.equal('stepConsent' in dict.connect, false);
    for (const key of [
      'stepConsent', 'consentTitle', 'consentBack', 'consentAgree', 'consentAgreeTest',
      'consentSaving', 'consentError', 'consentAgreeVoice', 'previewCallConsentLead',
    ]) {
      assert.equal(key in dict.start, false, `start.${key} must be removed`);
    }
    for (const key of ['consentStale', 'consentMissing', 'consentPolicyUnavailable', 'consentRequired']) {
      assert.equal(key in dict.publish.error, false, `publish.error.${key} must be removed`);
    }
    assert.doesNotMatch(dict.start.redirectLead.toLowerCase(), /consent link|tautan persetujuan/);
    assert.doesNotMatch(dict.start.previewError.toLowerCase(), /consent|persetujuan/);
  }
  const commonEn = load('lib/i18n/dictionaries/common.en.ts').commonEn;
  const commonId = load('lib/i18n/dictionaries/common.id.ts').commonId;
  assert.equal('preview_consent_required' in commonEn.browserPreview, false);
  assert.equal('preview_consent_required' in commonId.browserPreview, false);
  assert.doesNotMatch(read('hooks/use-call-session.ts'), /preview_consent_required/);
});

test('connect bootstrap reaches ready without a consent lookup', async () => {
  const { resolveConnectGate } = load('lib/start/connect-gate.ts');
  const session = (id = 'u1') => async () => ({ data: { session: { user: { id } } }, error: null });
  const deps = (overrides = {}) => ({
    getSession: session(),
    loadTenant: async () => ({ id: 't1' }),
    teamRole: async () => 'owner',
    ...overrides,
  });
  assert.deepEqual(await resolveConnectGate(deps()), { status: 'ready', tenantId: 't1' });
  const flow = read('components/onboarding/connect-flow.tsx');
  assert.doesNotMatch(flow, /ConsentDialog|hasConsent|hasCurrentWhatsAppConsent/);
  assert.match(flow, /<ConnectWizard fromStart=\{fromStart\} embedded=\{embedded\} \/>/);
  const dialog = read('components/integrations/connect-whatsapp-dialog.tsx');
  assert.doesNotMatch(dialog, /ConsentCard|recordConsent|consent_current|consent_required|needsConsent/);
  assert.match(dialog, /prepareMetaSignup/);
  assert.match(dialog, /\/api\/agents\/me\/publish/);
});

test('inbox and settings drop consent UI but keep the reply-scope setting', () => {
  const inbox = read('app/(app)/inbox/page.tsx');
  assert.doesNotMatch(inbox, /ConsentDialog|consentMissing|Review consent/);
  const store = read('components/inbox/inbox-workspace-store.tsx');
  assert.doesNotMatch(store, /consent_accepted|consentMissing|consentOpen|refreshConsent/);
  const settings = read('app/(app)/settings/page.tsx');
  assert.doesNotMatch(settings, /InboxConsent|inbox-consent/);
  assert.match(settings, /InboxAiSettings/);
  const ai = read('app/(app)/settings/inbox-ai-settings.tsx');
  assert.match(ai, /inbox_reply_scope/);
  assert.match(ai, /inbox-reply-scope/);
  assert.doesNotMatch(ai, /\/api\/inbox\/consent|Consent notice|Record consent|Withdraw consent/);
});

test('publish and onboarding never map a consent error', () => {
  const provision = read('lib/onboarding-provision.ts');
  assert.doesNotMatch(provision, /consent_required|m\.consentRequired/);
  const policy = read('lib/policy.ts');
  assert.doesNotMatch(policy, /consent_version|consent stays blocked|AcknowledgedSnapshot/);
  const queries = read('lib/queries.ts');
  assert.doesNotMatch(queries, /usePolicy|policyFailure|AcknowledgedSnapshot/);
});

test('backend has no consent routes, module or publish gate', () => {
  const repoFiles = [
    'src/routes/inbox/consent.py',
    'src/control_plane/ai_inbox_consent.py',
  ];
  for (const rel of repoFiles) assert.equal(fs.existsSync(path.join(REPO, rel)), false, `${rel} must be removed`);
  assert.equal(exists('app/(app)/settings/inbox-consent.tsx'), false);
  const drop = fs.readFileSync(path.join(REPO, 'migrations/0016_drop_consents.sql'), 'utf8').toLowerCase();
  assert.match(drop, /drop table if exists public\.consents/);
  assert.match(drop, /drop function if exists public\.has_current_consent/);
  const baseline = fs.readFileSync(path.join(REPO, 'migrations/0001_init.sql'), 'utf8').toLowerCase();
  assert.doesNotMatch(baseline, /public\.consents|has_current_consent|consent_required/);
});

// Regression for BUG-5 / BUG-12 copy and i18n cleanup.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ROOT = path.resolve(WEB_DIR, '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');
const read = (rel) => readFileSync(path.join(WEB_DIR, rel), 'utf8');

function loadTs(rel, imports = {}) {
  const source = read(rel);
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  const mod = { exports: {} };
  new Function('module', 'exports', 'require', outputText)(mod, mod.exports, (id) => imports[id] ?? require(id));
  return mod.exports;
}
const require = createRequire(import.meta.url);

test('no live voice-call promises in auth, onboarding, consent, layout or README', () => {
  const authEn = read('lib/i18n/dictionaries/auth.en.ts');
  const authId = read('lib/i18n/dictionaries/auth.id.ts');
  for (const source of [authEn, authId]) {
    assert.doesNotMatch(source, /AI Calls for Your Business/);
    assert.doesNotMatch(source, /WhatsApp calls|panggilan WhatsApp bisnis|whoever calls|siapa pun yang menelepon/i);
  }
  const onboardingEn = read('lib/i18n/dictionaries/onboarding.en.ts');
  const onboardingId = read('lib/i18n/dictionaries/onboarding.id.ts');
  for (const source of [onboardingEn, onboardingId]) {
    assert.doesNotMatch(source, /Enable Voice Calls\?|Yes, enable Voice Calls|Aktifkan Voice Call\?/);
    assert.match(source, /callsUnavailableNote:/);
    assert.doesNotMatch(source, /Tell callers|does not affect the voice call service|tidak memengaruhi layanan panggilan suara/);
  }
  const step = read('components/start/model-wizard/voice-call-step.tsx');
  assert.match(step, /wizard\.voice\.callsUnavailableNote/);
  assert.match(read('app/layout.tsx'), /chats, voice notes and a shared human inbox/);
  const readme = readFileSync(path.join(ROOT, 'README.md'), 'utf8');
  assert.match(readme, /live voice calls are not implemented/);
  assert.match(readme, /AGENT_TEXT_BUDGET_S/);
});

test('auth step copy matches the four-step first-run wizard and persona is localized', () => {
  for (const [lang, label] of [['en', 'Step 1 of 4'], ['id', 'Langkah 1 dari 4']]) {
    const auth = read(`lib/i18n/dictionaries/auth.${lang}.ts`);
    assert.ok(auth.includes(label));
    assert.match(auth, /Account → Business → Template → AI & WhatsApp|Akun → Bisnis → Template → AI & WhatsApp/);
  }
  const activation = read('lib/dashboard/use-activation.ts');
  assert.match(activation, /const \{ locale \} = useT\(\)/);
  assert.match(activation, /locale === 'en' \? 'Agent' : 'Agen'/);
});

test('default flow greeting follows the English UI locale', () => {
  const journey = loadTs('lib/flow/journey.ts');
  assert.match(journey.greetingOf({ name: 'QA Dental' }, 'agent', 'en'), /^Hello, thank you for contacting QA Dental\. I'm agent, how can I help\?$/);
  assert.match(journey.greetingOf({ name: 'QA Dental' }, 'agen'), /^Halo, terima kasih sudah menghubungi QA Dental\./);
});

test('consent dialog and dashboard do not repeat their visible title/CTA', () => {
  const card = read('components/onboarding/consent-card.tsx');
  const dialog = read('components/consent/consent-dialog.tsx');
  assert.match(card, /hideTitle\?: boolean/);
  assert.match(card, /hideTitle \? null : <h2/);
  assert.match(dialog, /hideTitle/);
  assert.match(read('components/dashboard/setup-guide.tsx'), /Setup checklist/);
  assert.doesNotMatch(read('components/dashboard/setup-guide.tsx'), /'Finish setup'/);
});

test('unverified WhatsApp bindings are not reported as linked', () => {
  const hook = read('lib/use-wa-status.ts');
  const signup = read('components/integrations/meta-signup.tsx');
  assert.match(hook, /data\.connected === true && data\.verified !== false \? 'linked'/);
  assert.match(signup, /bound: current\?\.connected === true && current\?\.verified !== false/);
});

test('localhost MCP unavailable copy explains the prerequisite and escape hatch', () => {
  for (const lang of ['en', 'id']) {
    const source = read(`lib/i18n/dictionaries/onboarding.${lang}.ts`);
    assert.match(source, /public HTTPS origin|origin HTTPS publik/);
    assert.match(source, /localhost/);
    assert.match(source, /skip MCP|melewati MCP/);
  }
});

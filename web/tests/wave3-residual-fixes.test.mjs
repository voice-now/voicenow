// Regression guard for Wave 2 QA residual findings R1, R2, R4, R5 and R6.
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
const readRoot = (rel) => readFileSync(path.join(ROOT, rel), 'utf8');

function loadTs(rel) {
  const source = read(rel);
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  const mod = { exports: {} };
  new Function('module', 'exports', 'require', outputText)(mod, mod.exports, () => ({}));
  return mod.exports;
}

test('R1: verify report never says Connected while the binding is unverified', () => {
  const { verifyReportBadge } = loadTs('lib/meta-verify-status.ts');
  const unverified = verifyReportBadge({ ready: true, verified: false });
  assert.notEqual(unverified.label, 'Connected');
  assert.match(unverified.label, /Verify connection/);
  assert.equal(unverified.variant, 'secondary');
  assert.deepEqual(verifyReportBadge({ ready: true, verified: true }), {
    label: 'Connected',
    variant: 'default',
  });
  assert.deepEqual(verifyReportBadge({ ready: false, verified: false }), {
    label: 'Action needed',
    variant: 'destructive',
  });
  const wizard = read('components/integrations/guided-meta-wizard.tsx');
  assert.match(wizard, /verifyReportBadge\(\{ ready: report\.ready, verified: Boolean\(status\.data\?\.verified\) \}\)/);
  assert.doesNotMatch(wizard, /report\.ready \? 'Connected' : 'Action needed'/);
});

test('R2: flow check codes localize for the interface language', () => {
  const d = loadTs('lib/flow/display.ts');
  const hours = { level: 'warn', code: 'hours_not_set', text: 'server fallback' };
  assert.match(d.displayCheckText(hours, 'en'), /Service hours are not set/);
  assert.match(d.displayCheckText(hours, 'id'), /Jam layanan belum diisi/);
  assert.doesNotMatch(d.displayCheckText(hours, 'en'), /Jam layanan/);
  const link = {
    level: 'error',
    code: 'link_missing',
    params: { name: 'Kirim brosur' },
    text: 'server fallback',
  };
  assert.match(d.displayCheckText(link, 'en'), /Send brochure: fill in the link/);
  assert.match(d.displayCheckText(link, 'id'), /Kirim brosur: isi tautan/);
  const alur = read('app/(app)/agents/alur/page.tsx');
  const uji = read('app/(app)/agents/uji/page.tsx');
  assert.match(alur, /displayCheckText\(item, displayLocale\)/);
  assert.match(uji, /displayCheckText\(check, displayLocale\)/);
});

test('R4: the knowledge workspace keeps one visible page heading', () => {
  const workspace = read('components/knowledge/knowledge-workspace.tsx');
  assert.doesNotMatch(workspace, /<PageHeader[\s\S]{0,200}?title=\{k\.title\}/);
  const header = read('components/layout/page-header.tsx');
  assert.match(header, /title\?: string/);
  assert.match(header, /\{title \? <h2/);
});

test('R5: README first-run step 4 points at the guided Meta wizard on /setup and Settings Channels', () => {
  const readme = readRoot('README.md');
  const step4 = readme.split('4. **Connect your Meta business**')[1].split('5. **Publish and test**')[0];
  assert.match(step4, /guided wizard in `\/setup`/);
  assert.match(step4, /Settings → Channels/);
  assert.match(step4, /`\/connect` is the WhatsApp onboarding wizard/);
  assert.doesNotMatch(step4, /guided wizard in `\/connect`/);
  assert.doesNotMatch(step4, /Channels & Meta/);
});

test('R6: dead live-call promises are removed from onboarding and active app copy', () => {
  for (const lang of ['en', 'id']) {
    const onboarding = read(`lib/i18n/dictionaries/onboarding.${lang}.ts`);
    for (const key of ['leadMeta', 'leadConnected', 'stepDone', 'setupTitle']) {
      assert.doesNotMatch(onboarding, new RegExp(`\\b${key}:`), `onboarding.${lang}: dead ${key}`);
    }
    const dashboard = read(`lib/i18n/dictionaries/dashboard.${lang}.ts`);
    assert.doesNotMatch(dashboard, /Test a call|Uji panggilan/);
    const ops = read(`lib/i18n/dictionaries/ops.${lang}.ts`);
    assert.doesNotMatch(ops, /Test Call|Panggilan Uji|Start a test call|Mulai panggilan uji|Try the voice agent straight/);
    const help = read(`lib/i18n/dictionaries/help.${lang}.ts`);
    assert.doesNotMatch(help, /Are calls recorded|Apakah panggilan direkam|tap the circle|ketuk lingkaran/);
    const account = read(`lib/i18n/dictionaries/account.${lang}.ts`);
    assert.doesNotMatch(account, /Browser test call|Uji panggilan browser|Test calls are always on|Panggilan uji selalu aktif/);
  }
  const uji = read('app/(app)/agents/uji/page.tsx');
  assert.doesNotMatch(uji, /used by real calls|used for real calls/);
  assert.doesNotMatch(uji, /customer calls use the published version/);
  assert.match(uji, /customer conversations/);
  assert.match(uji, /customer chats use the published version/);
  const realtime = read('app/(app)/realtime/page.tsx');
  assert.match(realtime, /rt\.testCall\.startLabel/);
  assert.doesNotMatch(realtime, /t\.widget\.tapToTalk/);
});

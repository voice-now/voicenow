// Regression for BUG-12: English agent screens translate built-in flow labels
// and example utterances instead of showing Indonesian catalogue strings.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');
const source = readFileSync(path.join(WEB_DIR, 'lib/flow/display.ts'), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});
const mod = { exports: {} };
new Function('module', 'exports', 'require', outputText)(mod, mod.exports, () => ({}));
const d = mod.exports;

test('built-in needs, fields and templates have English display labels', () => {
  assert.equal(d.displayNeedName('Janji periksa', 'en'), 'Appointment');
  assert.equal(d.displayNeedName('Minta dihubungi', 'en'), 'Callback request');
  assert.equal(d.displayNeedName('Janji periksa', 'id'), 'Janji periksa');
  assert.equal(d.displayTemplateName('receptionist', 'Resepsionis', 'en'), 'Receptionist');
  assert.equal(d.displayFieldLabel('layanan', 'Layanan', 'en'), 'Service');
  assert.equal(d.displayFieldAsk('Untuk tanggal berapa?', 'tanggal', 'en'), 'For which date?');
  assert.equal(d.displayNeedSample('Saya mau bikin janji periksa besok.', 'janji', 'en'), 'I would like to book an appointment for tomorrow.');
});

test('tenant-edited names fall through unchanged', () => {
  assert.equal(d.displayNeedName('Custom consultation', 'en'), 'Custom consultation');
  assert.equal(d.displayNeedSample('My own sample text', 'janji', 'en'), 'My own sample text');
  assert.equal(d.displayFieldLabel('custom', 'Custom field', 'en'), 'Custom field');
});

test('agent screens pass the interface locale into the display helpers', () => {
  const alur = readFileSync(path.join(WEB_DIR, 'app/(app)/agents/alur/page.tsx'), 'utf8');
  const uji = readFileSync(path.join(WEB_DIR, 'app/(app)/agents/uji/page.tsx'), 'utf8');
  assert.match(alur, /displayNeedName/);
  assert.match(alur, /displayTemplateName/);
  assert.match(alur, /displayFieldLabel/);
  assert.match(uji, /displayNeedSample/);
});

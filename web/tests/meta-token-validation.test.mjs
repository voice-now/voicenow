/**
 * Meta access-token shape validation and honest copy.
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
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX,
      target: ts.ScriptTarget.ES2022,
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

const icon = () => null;
const icons = new Proxy({}, { get: () => icon });
const connectValues = load('components/onboarding/connect-values.tsx', {
  react: React,
  'lucide-react': icons,
  '@/components/ui/button': { Button: ({ children, ...props }) => React.createElement('button', props, children) },
  '@/lib/i18n/use-t': { useT: () => ({ t: { onboarding: { wizard: { values: {} } } } }) },
  '@/lib/onboarding': { problemFrom: () => ({}), saveSecrets: async () => ({}) },
  '@/components/onboarding/wizard-parts': {
    Field: () => null,
    InlineProblem: () => null,
    StepFrame: () => null,
    useFieldId: (id) => id,
  },
});
const { isValidMetaAccessToken } = connectValues;

const EAA = 'EAA' + 'a'.repeat(150);
const EAG = 'EAG' + 'b'.repeat(150);
const EAZ = 'EAZ' + 'c'.repeat(150);

test('connect-values accepts legacy EAA, modern EAG and other EA[A-Z] tokens over 100 characters', () => {
  assert.equal(isValidMetaAccessToken(EAA), true);
  assert.equal(isValidMetaAccessToken(EAG), true);
  assert.equal(isValidMetaAccessToken(EAZ), true);
  assert.equal(isValidMetaAccessToken(`  ${EAG}  `), true);
  assert.equal(isValidMetaAccessToken('EAZ' + 'aB3_-'.repeat(40)), true);
});

test('connect-values rejects short, 32-char, non-EA, lowercase and whitespace values', () => {
  for (const bad of [
    'EAA' + 'a'.repeat(96), // 99 characters
    'EAA' + 'a'.repeat(97), // exactly 100 characters
    'EA' + 'a'.repeat(150),
    'EAG' + 'b'.repeat(100) + ' ' + 'b'.repeat(10),
    'EAG' + 'b'.repeat(100) + '\n' + 'b'.repeat(10),
    'Eaa' + 'b'.repeat(150),
    'eag' + 'b'.repeat(150),
    'EAG' + 'b'.repeat(100) + '+' + 'b'.repeat(10),
    'deadbeef'.repeat(4),
    'voice-now-verify-token',
    '',
  ]) {
    assert.equal(isValidMetaAccessToken(bad), false, `unexpectedly accepted ${JSON.stringify(bad.slice(0, 16))}`);
  }
});

test('wizard and token-link copy match the EA[A-Z] rule in both languages', () => {
  const en = load('lib/i18n/dictionaries/onboarding.en.ts').onboardingEn;
  const id = load('lib/i18n/dictionaries/onboarding.id.ts').onboardingId;
  for (const values of [en.wizard.values, id.wizard.values]) {
    assert.match(values.tokenHint, /EA/);
    assert.match(values.tokenHint, /EAA/);
    assert.match(values.tokenHint, /EAG/);
    assert.match(values.tokenHint, /100/);
    assert.match(values.invalidToken, /EA/);
    assert.match(values.invalidToken, /EAA/);
    assert.match(values.invalidToken, /EAG/);
    assert.match(values.invalidToken, /100/);
    assert.doesNotMatch(values.tokenHint, /starts with EAA and/);
    assert.doesNotMatch(values.invalidToken, /starts with EAA and/);
  }
  assert.match(id.wizard.values.tokenHint, /Diawali EA/);
  assert.match(id.wizard.values.invalidToken, /bukan token akses WhatsApp/i);

  const wizard = read('components/integrations/guided-meta-wizard.tsx');
  assert.match(wizard, /EAA\/EAG/);
  assert.match(wizard, /100\+ chars/);
  assert.match(wizard, /\^EA\[A-Z\]\[A-Za-z0-9_-\]\*\$/);
  assert.doesNotMatch(wizard, /starts with EAA/);
  assert.doesNotMatch(wizard, /EAAG/);

  const tokenPage = read('app/(app)/connect/whatsapp-token/whatsapp-token-link-page.tsx');
  assert.match(tokenPage, /\^EA\[A-Z\]\[A-Za-z0-9_-\]\*\$/);
  assert.match(tokenPage, /token\.length <= 100/);
  assert.match(tokenPage, /starts with EA \(such as EAA or EAG\)/);
  assert.doesNotMatch(tokenPage, /EAAG/);

  const connect = read('components/onboarding/connect-values.tsx');
  assert.match(connect, /\^EA\[A-Z\]\[A-Za-z0-9_-\]\*\$/);
  assert.match(connect, /token\.length > 100/);
});

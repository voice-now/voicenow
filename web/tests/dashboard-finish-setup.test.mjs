/**
 * Finish setup reminder: visibility rules, EN/ID render, and the unchanged
 * step-5 completion contract.
 *
 * Run: cd web && node --test tests/dashboard-finish-setup.test.mjs
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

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
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, (id) => {
    if (id in imports) return imports[id];
    if (id.startsWith('.')) return load(path.relative(ROOT, path.resolve(path.dirname(filename), id)), imports);
    return require(id);
  });
  return evaluated.exports;
}

const en = load('lib/i18n/dictionaries/dashboard.en.ts').dashboardEn;
const id = load('lib/i18n/dictionaries/dashboard.id.ts').dashboardId;
const { shouldShowFinishSetup } = load('lib/dashboard/finish-setup.ts');

function renderReminder(locale, kind = 'setup', href = '/start/whatsapp') {
  const dictionary = locale === 'id' ? id : en;
  const mod = load('components/dashboard/finish-setup-reminder.tsx', {
    react: React,
    'next/link': { default: ({ children, ...props }) => React.createElement('a', props, children) },
    '@/lib/i18n/use-t': { useT: () => ({ t: { dashboard: dictionary } }) },
    'lucide-react': new Proxy({}, { get: () => () => React.createElement('svg') }),
  });
  return renderToStaticMarkup(React.createElement(mod.FinishSetupReminder, { kind, href }));
}

const base = {
  isStaff: false,
  setup: true,
  status: 'draft',
  waStatus: 'loading',
  connected: false,
  currentLabel: 'test',
};

test('the reminder shows only for an incomplete owner, never staff or a connected number', () => {
  assert.equal(shouldShowFinishSetup(base), true);
  assert.equal(shouldShowFinishSetup({ ...base, isStaff: true }), false);
  assert.equal(shouldShowFinishSetup({ ...base, connected: true }), false);
  assert.equal(shouldShowFinishSetup({ ...base, status: 'active' }), false);
  assert.equal(shouldShowFinishSetup({ ...base, waStatus: 'logged_in' }), false);
  assert.equal(shouldShowFinishSetup({ ...base, status: 'expired' }), false);
  assert.equal(shouldShowFinishSetup({ ...base, status: 'suspended' }), false);
  // The SetupGuide already exposes the same Connect WhatsApp CTA on this step.
  assert.equal(shouldShowFinishSetup({ ...base, currentLabel: 'connect' }), false);
});

test('outside the setup guide a known disconnected channel shows the reminder', () => {
  const active = { ...base, setup: false, status: 'published', waStatus: 'offline', currentLabel: 'publish' };
  assert.equal(shouldShowFinishSetup(active), true);
  assert.equal(shouldShowFinishSetup({ ...active, waStatus: 'qr_pending' }), true);
  assert.equal(shouldShowFinishSetup({ ...active, waStatus: 'unknown' }), false);
  assert.equal(shouldShowFinishSetup({ ...active, waStatus: 'loading' }), false);
  assert.equal(shouldShowFinishSetup({ ...active, status: 'active', waStatus: 'offline' }), false);
});

test('the setup reminder renders EN and ID copy with one primary link', () => {
  const html = renderReminder('en', 'setup', '/start/whatsapp');
  assert.match(html, /data-testid="finish-setup-reminder"/);
  assert.match(html, /Finish setup/);
  assert.match(html, /Connect WhatsApp and finish agent setup/);
  assert.match(html, /href="\/start\/whatsapp"/);
  assert.match(html, /min-h-11/);
  assert.match(html, /aria-labelledby="finish-setup-title"/);

  const htmlId = renderReminder('id', 'connect', '/connect');
  assert.match(htmlId, /Selesaikan penyiapan/);
  assert.match(htmlId, /Hubungkan WhatsApp agar agen bisa menerima pesan/);
  assert.match(htmlId, /Hubungkan WhatsApp/);
  assert.match(htmlId, /href="\/connect"/);
});

test('the reminder is hidden when the channel is connected', () => {
  assert.equal(shouldShowFinishSetup({ ...base, connected: true }), false);
  assert.equal(shouldShowFinishSetup({ ...base, status: 'active' }), false);
  assert.equal(shouldShowFinishSetup({ ...base, waStatus: 'logged_in' }), false);
  const connected = shouldShowFinishSetup({ ...base, connected: true });
  assert.equal(connected ? renderReminder('en') : '', '');
});

test('the setup step 5 contract stays shared with the dashboard console', () => {
  // The dashboard page and SetupGuide are owned by AB-FE-CONSOLE (Wave 2), so
  // this branch only asserts the contract they import, not their markup.
  assert.match(read('lib/start/model.ts'), /MODEL_ONBOARDING_STEP = 5/);
  assert.match(read('lib/start/tenant.ts'), /return step >= 5/);
  const reminder = read('components/dashboard/finish-setup-reminder.tsx');
  assert.match(reminder, /data-testid="finish-setup-reminder"/);
  assert.match(reminder, /aria-labelledby="finish-setup-title"/);
  assert.match(reminder, /min-h-11/);
  assert.doesNotMatch(reminder, /localStorage|sessionStorage/);
});

test('the dashboard copy has the same Finish setup shape in EN and ID', () => {
  assert.deepEqual(Object.keys(en.finishSetup).sort(), Object.keys(id.finishSetup).sort());
  assert.equal(en.finishSetup.title, 'Finish setup');
  assert.equal(id.finishSetup.title, 'Selesaikan penyiapan');
  assert.equal(en.finishSetup.setupCta, 'Continue setup');
  assert.equal(id.finishSetup.connectCta, 'Hubungkan WhatsApp');
});

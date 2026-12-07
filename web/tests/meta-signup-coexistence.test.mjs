import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';

const require = createRequire(import.meta.url);
function load(path, imports = {}) {
  const source = readFileSync(new URL(path, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022,
  } });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, id => imports[id] ?? require(id));
  return evaluated.exports;
}

const copy = load('../lib/i18n/dictionaries/meta-signup.ts');
const label = (key, locale) => copy.metaSignupLabel(key, locale);
const escapeHtml = text => text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;').replace(/'/g, '&#x27;');

const modeImports = locale => ({
  '@/lib/i18n/use-t': { useT: () => ({ locale }) },
  '@/lib/i18n/dictionaries/meta-signup': copy,
  '@/components/ui/card': { Card: 'div' },
  '@/components/ui/button': { Button: 'button' },
  'next/link': { default: 'a' },
  'lucide-react': { Check: 'span' },
});
const loadMode = locale => load('../components/integrations/meta-channel-mode.tsx', modeImports(locale));
const renderMode = (locale, value = null, onSelect = () => {}) => renderToStaticMarkup(
  React.createElement(loadMode(locale).MetaChannelMode, { value, onSelect }));

function renderSignup(locale, status, mode) {
  const { MetaSignup } = load('../components/integrations/meta-signup.tsx', {
    '@/lib/i18n/use-t': { useT: () => ({ locale }) },
    '@/lib/i18n/dictionaries/meta-signup': copy,
    '@/components/ui/button': { Button: 'button' },
    '@/lib/api': {},
    '@/lib/meta-signup-events': {},
    '@tanstack/react-query': { useQuery: () => ({ data: status }), useQueryClient: () => ({ invalidateQueries() {} }) },
  });
  return renderToStaticMarkup(React.createElement(MetaSignup, { mode }));
}

const checks = {
  checked_at: '2026-11-27T04:00:00Z',
  permissions: { whatsapp_business_management: true, whatsapp_business_messaging: true },
  subscribed: true, phone_status: 'CONNECTED', calling: 'DISABLED', onboarding_mode: 'coexistence',
};
const boundCoexistence = (sync, next = null) => ({
  available: true, bound: true, binding_key: 'a'.repeat(64), checks,
  mode: 'coexistence', calling_supported: false, sync, next_required_action: next,
});
const UNBOUND = {
  available: true, bound: false, checks: null, mode: null,
  calling_supported: null, sync: { contacts: null, history: null }, next_required_action: null,
};

// ------------------------------------------------------------ pemilih mode §1

test('the mode picker shows both ways with the copy pack §1 wording in ID and EN', () => {
  for (const locale of ['id', 'en']) {
    const html = renderMode(locale);
    for (const key of ['modeTitle', 'modeSub', 'modeStandardTitle', 'modeStandardBody',
      'modeStandardWarning', 'modeStandardAction', 'modeCoexistenceTitle', 'modeCoexistenceBody',
      'modeCoexistenceWarning', 'modeCoexistenceAction', 'modeHelpLink', 'modeRequirement']) {
      assert.ok(html.includes(escapeHtml(label(key, locale))), `${locale}:${key}`);
    }
    assert.match(html, /href="\/guide\/menghubungkan-whatsapp"/);
    // Two cards, one choice: no checkboxes and no "both" state.
    assert.equal((html.match(/aria-pressed="false"/g) || []).length, 2);
    assert.doesNotMatch(html, /type="checkbox"/);
  }
});

test('card bodies stay jargon-free while the titles may name the API', () => {
  for (const locale of ['id', 'en']) {
    const html = renderMode(locale);
    assert.match(label('modeStandardTitle', locale), /API/);
    for (const key of ['modeStandardBody', 'modeCoexistenceBody']) {
      const body = label(key, locale);
      assert.doesNotMatch(body, /API|webhook|embedded/i, `${locale}:${key}`);
      assert.ok(html.includes(escapeHtml(body)), `${locale}:${key} rendered`);
    }
    // The warnings are their own copy pack lines (§1 names Calling API there) and
    // are checked as present instead of being treated as card body.
    assert.ok(html.includes(escapeHtml(label('modeStandardWarning', locale))));
    assert.ok(html.includes(escapeHtml(label('modeCoexistenceWarning', locale))));
  }
});

test('choosing the second card forwards the coexistence mode', () => {
  const { MetaChannelMode } = loadMode('id');
  const selected = [];
  const tree = MetaChannelMode({ value: null, onSelect: mode => selected.push(mode) });
  const buttons = [];
  const walk = node => {
    if (Array.isArray(node)) return node.forEach(walk);
    if (!node || typeof node !== 'object' || !node.props) return;
    if (typeof node.props.onClick === 'function') buttons.push(node.props);
    walk(node.props.children);
  };
  walk(tree);
  assert.equal(buttons.length, 2);
  buttons.forEach(props => props.onClick());
  assert.deepEqual(selected, ['standard', 'coexistence']);
});

test('the selection is exposed through aria-pressed for the chosen card', () => {
  const html = renderMode('id', 'coexistence');
  assert.equal((html.match(/aria-pressed="true"/g) || []).length, 1);
  const pressed = html.indexOf('aria-pressed="true"');
  // The pressed button belongs to the coexistence card, not the standard one.
  assert.ok(pressed > html.indexOf(escapeHtml(label('modeCoexistenceTitle', 'id'))));
  assert.ok(pressed > html.indexOf(escapeHtml(label('modeStandardAction', 'id'))));
});

// --------------------------------------------- prop mode mengalir ke MetaSignup

test('the coexistence mode prop swaps the signup intro for the §3 confirmation steps', () => {
  const coexistence = renderSignup('id', UNBOUND, 'coexistence');
  for (const key of ['coexistStep1', 'coexistStep2', 'coexistStep3', 'coexistStep4', 'coexistStep5']) {
    assert.ok(coexistence.includes(escapeHtml(label(key, 'id'))), key);
  }
  assert.ok(coexistence.includes(escapeHtml(label('prepare', 'id'))));
  assert.ok(!coexistence.includes(escapeHtml(label('intro', 'id'))));
  const standard = renderSignup('id', UNBOUND, 'standard');
  assert.ok(standard.includes(escapeHtml(label('intro', 'id'))));
  // The API-only path requires deleting the WhatsApp Business account first (Meta rule).
  assert.ok(standard.includes(escapeHtml(label('standardStep1', 'id'))));
  assert.ok(standard.includes(escapeHtml(label('standardStep2', 'id'))));
  assert.ok(!standard.includes(escapeHtml(label('coexistStep1', 'id'))));
});

// ------------------------------------------------------- status §4 coexistence

test('coexistence status says AI calls are inactive and offers the sync action', () => {
  const html = renderSignup('id', boundCoexistence({ contacts: null, history: null }, 'sync_contacts'),
    'coexistence');
  assert.ok(html.includes(escapeHtml(label('statusCoexistence', 'id'))));
  assert.ok(html.includes(escapeHtml(label('callingInactive', 'id'))));
  assert.ok(html.includes(escapeHtml(label('syncContacts', 'id'))));
  assert.ok(html.includes(escapeHtml(label('modeCoexistenceBadge', 'id'))));
  // Calling is not a permission row on this path, and no sync sentence is claimed yet.
  assert.doesNotMatch(html, /Calling API/);
  assert.ok(!html.includes(escapeHtml(label('syncRunning', 'id'))));
  assert.ok(!html.includes(escapeHtml(label('syncDone', 'id'))));
});

test('sync running, done and failed each render their own sentence', () => {
  const running = renderSignup('id', boundCoexistence(
    { contacts: { state: 'requested', requested_at: 't0' }, history: null }), 'coexistence');
  assert.ok(running.includes(escapeHtml(label('syncRunning', 'id'))));
  assert.ok(!running.includes(escapeHtml(label('syncContacts', 'id'))));
  assert.ok(!running.includes(escapeHtml(label('syncHistoryDeclined', 'id'))));

  const done = renderSignup('id', boundCoexistence(
    { contacts: { state: 'completed' }, history: { state: 'completed' } }), 'coexistence');
  assert.ok(done.includes(escapeHtml(label('syncDone', 'id'))));
  assert.ok(!done.includes(escapeHtml(label('syncHistoryDeclined', 'id'))));

  const failed = renderSignup('id', boundCoexistence(
    { contacts: { state: 'completed' }, history: { state: 'failed', last_error: 'timeout' } }),
  'coexistence');
  assert.ok(failed.includes(escapeHtml(label('syncFailed', 'id'))));
  assert.ok(!failed.includes(escapeHtml(label('syncDone', 'id'))));
});

test('a history the customer declined gets its own neutral copy', () => {
  const declined = renderSignup('id', boundCoexistence({
    contacts: { state: 'completed' },
    history: { state: 'completed', last_error: 'customer_declined_history:2593109' },
  }), 'coexistence');
  assert.ok(declined.includes(escapeHtml(label('syncHistoryDeclined', 'id'))));
  assert.ok(!declined.includes(escapeHtml(label('syncDone', 'id'))));
  assert.ok(!declined.includes(escapeHtml(label('syncFailed', 'id'))));
});

test('the wrong-home refusals keep the copy pack §5 wording in both languages', () => {
  const refusals = [
    ['Nomor ini masih dipakai di aplikasi WhatsApp. Pilih cara kedua, atau lepas nomor dari aplikasi dulu.',
      'errorNumberInApp'],
    ['Nomor ini belum terpakai di aplikasi WhatsApp Business. Pilih cara pertama.', 'errorNumberNotInApp'],
    ['Pilihan Anda tidak cocok dengan hasil di Meta. Mulai lagi dan pilih cara yang sama.', 'errorModeMismatch'],
  ];
  for (const [message, key] of refusals) {
    for (const locale of ['id', 'en']) {
      assert.equal(copy.metaSignupError(message, locale), label(key, locale), `${locale}:${key}`);
    }
  }
});

test('an English coexistence status keeps the same shape', () => {
  const html = renderSignup('en', boundCoexistence(
    { contacts: { state: 'requested' }, history: null }), 'coexistence');
  assert.ok(html.includes(escapeHtml(label('callingInactive', 'en'))));
  assert.ok(html.includes(escapeHtml(label('syncRunning', 'en'))));
  assert.doesNotMatch(html, /Panggilan|tersalin|menyalin/);
});

test('the standard path keeps its own connected copy and calling row', () => {
  const html = renderSignup('id', {
    available: true, bound: true, binding_key: 'a'.repeat(64),
    checks: { ...checks, onboarding_mode: 'standard', calling: 'ENABLED' },
    mode: 'standard', calling_supported: true, sync: { contacts: null, history: null },
    next_required_action: null,
  }, 'standard');
  assert.ok(html.includes(escapeHtml(label('statusStandard', 'id'))));
  assert.ok(html.includes('Calling API'));
  assert.ok(!html.includes(escapeHtml(label('callingInactive', 'id'))));
  assert.ok(!html.includes(escapeHtml(label('statusCoexistence', 'id'))));
  assert.ok(!html.includes(escapeHtml(label('syncContacts', 'id'))));
});

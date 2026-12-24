// Instagram DM manual setup: EN/ID copy parity, EA[A-Z] validation, Inbox IG badge.
// Run: node --test web/tests/instagram-setup.test.mjs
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

function load(relative, imports = {}, cache = new Map()) {
  const filename = path.join(ROOT, relative);
  if (cache.has(filename)) return cache.get(filename);
  const source = readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX,
      target: ts.ScriptTarget.ES2022,
    },
  });
  const evaluated = { exports: {} };
  cache.set(filename, evaluated.exports);
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, (id) => {
    if (id in imports) return imports[id];
    if (id.startsWith('.')) {
      const resolved = path.relative(ROOT, path.resolve(path.dirname(filename), id));
      return load(resolved.endsWith('.ts') ? resolved : `${resolved}.ts`, imports, cache);
    }
    return require(id);
  });
  return evaluated.exports;
}

const setup = load('lib/instagram-setup.ts');
const view = load('lib/inbox-view.ts');
const en = load('lib/i18n/dictionaries/instagram.en.ts').instagramEn;
const id = load('lib/i18n/dictionaries/instagram.id.ts').instagramId;

const EAA = 'EAA' + 'a'.repeat(150);
const EAG = 'EAG' + 'b'.repeat(150);
const EAZ = 'EAZ' + 'c'.repeat(150);

test('instagram access token accepts EA[A-Z] tokens over 100 characters', () => {
  assert.equal(setup.isValidInstagramAccessToken(EAA), true);
  assert.equal(setup.isValidInstagramAccessToken(EAG), true);
  assert.equal(setup.isValidInstagramAccessToken(EAZ), true);
  assert.equal(setup.isValidInstagramAccessToken(`  ${EAG}  `), true);
  assert.equal(setup.isValidInstagramAccessToken('EAZ' + 'aB3_-'.repeat(40)), true);
});

test('instagram access token rejects short, 32-char, non-EA, lowercase and whitespace values', () => {
  for (const bad of [
    'EAA' + 'a'.repeat(96),
    'EAA' + 'a'.repeat(97),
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
    assert.equal(
      setup.isValidInstagramAccessToken(bad),
      false,
      `unexpectedly accepted ${JSON.stringify(bad.slice(0, 16))}`,
    );
  }
});

test('instagram Page ID and Professional account ID require 1-32 digits', () => {
  assert.equal(setup.isValidInstagramPageId('123456789012345'), true);
  assert.equal(setup.isValidInstagramPageId(' 42 '), true);
  assert.equal(setup.isValidInstagramPageId(''), false);
  assert.equal(setup.isValidInstagramPageId('12a45'), false);
  assert.equal(setup.isValidInstagramPageId('1'.repeat(33)), false);
  assert.equal(setup.isValidInstagramAccountId('17841400000000000'), true);
  assert.equal(setup.isValidInstagramAccountId(' 17841400000000000 '), true);
  assert.equal(setup.isValidInstagramAccountId(''), false);
  assert.equal(setup.isValidInstagramAccountId('1784-1400'), false);
  assert.equal(setup.isValidInstagramAccountId('9'.repeat(33)), false);
});

test('instagram status is honest: connected only when verified', () => {
  assert.equal(setup.instagramStatusKind(null), 'not_connected');
  assert.equal(setup.instagramStatusKind({ connected: false, verified: false }), 'not_connected');
  assert.equal(
    setup.instagramStatusKind({ connected: true, verified: false }),
    'verification_needed',
  );
  assert.equal(setup.instagramStatusKind({ connected: true, verified: true }), 'connected');
});

function shape(value, prefix = '') {
  return Object.entries(value).flatMap(([key, child]) => {
    const name = prefix ? `${prefix}.${key}` : key;
    if (typeof child === 'string') return [[name, 'string']];
    if (child && typeof child === 'object') return shape(child, name);
    return [[name, typeof child]];
  });
}

test('Instagram DM copy has EN and ID parity, EA token guidance, and both locales registered', () => {
  assert.deepEqual(shape(en), shape(id));
  for (const dict of [en, id]) {
    assert.match(dict.fields.accessTokenHint, /EA/);
    assert.match(dict.fields.accessTokenHint, /EAA/);
    assert.match(dict.fields.accessTokenHint, /EAG/);
    assert.match(dict.fields.accessTokenHint, /100/);
    assert.match(dict.errors.accessToken, /EA/);
    assert.match(dict.errors.accessToken, /EAA/);
    assert.match(dict.errors.accessToken, /EAG/);
    assert.match(dict.errors.accessToken, /100/);
    assert.ok(dict.fields.pageId.length > 0);
    assert.ok(dict.fields.igId.includes('Instagram'));
    assert.ok(dict.actions.verify.length > 0);
    assert.ok(dict.callback.label.length > 0);
    assert.ok(dict.report.title.length > 0);
  }
  assert.match(id.errors.accessToken, /bukan Page access token/i);
  assert.equal(en.actions.verify, 'Verify connection');
  assert.equal(id.actions.verify, 'Verifikasi koneksi');
  const useT = read('lib/i18n/use-t.ts');
  assert.match(useT, /instagram: instagramId/);
  assert.match(useT, /instagram: instagramEn/);
});

test('Instagram setup panel shows validation, callback URL, and honest verify controls', () => {
  const panel = read('components/integrations/instagram-setup-panel.tsx');
  assert.match(panel, /isValidInstagramPageId/);
  assert.match(panel, /isValidInstagramAccountId/);
  assert.match(panel, /isValidInstagramAccessToken/);
  assert.match(panel, /data-testid="instagram-page-id"/);
  assert.match(panel, /data-testid="instagram-ig-id"/);
  assert.match(panel, /data-testid="instagram-access-token"/);
  assert.match(panel, /data-testid="instagram-callback-url"/);
  assert.match(panel, /data-testid="instagram-verify-token"/);
  assert.match(panel, /data-testid="instagram-status-badge"/);
  assert.match(panel, /data-testid="instagram-save"/);
  assert.match(panel, /data-testid="instagram-verify"/);
  assert.match(panel, /data-testid="instagram-verify-report"/);
  assert.match(panel, /callbackNeedsPublicHttps/);
  assert.match(panel, /verified: data\.ready/);
  assert.doesNotMatch(panel, /setVerified\(true\)/, 'UI must never fake-connected locally');
  const channelsSection = read('components/settings/channels-integrations-section.tsx');
  assert.match(channelsSection, /<InstagramSetupPanel embedded \/>/);
  const setupPage = read('app/(app)/setup/page.tsx');
  assert.match(setupPage, /<InstagramSetupPanel \/>/);
});

test('Instagram threads render IG badge, inbound/outbound, handoff and bounded provider error in Inbox', () => {
  assert.equal(view.channelLabel('instagram'), 'Instagram');
  assert.equal(view.channelShort('instagram'), 'IG');
  const conversation = {
    conversation_id: 'instagram:17841400000000000:987654321098765',
    channel: 'instagram',
    mode: 'ai',
    state: 'ai_handling',
    generation: 1,
    title: '',
    assignee: null,
    handoff_reason: null,
    handoff_category: null,
    waiting_since: null,
  };
  assert.equal(view.contactLabel(conversation), 'Instagram user 098765');
  assert.equal(view.providerErrorForDisplay(null), null);
  assert.equal(view.providerErrorForDisplay('   '), null);
  const long = 'x'.repeat(400);
  const bounded = view.providerErrorForDisplay(long);
  assert.ok(bounded && bounded.length <= view.MAX_PROVIDER_ERROR_DISPLAY);
  assert.equal(view.MAX_PROVIDER_ERROR_DISPLAY, 240);

  const page = read('app/(app)/inbox/page.tsx');
  assert.match(page, /providerErrorForDisplay\(message\.provider_error\)/);
  assert.match(page, /data-testid="inbox-provider-error"/);
  assert.match(page, /data-testid="inbox-takeover"/);
  assert.match(page, /channelLabel\(conversation\.channel\)/);
  assert.match(page, /channelShort\(conversation\.channel\)/);
  assert.match(read('app/globals.css'), /\[data-channel='instagram'\]/);
});

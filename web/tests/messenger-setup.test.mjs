// Messenger manual setup: EN/ID copy parity, EA[A-Z] validation, Inbox rendering.
// Run: node --test web/tests/messenger-setup.test.mjs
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

const setup = load('lib/messenger-setup.ts');
const view = load('lib/inbox-view.ts');
const en = load('lib/i18n/dictionaries/messenger.en.ts').messengerEn;
const id = load('lib/i18n/dictionaries/messenger.id.ts').messengerId;

const EAA = 'EAA' + 'a'.repeat(150);
const EAG = 'EAG' + 'b'.repeat(150);
const EAZ = 'EAZ' + 'c'.repeat(150);

test('messenger access token accepts EA[A-Z] tokens over 100 characters', () => {
  assert.equal(setup.isValidMessengerAccessToken(EAA), true);
  assert.equal(setup.isValidMessengerAccessToken(EAG), true);
  assert.equal(setup.isValidMessengerAccessToken(EAZ), true);
  assert.equal(setup.isValidMessengerAccessToken(`  ${EAG}  `), true);
  assert.equal(setup.isValidMessengerAccessToken('EAZ' + 'aB3_-'.repeat(40)), true);
});

test('messenger access token rejects short, 32-char, non-EA, lowercase and whitespace values', () => {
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
      setup.isValidMessengerAccessToken(bad),
      false,
      `unexpectedly accepted ${JSON.stringify(bad.slice(0, 16))}`,
    );
  }
});

test('messenger page id requires 1-32 digits', () => {
  assert.equal(setup.isValidMessengerPageId('123456789012345'), true);
  assert.equal(setup.isValidMessengerPageId(' 42 '), true);
  assert.equal(setup.isValidMessengerPageId(''), false);
  assert.equal(setup.isValidMessengerPageId('12a45'), false);
  assert.equal(setup.isValidMessengerPageId('1'.repeat(33)), false);
});

test('messenger callback warns unless it is a public HTTPS URL', () => {
  assert.equal(setup.callbackNeedsPublicHttps('https://voice.example.test/api/meta/webhook'), false);
  assert.equal(setup.callbackNeedsPublicHttps('http://voice.example.test/api/meta/webhook'), true);
  assert.equal(setup.callbackNeedsPublicHttps('https://localhost/api/meta/webhook'), true);
  assert.equal(setup.callbackNeedsPublicHttps('https://127.0.0.1/api/meta/webhook'), true);
  assert.equal(setup.callbackNeedsPublicHttps('not a url'), true);
});

test('messenger status is honest: connected only when verified', () => {
  assert.equal(setup.messengerStatusKind(null), 'not_connected');
  assert.equal(setup.messengerStatusKind({ connected: false, verified: false }), 'not_connected');
  assert.equal(
    setup.messengerStatusKind({ connected: true, verified: false }),
    'verification_needed',
  );
  assert.equal(setup.messengerStatusKind({ connected: true, verified: true }), 'connected');
});

function shape(value, prefix = '') {
  return Object.entries(value).flatMap(([key, child]) => {
    const name = prefix ? `${prefix}.${key}` : key;
    if (typeof child === 'string') return [[name, 'string']];
    if (child && typeof child === 'object') return shape(child, name);
    return [[name, typeof child]];
  });
}

test('Messenger copy has EN and ID parity, EA token guidance, and both locales registered', () => {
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
    assert.ok(dict.actions.verify.length > 0);
    assert.ok(dict.callback.label.length > 0);
    assert.ok(dict.report.title.length > 0);
  }
  assert.match(id.errors.accessToken, /bukan Page access token/i);
  assert.equal(en.actions.verify, 'Verify connection');
  assert.equal(id.actions.verify, 'Verifikasi koneksi');
  const useT = read('lib/i18n/use-t.ts');
  assert.match(useT, /messenger: messengerId/);
  assert.match(useT, /messenger: messengerEn/);
});

test('Messenger setup panel shows validation, callback URL, and honest verify controls', () => {
  const panel = read('components/integrations/messenger-setup-panel.tsx');
  assert.match(panel, /isValidMessengerPageId/);
  assert.match(panel, /isValidMessengerAccessToken/);
  assert.match(panel, /data-testid="messenger-callback-url"/);
  assert.match(panel, /data-testid="messenger-verify-token"/);
  assert.match(panel, /data-testid="messenger-status-badge"/);
  assert.match(panel, /data-testid="messenger-save"/);
  assert.match(panel, /data-testid="messenger-verify"/);
  assert.match(panel, /data-testid="messenger-verify-report"/);
  assert.match(panel, /callbackNeedsPublicHttps/);
  assert.match(panel, /verified: data\.ready/);
  assert.doesNotMatch(panel, /setVerified\(true\)/, 'UI must never fake-connected locally');
  const channelsSection = read('components/settings/channels-integrations-section.tsx');
  assert.match(channelsSection, /<MessengerSetupPanel embedded \/>/);
});

test('Messenger threads render channel badge, handoff and bounded provider error in Inbox', () => {
  assert.equal(view.channelLabel('messenger'), 'Messenger');
  assert.equal(view.channelShort('messenger'), 'Msg');
  const conversation = {
    conversation_id: 'messenger:12345:987654321098765',
    channel: 'messenger',
    mode: 'ai',
    state: 'ai_handling',
    generation: 1,
    title: '',
    assignee: null,
    handoff_reason: null,
    handoff_category: null,
    waiting_since: null,
  };
  assert.equal(view.contactLabel(conversation), 'Messenger user 098765');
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
  assert.match(read('app/globals.css'), /\[data-channel='messenger'\]/);
});

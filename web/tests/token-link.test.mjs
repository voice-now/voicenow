// Regression for BUG-1: Next.js App Router strips `/connect/whatsapp-token#vnl_...`
// before a client useEffect reads location.hash. The server page must capture the
// fragment before hydration and the client must read that capture synchronously.
// Run: node --test web/tests/token-link.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');

function read(rel) {
  return readFileSync(path.join(WEB_DIR, rel), 'utf8');
}

function loadTs(rel) {
  const source = read(rel);
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  const mod = { exports: {} };
  new Function('module', 'exports', 'require', outputText)(mod, mod.exports, () => ({}));
  return mod.exports;
}

const helper = loadTs('lib/whatsapp-token-link.ts');

test.afterEach?.(() => helper.resetTokenLinkSecretMemory?.());

test('the fragment helpers strip the hash marker and keep the raw link secret', () => {
  assert.equal(helper.tokenLinkFragment('#vnl_fresh-123'), 'vnl_fresh-123');
  assert.equal(helper.tokenLinkFragment(''), '');
  assert.equal(helper.tokenLinkFragment('#'), '');
});

test('a pre-hydration capture survives a router stripping location.hash', () => {
  const original = globalThis.window;
  const calls = [];
  const fakeWindow = {
    __vnWhatsappTokenLinkSecret: 'vnl_captured-before-router',
    location: { hash: '', pathname: '/connect/whatsapp-token', search: '' },
    history: {
      state: { __NA: true },
      replaceState(...args) {
        calls.push(args);
      },
    },
  };
  try {
    globalThis.window = fakeWindow;
    helper.resetTokenLinkSecretMemory();
    assert.equal(helper.capturedTokenLinkSecret(), 'vnl_captured-before-router');
    helper.forgetTokenLinkSecret();
    assert.equal(fakeWindow.__vnWhatsappTokenLinkSecret, undefined);
    // A second mount (auth shell remount) still sees the captured secret even
    // after the fragment and window global were cleared.
    assert.equal(helper.capturedTokenLinkSecret(), 'vnl_captured-before-router');
    helper.clearTokenLinkSecret();
    assert.equal(helper.capturedTokenLinkSecret(), null);
    fakeWindow.location.hash = '#vnl_direct-fragment';
    assert.equal(helper.capturedTokenLinkSecret(), 'vnl_direct-fragment');
    helper.resetTokenLinkSecretMemory();
  } finally {
    if (original === undefined) delete globalThis.window;
    else globalThis.window = original;
  }
});

test('the server page captures the fragment before hydration and the client reads it synchronously', () => {
  const page = read('app/(app)/connect/whatsapp-token/page.tsx');
  const client = read('app/(app)/connect/whatsapp-token/whatsapp-token-link-page.tsx');
  const helperSource = read('lib/whatsapp-token-link.ts');

  const layout = read('app/layout.tsx');
  assert.match(layout, /TOKEN_LINK_CAPTURE_SCRIPT/);
  assert.match(layout, /<script[\s\S]{0,120}dangerouslySetInnerHTML=\{\{ __html: TOKEN_LINK_CAPTURE_SCRIPT \}\}/);
  assert.doesNotMatch(layout, /strategy="beforeInteractive"/);
  assert.match(page, /whatsapp-token-link-page/);
  assert.doesNotMatch(page, /TOKEN_LINK_CAPTURE_SCRIPT/);
  assert.match(helperSource, /window\.__vnWhatsappTokenLinkSecret\s*=\s*s/);
  assert.match(helperSource, /window\.location\.hash/);
  assert.doesNotMatch(helperSource, /console\.(log|info|debug|warn|error)|localStorage|sessionStorage|document\.cookie/);

  assert.match(client, /'use client'/);
  // Synchronous state initializer, not only an effect reading location.hash.
  assert.match(client, /useState<string \| null>\(\(\) => capturedTokenLinkSecret\(\)\)/);
  assert.match(client, /clearTokenLinkFragment\(\)/);
  assert.match(client, /forgetTokenLinkSecret\(\)/);
  assert.match(client, /clearTokenLinkSecret\(\)/);
  assert.doesNotMatch(client, /console\.(log|info|debug|warn|error)/);
});

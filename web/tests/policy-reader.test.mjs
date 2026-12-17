// Canonical policy reader (web/lib/policy.ts) — UI-R1 fail-closed contract.
// Run: node --test web/tests/policy-reader.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');
for (const f of ['lib/api.ts', 'lib/runtime-env.ts', 'lib/policy.ts']) {
  assert.ok(fs.existsSync(path.join(WEB_DIR, f)), `missing ${f}`);
}
const apiSrc = fs.readFileSync(path.join(WEB_DIR, 'lib', 'api.ts'), 'utf8');
assert.ok(apiSrc.includes('getApiBase'), 'api.ts must expose configured base contract');

const envSrc = fs.readFileSync(path.join(WEB_DIR, 'lib', 'runtime-env.ts'), 'utf8');
assert.ok(envSrc.includes('NEXT_PUBLIC_API_BASE_URL'), 'runtime-env.ts must read configured base');

const policySrc = fs.readFileSync(path.join(WEB_DIR, 'lib', 'policy.ts'), 'utf8');
assert.ok(policySrc.includes('buildApiUrl'), 'policy.ts must use canonical buildApiUrl');
assert.ok(!policySrc.includes('window.location.origin'), 'policy.ts must not use same-origin fallback');
assert.ok(!policySrc.includes("fetch('/api/policy'"), 'policy.ts must not use raw relative fetch');

const js = ts.transpileModule(policySrc, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText;
const mod = { exports: {} };
const CONFIGURED_BASE = 'http://127.0.0.1:3463';
const SAME_ORIGIN_BASE = 'http://127.0.0.1:9999';
const stubApi = {
  buildApiUrl: (p) => `${CONFIGURED_BASE}${p}`,
  ApiError: class ApiError extends Error {},
};
const req = (name) => (name === './api' ? stubApi : {});
new Function('module', 'exports', 'require', js)(mod, mod.exports, req);
const { isPolicyMetadata, policyFailureMessage, POLICY_DEFAULT, readPolicy } = mod.exports;

test('accepts exact contract candidate + active-with-date', () => {
  assert.equal(isPolicyMetadata({ terms_version: 'v1.9', privacy_version: 'v1.7', consent_version: 'c1.6', status: 'candidate', effective_at: null }), true);
  assert.equal(isPolicyMetadata({ terms_version: 'v1.9', privacy_version: 'v1.7', consent_version: 'c1.6', status: 'active', effective_at: '2026-11-01T00:00:00Z' }), true);
});

test('accepts actual backend UTC +00:00 forms incl fractions', () => {
  const base = { terms_version: 'v1.9', privacy_version: 'v1.7', consent_version: 'c1.6', status: 'active' };
  assert.equal(isPolicyMetadata({ ...base, effective_at: '2026-10-16T16:33:34.430000+00:00' }), true);
  assert.equal(isPolicyMetadata({ ...base, effective_at: '2026-11-01T00:00:00+00:00' }), true);
  assert.equal(isPolicyMetadata({ ...base, effective_at: '2026-11-01T00:00:00.123456789Z' }), true);
  assert.equal(isPolicyMetadata({ ...base, effective_at: '2024-02-29T12:00:00Z' }), true);
});

test('accepts Python microsecond rollover fractions without inventing a second', () => {
  const base = { terms_version: 'v1.9', privacy_version: 'v1.7', consent_version: 'c1.6', status: 'active' };
  for (const high of [
    '2026-11-01T00:00:00.999999Z',
    '2026-11-01T00:00:00.999999+00:00',
    '2026-11-01T00:00:59.9999999Z',
  ]) {
    assert.equal(isPolicyMetadata({ ...base, effective_at: high }), true, `must accept ${high}`);
  }
});

test('rejects invalid-calendar Z and non-UTC offsets', () => {
  const base = { terms_version: 'v1.9', privacy_version: 'v1.7', consent_version: 'c1.6', status: 'active' };
  for (const bad of [
    '2026-02-30T00:00:00Z',
    '2026-02-30T00:00:00+00:00',
    '2025-02-29T12:00:00Z',
    '2026-04-31T12:00:00Z',
    '2026-13-01T00:00:00Z',
    '2026-11-01T25:00:00Z',
    '2026-11-01T00:00:00+07:00',
    '2026-11-01T00:00:00.123+05:00',
    '2026-11-01T00:00:00',
    '2026-11-01',
  ]) {
    assert.equal(isPolicyMetadata({ ...base, effective_at: bad }), false, `must reject ${bad}`);
  }
});

test('rejects unknown versions / malformed date / active-null', () => {
  const base = { terms_version: 'v1.9', privacy_version: 'v1.7', consent_version: 'c1.6', status: 'candidate', effective_at: null };
  assert.equal(isPolicyMetadata({ ...base, terms_version: 'v1.8', privacy_version: 'v1.6' }), false);
  assert.equal(isPolicyMetadata({ ...base, terms_version: 'v9.9' }), false);
  assert.equal(isPolicyMetadata({ ...base, privacy_version: 'v9.9' }), false);
  assert.equal(isPolicyMetadata({ ...base, consent_version: 'c9.9' }), false);
  assert.equal(isPolicyMetadata({ ...base, status: 'active', effective_at: null }), false);
  assert.equal(isPolicyMetadata({ ...base, status: 'active', effective_at: 'not-a-date' }), false);
  assert.equal(isPolicyMetadata({ ...base, status: 'draft', effective_at: null }), false);
  assert.equal(isPolicyMetadata(null), false);
  assert.equal(isPolicyMetadata([base]), false);
  assert.equal(isPolicyMetadata('v1.6'), false);
  // NLC-C: tuple kandidat yang dipensiunkan (v1.5/v1.2/c1.2) dan tuple campuran
  // ditolak — bundle hanya mencatat consent untuk teks yang ia render.
  assert.equal(isPolicyMetadata({ terms_version: 'v1.5', privacy_version: 'v1.2', consent_version: 'c1.2', status: 'candidate', effective_at: null }), false);
  assert.equal(isPolicyMetadata({ ...base, terms_version: 'v1.5' }), false);
  assert.equal(isPolicyMetadata({ ...base, consent_version: 'c1.2' }), false);
});
test('failure messages block consent with retry', () => {
  for (const f of [
    { kind: 'network', detail: 'x' },
    { kind: 'http', status: 401, detail: '' },
    { kind: 'http', status: 404, detail: '' },
    { kind: 'malformed', detail: 'bad' },
  ]) {
    assert.match(policyFailureMessage(f, 'id'), /Coba lagi|masuk/i);
    assert.match(policyFailureMessage(f, 'en'), /Retry|sign-in/i);
  }
});

test('pinned default is candidate/null draft, never active', () => {
  assert.deepEqual(POLICY_DEFAULT, { terms_version: 'v1.9', privacy_version: 'v1.7', consent_version: 'c1.6', status: 'candidate', effective_at: null });
});

test('consent-card + queries consume the single reader', () => {
  const card = fs.readFileSync(path.join(WEB_DIR, 'components', 'onboarding', 'consent-card.tsx'), 'utf8');
  assert.ok(card.includes('readPolicy'), 'consent-card must use canonical readPolicy');
  assert.ok(!card.includes("fetch('/api/policy'"), 'consent-card must not raw-fetch policy');
  assert.ok(!card.includes('window.location.origin'), 'consent-card must not use same-origin fallback');
  assert.ok(card.includes('recordConsent') && card.includes('acknowledged'), 'recordConsent must bind acknowledged snapshot');
  assert.ok(card.includes('consent-policy-error') && card.includes('consent-policy-retry'), 'card must show retry + block on failure');
  const q = fs.readFileSync(path.join(WEB_DIR, 'lib', 'queries.ts'), 'utf8');
  assert.ok(!q.includes("fetch('/api/policy'"), 'queries must not duplicate raw policy fetch');
  const connect = fs.readFileSync(path.join(WEB_DIR, 'components', 'integrations', 'connect-whatsapp-dialog.tsx'), 'utf8');
  assert.ok(connect.includes('recordConsent(tenantId, true, acknowledged'), 'connect dialog must record the acknowledged snapshot');
  assert.ok(connect.includes('if (!acknowledged || !consentReady)'), 'connect dialog guards on ready+ack snapshot');
  assert.ok(connect.includes('onSnapshotChange={setAcknowledged}') && connect.includes('recoveryNonce={recovery}'), 'connect dialog passes snapshot/recovery to the card');
  const dialog = fs.readFileSync(path.join(WEB_DIR, 'components', 'consent', 'consent-dialog.tsx'), 'utf8');
  assert.ok(dialog.includes('recordConsent(tenantId, true, snapshot') && dialog.includes('!ready || !snapshot'), 'consent dialog guards and records its acknowledged snapshot');
  const cardAck = fs.readFileSync(path.join(WEB_DIR, 'components', 'onboarding', 'consent-card.tsx'), 'utf8');
  assert.ok(cardAck.includes('onCheckedChange'), 'ack must bind to explicit checkbox event');
  assert.ok(cardAck.includes('setAck(null)'), 'metadata change/unavailable must clear ack');
  assert.ok(cardAck.includes('recoveryNonce') && cardAck.includes('refetchPolicy'), 'card must reread fresh policy on recovery signal');
  assert.ok(!cardAck.includes('ackKey'), 'no auto-ack derived from refetch while checked');
  assert.ok(cardAck.includes('docKey') && cardAck.includes('tenantId') && cardAck.includes('locale'), 'displayed doc identity binds tenant+locale+metadata');
});

// --- readPolicy behavior: actual production function with request spy ---
const VALID_BODY = {
  terms_version: 'v1.9',
  privacy_version: 'v1.7',
  consent_version: 'c1.6',
  status: 'candidate',
  effective_at: null,
};

function spyFetch(routes) {
  const calls = [];
  const fn = async (url) => {
    calls.push(String(url));
    const u = String(url);
    for (const [match, respond] of routes) {
      if (u.startsWith(match)) return respond(u);
    }
    throw new Error(`unexpected fetch ${u}`);
  };
  return { calls, fn };
}

const okJson = (obj) => ({ ok: true, status: 200, json: async () => obj, text: async () => JSON.stringify(obj) });
const errStatus = (status, body = '') => ({ ok: false, status, text: async () => body });

test('readPolicy uses the configured origin only — no same-origin fallback', async () => {
  const { calls, fn } = spyFetch([[CONFIGURED_BASE, () => okJson({ policy: VALID_BODY })]]);
  const prev = globalThis.fetch;
  globalThis.fetch = fn;
  try {
    const read = await readPolicy();
    assert.equal(read.ok, true);
    assert.ok(calls.length === 1, `exactly one outbound request, got ${calls.length}`);
    assert.ok(calls[0].startsWith(CONFIGURED_BASE), 'request hits configured base');
  } finally {
    globalThis.fetch = prev;
  }
});

test('readPolicy fails closed on 500 even when same-origin would be valid', async () => {
  const { calls, fn } = spyFetch([
    [CONFIGURED_BASE, () => errStatus(500, 'boom')],
    [SAME_ORIGIN_BASE, () => okJson({ policy: VALID_BODY })],
  ]);
  const prev = globalThis.fetch;
  globalThis.fetch = fn;
  try {
    const read = await readPolicy();
    assert.equal(read.ok, false);
    assert.equal(read.failure.kind, 'http');
    assert.equal(read.failure.status, 500);
    assert.ok(calls.length === 1, `no second-origin retry, got ${calls.join(',')}`);
    assert.ok(calls.every((c) => c.startsWith(CONFIGURED_BASE)), 'only configured origin attempted');
  } finally {
    globalThis.fetch = prev;
  }
});

test('readPolicy fails closed on network error with no second request', async () => {
  let n = 0;
  const prev = globalThis.fetch;
  globalThis.fetch = async (url) => { n += 1; assert.ok(String(url).startsWith(CONFIGURED_BASE)); throw new TypeError('fetch failed'); };
  try {
    const read = await readPolicy();
    assert.equal(read.ok, false);
    assert.equal(read.failure.kind, 'network');
    assert.equal(n, 1);
  } finally {
    globalThis.fetch = prev;
  }
});

test('readPolicy fails closed on 401/404/malformed/null/array bodies', async () => {
  const bodies = [
    ['s401', errStatus(401, 'login'), 'http'],
    ['s404', errStatus(404, 'missing'), 'http'],
    ['badjson-shape', okJson({ policy: { ...VALID_BODY, consent_version: 'c9.9' } }), 'malformed'],
    ['null-body', okJson(null), 'malformed'],
    ['array-body', okJson([VALID_BODY]), 'malformed'],
    ['policy-null-json', { ok: true, status: 200, json: async () => { throw new SyntaxError('bad'); }, text: async () => '{' }, 'malformed'],
  ];
  for (const [name, resp, kind] of bodies) {
    const prev = globalThis.fetch;
    globalThis.fetch = async () => resp;
    try {
      const read = await readPolicy();
      assert.equal(read.ok, false, name);
      assert.equal(read.failure.kind, kind, name);
    } finally {
      globalThis.fetch = prev;
    }
  }
});

test('bundle consent version equals the server constant (bump both together)', () => {
  // LF-063: the c1.5 server bump left the reader on c1.4 → every onboarding
  // consent was "metadata unavailable" and provisioning answered 409.
  // The module became a package in the clean-code slice; read every part so a
  // future split cannot silently hide the constant from this test.
  const pkg = path.join(WEB_DIR, '..', 'src', 'policy_metadata');
  const py = fs
    .readdirSync(pkg)
    .filter((f) => f.endsWith('.py'))
    .map((f) => fs.readFileSync(path.join(pkg, f), 'utf8'))
    .join('\n');
  const server = py.match(/^CONSENT_VERSION\s*=\s*"([^"]+)"/m)?.[1];
  assert.equal(server, POLICY_DEFAULT.consent_version);
  assert.equal(isPolicyMetadata({ ...POLICY_DEFAULT }), true);
});

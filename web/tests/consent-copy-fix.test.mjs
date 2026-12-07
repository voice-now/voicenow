import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(web, 'package.json'))('typescript');
const read = (p) => fs.readFileSync(path.join(web, p), 'utf8');
function loadDictionary(locale) {
  const mod = { exports: {} };
  const js = ts.transpileModule(read(`lib/i18n/dictionaries/onboarding.${locale}.ts`), {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText;
  new Function('module', 'exports', js)(mod, mod.exports);
  return mod.exports[locale === 'en' ? 'onboardingEn' : 'onboardingId'];
}
const en = loadDictionary('en');
const id = loadDictionary('id');

test('EN consent distinguishes active-account records from stopped server copies', () => {
  const copy = en.consent.s8b;
  assert.match(copy, /tickets and call metadata.*while your account is active/i);
  assert.match(copy, /within 30 days.*verified deletion request/i);
  assert.match(copy, /service-server copies.*30 days/i);
  assert.match(copy, /snapshots 30 days from creation/i);
  assert.match(copy, /at least 37 days.*longer.*backup.*replay/i);
  assert.match(copy, /technical logs 14 days/i);
  assert.match(copy, /billing records and consent proofs.*excluded/i);
  assert.doesNotMatch(copy, /we keep your service data for 30 days/i);
});
test('ID consent carries the same retention categories and verified-request trigger', () => {
  const copy = id.consent.s8b;
  assert.match(copy, /tiket dan metadata panggilan.*selama akun Anda aktif/i);
  assert.match(copy, /paling lambat 30 hari.*permintaan penghapusan terverifikasi/i);
  assert.match(copy, /salinan di server layanan.*30 hari/i);
  assert.match(copy, /snapshot 30 hari sejak dibuat/i);
  assert.match(copy, /minimal 37 hari.*lebih lama.*cadangan.*pemutaran ulang/i);
  assert.match(copy, /log teknis 14 hari/i);
  assert.match(copy, /catatan tagihan dan bukti persetujuan.*dikecualikan/i);
  assert.doesNotMatch(copy, /data layanan Anda kami simpan 30 hari/i);
});

const source = ts.createSourceFile('step-publish.tsx', read('components/onboarding/step-publish.tsx'), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
let publish;
function visit(node) {
  if (ts.isFunctionDeclaration(node) && node.name?.text === 'handlePublish') publish = node;
  ts.forEachChild(node, visit);
}
visit(source);
assert.ok(publish);
const functionJs = ts.transpileModule(publish.getText(source), {
  compilerOptions: { target: ts.ScriptTarget.ES2020 },
}).outputText;

for (const [name, rejection] of [
  ['object 403', { code: '42501', message: 'new row violates row-level security policy', status: 403 }],
  ['Error', new Error('technical private detail')],
  ['string', 'technical private detail'],
  ['null', null],
]) {
  test(`consent rejection (${name}) shows only friendly retry, releases lock, and never publishes`, async () => {
    const state = { err: '', detail: '', failed: false, nonce: 0, submitting: false };
    const calls = { consent: 0, update: 0, publish: 0 };
    const scope = {
      submitting: false, consentReady: true, consentAck: { consent_version: 'c1.4' },
      tenant: { id: 'fixture' }, tp: en.publish, t: { onboarding: en }, locale: 'en',
      setSubmitting: (x) => { state.submitting = x; },
      setErr: (x) => { state.err = x; }, setErrDetail: (x) => { state.detail = x; },
      setConsentFailed: (x) => { state.failed = x; },
      setConsentStale: (x) => { state.stale = x; },
      ApiError: class ApiError extends Error {},
      setRecoveryNonce: (f) => { state.nonce = f(state.nonce); },
      getSupabase: () => ({
        auth: { getSession: async () => ({ data: { session: {} } }) },
        from: () => ({
          select: () => ({ eq: () => ({ single: async () => ({ data: { status: 'draft' } }) }) }),
          update: () => { calls.update++; throw new Error('must not update'); },
        }),
      }),
      recordConsent: async () => { calls.consent++; throw rejection; },
      apiFetch: async () => { calls.publish++; },
      fail: (e) => { state.err = 'mapped error'; state.detail = String(e); },
    };
    const run = new Function(...Object.keys(scope), `${functionJs}; return handlePublish;`)(...Object.values(scope));
    await run();
    assert.deepEqual(calls, { consent: 1, update: 0, publish: 0 });
    assert.equal(state.failed, true); // existing consent-error renders en.consent.saveError
    assert.equal(state.err, '');
    assert.equal(state.detail, '');
    assert.equal(state.nonce, 1);
    assert.equal(state.submitting, false);
  });
}
class FakeApiError extends Error {
  constructor(status, message, detail) { super(message); this.status = status; this.detail = detail; }
}
test('server consent_required (409) after a recorded consent: no publish success, reread + re-ack', async () => {
  const state = { err: '', failed: false, stale: false, nonce: 0, submitting: false, published: 0 };
  const chain = { eq: () => ({ single: async () => ({ data: { status: 'draft', agent_config: {} } }) }) };
  const scope = {
    submitting: false, consentReady: true, consentAck: { consent_version: 'c1.4' },
    tenant: { id: 'fixture' }, tp: en.publish, t: { onboarding: en }, locale: 'en',
    setSubmitting: (x) => { state.submitting = x; },
    setErr: (x) => { state.err = x; }, setErrDetail: () => {},
    setConsentFailed: (x) => { state.failed = x; },
    setConsentStale: (x) => { state.stale = x; },
    setRecoveryNonce: (f) => { state.nonce = f(state.nonce); },
    ApiError: FakeApiError,
    getSupabase: () => ({
      auth: { getSession: async () => ({ data: { session: {} } }) },
      from: () => ({ select: () => chain, update: () => ({ eq: async () => ({ error: null }) }) }),
    }),
    recordConsent: async () => {},
    leadIntent: () => 'trial',
    apiFetch: async () => { throw new FakeApiError(409, 'HTTP 409', '{"detail":"consent_required"}'); },
    onPublished: () => { state.published++; },
    fail: (e) => { state.err = String(e); },
  };
  const run = new Function(...Object.keys(scope), `${functionJs}; return handlePublish;`)(...Object.values(scope));
  await run();
  assert.equal(state.published, 0);
  assert.equal(state.failed, true);
  assert.equal(state.stale, true); // renders en.publish.error.consentStale
  assert.equal(state.err, '');
  assert.equal(state.nonce, 1);
  assert.equal(state.submitting, false);
  assert.match(en.publish.error.consentStale, /reread/i);
  assert.match(id.publish.error.consentStale, /baca ulang/i);
});
test('in-flight submission ignores another click before any request', async () => {
  const run = new Function('submitting', `${functionJs}; return handlePublish;`)(true);
  await run();
});

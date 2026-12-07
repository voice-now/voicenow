import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const source = ts.createSourceFile('card.tsx', fs.readFileSync(new URL('../components/onboarding/consent-card.tsx', import.meta.url), 'utf8'), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
const fn = source.statements.find(n => ts.isFunctionDeclaration(n) && n.name?.text === 'recordConsent');
const js = ts.transpileModule(fn.getText(source).replace('export ', ''), {
  compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS },
}).outputText;

function fixture({ tenant = 'a', postFailure = false } = {}) {
  const calls = [];
  const policy = { terms_version: 'v1.8', privacy_version: 'v1.6', consent_version: 'c1.6', status: 'active', effective_at: '2026-11-03T00:00:00Z' };
  const api = {
    getAuthHeader: async () => ({ Authorization: 'Bearer fixture' }),
    apiFetch: async (_, options) => {
      if (options.method === 'POST') {
        calls.push(JSON.parse(options.body));
        if (postFailure) throw new Error('store unavailable');
        return { receipt: 'receipt', activation_allowed: false };
      }
      return { tenant_id: tenant, revision: '4', version: 'notice-v1', text: 'permission' };
    },
  };
  const sb = { auth: { getSession: async () => ({ data: { session: { user: { id: 'owner' } } } }) },
    from: () => ({ insert: async () => ({ error: null }) }) };
  const run = new Function('getSupabase', 'readPolicy', 'policyFailureMessage', 'navigator', 'require',
    `${js}; return recordConsent;`)(() => sb, async () => ({ ok: true, result: { policy } }), () => 'retry',
    { userAgent: 'fixture' }, () => api);
  return { calls, run: () => run('a', true, { policy }, { text: 'permission', locale: 'en' }) };
}

test('a failed second consent write is visible to the publish flow', async () => {
  const f = fixture({ postFailure: true });
  await assert.rejects(f.run());
});
test('switching tenants during consent never writes evidence to the new tenant', async () => {
  const f = fixture({ tenant: 'b' });
  await assert.rejects(f.run());
  assert.equal(f.calls.length, 0);
});
test('explicit combined permission records once without claiming activation', async () => {
  const f = fixture();
  await f.run();
  assert.equal(f.calls.length, 1);
  assert.equal(f.calls[0].tenant_id, 'a');
  assert.equal(f.calls[0].displayed_text, 'permission');
});

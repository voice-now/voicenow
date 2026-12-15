// Regression for BUG-3: a Meta wizard 422 must render the mapped detail +
// next_step, never a truncated raw JSON envelope.
// Run: node --test web/tests/onboarding-problem.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');
const read = (rel) => readFileSync(path.join(WEB_DIR, rel), 'utf8');

class FakeApiError extends Error {
  constructor(status, message, detail = '', body) {
    super(message);
    this.status = status;
    this.detail = detail;
    this.body = body;
  }
}

function loadOnboarding(calls) {
  const source = read('lib/onboarding.ts');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  const mod = { exports: {} };
  const imports = {
    '@/lib/api': {
      ApiError: FakeApiError,
      apiFetch: async (_path, opts) => {
        calls.push(opts);
        return {};
      },
    },
  };
  new Function('module', 'exports', 'require', outputText)(mod, mod.exports, (id) => {
    if (id in imports) return imports[id];
    return {};
  });
  return mod.exports;
}

test('problemFrom maps a parsed structured body with detail and next_step', () => {
  const calls = [];
  const { problemFrom } = loadOnboarding(calls);
  const problem = problemFrom(
    new FakeApiError(
      422,
      'HTTP 422 — {"detail":"The access token was rejected by Meta.","next_step":"Generate a new System User token.","kind":"token_rejected","field":"token"}',
      '{"detail":"The access token was rejected by Meta.","next_step":"Genera',
      {
        detail: 'The access token was rejected by Meta.',
        next_step: 'Generate a new System User token.',
        kind: 'token_rejected',
        field: 'token',
      },
    ),
  );
  assert.deepEqual(problem, {
    message: 'The access token was rejected by Meta.',
    nextStep: 'Generate a new System User token.',
    kind: 'token_rejected',
    field: 'token',
  });
});

test('problemFrom parses a complete JSON detail and never exposes raw JSON', () => {
  const calls = [];
  const { problemFrom } = loadOnboarding(calls);
  const full = JSON.stringify({
    detail: 'The App secret is not valid.',
    next_step: 'Copy the 32-character secret again.',
    kind: 'invalid_secret',
  });
  const mapped = problemFrom(new FakeApiError(422, `HTTP 422 — ${full}`, full));
  assert.equal(mapped.message, 'The App secret is not valid.');
  assert.equal(mapped.nextStep, 'Copy the 32-character secret again.');

  const truncated = problemFrom(new FakeApiError(422, 'HTTP 422 — {"detail":"cut', '{"detail":"cut'));
  assert.doesNotMatch(truncated.message, /[{}]|"detail"/);
  assert.equal(truncated.message, 'The request could not be completed.');
});

test('structured onboarding calls request the full error body', async () => {
  const calls = [];
  const onboarding = loadOnboarding(calls);
  await onboarding.saveSecrets({ app_id: '1', app_secret: 's', token: 't' });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].fullErrorBody, true);
  assert.equal(calls[0].method, 'POST');
});

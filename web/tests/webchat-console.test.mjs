// Regression for BUG-2 resend UX after a slow-model handoff.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');
const source = readFileSync(path.join(WEB_DIR, 'lib/webchat-console.ts'), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});
const mod = { exports: {} };
new Function('module', 'exports', 'require', outputText)(mod, mod.exports, () => ({}));
const { webchatSendFeedback } = mod.exports;

test('a retryable timeout explicitly names Return to AI', () => {
  const result = webchatSendFeedback({ ai_replied: false, handoff: true, retryable: true }, 'human');
  assert.equal(result.keepDraft, true);
  assert.match(result.notice, /Return to AI/);
  assert.match(result.notice, /did not answer in time/);
});

test('a resend into human mode explains why there is no AI reply', () => {
  const result = webchatSendFeedback({ ai_replied: false, handoff: false }, 'human');
  assert.equal(result.keepDraft, true);
  assert.match(result.notice, /human mode/);
  assert.match(result.notice, /Return to AI/);
});

test('a normal AI answer clears the notice and draft', () => {
  assert.deepEqual(webchatSendFeedback({ ai_replied: true, handoff: false }, 'ai'), {
    keepDraft: false,
    notice: '',
  });
});

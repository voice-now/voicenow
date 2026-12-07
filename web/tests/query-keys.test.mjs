import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

// LF-066: invalidateQueries({queryKey: qk.x()}) must prefix-match parameterized queries.
const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(web, 'package.json'))('typescript');
const src = fs.readFileSync(path.join(web, 'lib/queries.ts'), 'utf8');
const start = src.indexOf('export const qk = {');
const end = src.indexOf('};', start) + 2;
const js = ts.transpileModule(src.slice(start, end).replace('export const', 'const') + '\nmodule.exports = qk;', {
  compilerOptions: { module: ts.ModuleKind.CommonJS },
}).outputText;
const mod = { exports: {} };
new Function('module', 'exports', js)(mod, mod.exports);
const qk = mod.exports;

// TanStack Query v5 partialMatchKey semantics
function partialMatchKey(a, b) {
  if (a === b) return true;
  if (typeof a !== typeof b) return false;
  if (a && b && typeof a === 'object' && typeof b === 'object') return Object.keys(b).every((k) => partialMatchKey(a[k], b[k]));
  return false;
}

for (const [name, arg] of [['calls', { limit: '10', offset: '0' }], ['tickets', { status: 'open' }],
  ['reservations', { nama: 'x' }], ['analytics', '30d'], ['adminDemoSessions', { page: '1' }]]) {
  test(`qk.${name}() invalidates qk.${name}(params)`, () => {
    assert.equal(partialMatchKey(qk[name](arg), qk[name]()), true);
  });
}

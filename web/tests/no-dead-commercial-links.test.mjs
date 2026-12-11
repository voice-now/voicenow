// Run: node --test web/tests/no-dead-commercial-links.test.mjs
//
// The app is app-only: there are no marketing, pricing, compare, or billing
// routes. This guard keeps the dashboard from regrowing links to those dead
// routes, or the "Pro and Business plans" copy that used to wrap them.
//
// It scans the runtime source only (app/, components/, hooks/, lib/ except
// lib/i18n, whose English dictionary is cleaned by a separate change). Tests
// and node_modules are out of scope so this file's own patterns cannot match.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

const ROOTS = ['app', 'components', 'hooks', 'lib'];
const SKIP_DIRS = new Set(['node_modules', '.next', 'i18n']);
const SOURCE_EXT = /\.(?:[cm]?[jt]sx?)$/;

// Any route literal that points at a page this repo does not serve.
const DEAD_ROUTE = /['"`]\/(?:billing|pricing|compare)\b/;
// The old external WhatsApp guide, folded into the in-app /setup route.
const DEAD_GUIDE = /\/guide\/menghubungkan/;
// Paid-plan copy: "Pro and Business plans" / "Pro dan Bisnis" / "Pro/Business".
const PAID_PLAN_COPY =
  /\bpro\s*(?:and|or|dan|\/)\s*(?:business|bisnis)\b|\b(?:business|bisnis)\s*(?:and|or|dan)\s*pro\b/i;

function walk(dir, out) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (SKIP_DIRS.has(entry.name)) continue;
      walk(path.join(dir, entry.name), out);
    } else if (SOURCE_EXT.test(entry.name)) {
      out.push(path.join(dir, entry.name));
    }
  }
  return out;
}

function violations() {
  const files = ROOTS.flatMap((root) => {
    const dir = path.join(web, root);
    return fs.existsSync(dir) ? walk(dir, []) : [];
  });
  const found = [];
  const checks = [
    ['dead route', DEAD_ROUTE],
    ['dead WhatsApp guide', DEAD_GUIDE],
    ['paid-plan copy', PAID_PLAN_COPY],
  ];
  for (const file of files) {
    const lines = fs.readFileSync(file, 'utf8').split('\n');
    lines.forEach((line, index) => {
      for (const [kind, pattern] of checks) {
        if (pattern.test(line)) {
          found.push(`${path.relative(web, file)}:${index + 1} [${kind}] ${line.trim()}`);
        }
      }
    });
  }
  return found;
}

test('dashboard source has no dead commercial links or paid-plan copy', () => {
  const found = violations();
  assert.deepEqual(found, [], `dead commercial references:\n${found.join('\n')}`);
});

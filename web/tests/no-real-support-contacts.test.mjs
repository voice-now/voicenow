// Run: node --test web/tests/no-real-support-contacts.test.mjs
//
// The self-hosted product must not ship the maintainer's real support
// channels. A fresh install belongs to whoever runs it, so a hard-coded phone
// number or support mailbox is both a commercial leftover and someone's
// personal data. Help surfaces point at the project docs instead.
//
// Scope: runtime source under app/, components/, hooks/, lib/ (including
// lib/i18n) plus public/. Tests, node_modules and build output are excluded so
// this file's own patterns cannot match.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

const ROOTS = ['app', 'components', 'hooks', 'lib', 'public'];
const SKIP_DIRS = new Set(['node_modules', '.next', 'tests']);
const SOURCE_EXT = /\.(?:[cm]?[jt]sx?|md|html|json)$/;

// A WhatsApp deep link that carries a real number, any mailto: to a support or
// privacy mailbox, and the Vietnamese/Indonesian mobile spelling the old copy used.
// Obvious placeholders used in form hints and previews are fine; a real
// subscriber number is not.
const PLACEHOLDER = /(?:\+?62|0)8(?:12)?[\s-]?0{3,}[\s-]?0{2,}\d?|08123456789/;

const PATTERNS = [
  { name: 'wa.me deep link with a number', re: /wa\.me\/(?:\+?62|6\d{8,})/ },
  { name: 'mailto: support/privacy mailbox', re: /mailto:[a-z0-9._%+-]*(?:support|privacy)@/i },
  { name: 'hard-coded Indonesian mobile number', re: /(?:\+62[\s-]?8|08)\d{2}[\s-]?\d{3,4}[\s-]?\d{3,4}/ },
];

function walk(dir, out = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (SKIP_DIRS.has(entry.name)) continue;
      walk(path.join(dir, entry.name), out);
      continue;
    }
    if (SOURCE_EXT.test(entry.name)) out.push(path.join(dir, entry.name));
  }
  return out;
}

test('no real support contact ships in the app source', () => {
  const files = ROOTS.flatMap((root) => {
    const absolute = path.join(web, root);
    return fs.existsSync(absolute) ? walk(absolute) : [];
  });
  assert.ok(files.length > 20, `expected to scan source files, scanned ${files.length}`);

  const hits = [];
  for (const file of files) {
    const text = fs.readFileSync(file, 'utf8');
    const lines = text.split('\n');
    for (const { name, re } of PATTERNS) {
      lines.forEach((line, index) => {
        if (PLACEHOLDER.test(line)) return;
        if (re.test(line)) hits.push(`${path.relative(web, file)}:${index + 1} — ${name}`);
      });
    }
  }
  assert.deepEqual(hits, [], `real support contacts must not ship:\n${hits.join('\n')}`);
});

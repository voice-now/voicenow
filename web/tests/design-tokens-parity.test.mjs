// Token parity: `globals.css` adalah sumber nilai warna; `lib/design/tokens.ts`
// menyalinnya ke hex untuk kanvas/SVG. Salinan itu harus setia.
// Run: node --test web/tests/design-tokens-parity.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');

function loadTokens() {
  const src = fs.readFileSync(path.join(WEB_DIR, 'lib', 'design', 'tokens.ts'), 'utf8');
  const js = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const mod = { exports: {} };
  new Function('module', 'exports', 'require', js)(mod, mod.exports, () => ({}));
  return mod.exports;
}

/** Blok `.vn-console` yang mendeklarasikan `--background` (ada blok kedua tanpa itu). */
function consoleBlock(css) {
  const blocks = [...css.matchAll(/\.vn-console\s*\{([\s\S]*?)\}/g)].map((m) => m[1]);
  const found = blocks.find((b) => /--background\s*:/.test(b));
  assert.ok(found, 'blok .vn-console dengan --background tidak ditemukan di globals.css');
  return found;
}

function declare(css, name) {
  const m = css.match(new RegExp(`--${name}\\s*:\\s*([^;]+);`));
  assert.ok(m, `token --${name} tidak dideklarasikan di .vn-console`);
  return m[1].replace(/\s+/g, ' ').trim();
}

/** 'H S% L%' → '#rrggbb' */
function hslToHex(triplet) {
  const m = triplet.match(/^([\d.]+)\s+([\d.]+)%\s+([\d.]+)%$/);
  assert.ok(m, `triplet HSL tidak valid: ${triplet}`);
  const [h, s, l] = [Number(m[1]), Number(m[2]) / 100, Number(m[3]) / 100];
  const k = (n) => (n + h / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n) => l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  const to = (x) => Math.round(255 * x).toString(16).padStart(2, '0');
  return `#${to(f(0))}${to(f(8))}${to(f(4))}`;
}

const { CONSOLE_PALETTE, CONSOLE_TRIPLETS } = loadTokens();
const css = fs.readFileSync(path.join(WEB_DIR, 'app', 'globals.css'), 'utf8');
const block = consoleBlock(css);

test('globals.css cocok dengan triplet yang dicatat tokens.ts', () => {
  for (const [key, expected] of Object.entries(CONSOLE_TRIPLETS)) {
    const cssName = key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);
    assert.equal(declare(block, cssName), expected, `triplet --${cssName} menyimpang`);
  }
});

test('hex antd adalah konversi setia dari triplet CSS', () => {
  for (const [key, hex] of Object.entries(CONSOLE_PALETTE)) {
    const cssName = key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);
    assert.equal(hslToHex(declare(block, cssName)), hex, `hex ${key} tidak cocok dengan --${cssName}`);
  }
});

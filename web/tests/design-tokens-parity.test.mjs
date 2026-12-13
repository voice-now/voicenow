// Token parity: `globals.css` adalah sumber nilai warna; `lib/design/tokens.ts`
// menyalinnya ke hex untuk kanvas/SVG. Salinan itu harus setia.
// Palet acuan: DESIGN.md §2 (Crisp Light Zinc + VoiceNow Teal).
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

/** Isi deklarasi untuk satu selector (harus persis, bukan prefix). */
function rule(css, selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = css.match(new RegExp(`${escaped}\\s*\\{([\\s\\S]*?)\\}`));
  assert.ok(m, `aturan ${selector} tidak ditemukan di globals.css`);
  return m[1].replace(/\s+/g, ' ');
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

const { CONSOLE_PALETTE, CONSOLE_TRIPLETS, SCALE } = loadTokens();
const css = fs.readFileSync(path.join(WEB_DIR, 'app', 'globals.css'), 'utf8');
const block = consoleBlock(css);

/** Nilai yang dikunci DESIGN.md §2. Tes ini menjaga migrasi Light Zinc agar
 *  tidak diam-diam kembali ke mist slate-teal / sidebar gelap. */
const DESIGN_LIGHT_ZINC = {
  background: '#f4f4f5',
  surface: '#fafafa',
  card: '#ffffff',
  foreground: '#09090b',
  mutedForeground: '#52525b',
  border: '#e4e4e7',
  input: '#d4d4d8',
  primary: '#0f766e',
  accent: '#ecfdf9',
  accentBorder: '#99f6e4',
  accentForeground: '#0f766e',
  warning: '#b45309',
  warningSoft: '#fef3c7',
  destructive: '#be123c',
  destructiveSoft: '#ffe4e6',
  sidebar: '#fafafa',
  sidebarForeground: '#09090b',
  sidebarBorder: '#e4e4e7',
  sidebarAccent: '#ecfdf9',
  sidebarAccentForeground: '#0f766e',
  sidebarMuted: '#52525b',
};

test('globals.css cocok dengan triplet yang dicatat tokens.ts', () => {
  for (const [key, expected] of Object.entries(CONSOLE_TRIPLETS)) {
    const cssName = key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);
    assert.equal(declare(block, cssName), expected, `triplet --${cssName} menyimpang`);
  }
});

test('hex di tokens.ts adalah konversi setia dari triplet CSS', () => {
  for (const [key, hex] of Object.entries(CONSOLE_PALETTE)) {
    const cssName = key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);
    assert.equal(hslToHex(declare(block, cssName)), hex, `hex ${key} tidak cocok dengan --${cssName}`);
  }
});

test('.vn-console memakai palet Light Zinc + VoiceNow Teal dari DESIGN.md', () => {
  for (const [key, expected] of Object.entries(DESIGN_LIGHT_ZINC)) {
    const cssName = key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);
    assert.equal(
      hslToHex(declare(block, cssName)),
      expected,
      `--${cssName} harus ${expected} menurut DESIGN.md §2`,
    );
  }
});

test('sidebar console terang (#FAFAFA) sesuai DESIGN.md §4', () => {
  assert.equal(hslToHex(declare(block, 'sidebar')), '#fafafa', 'rail harus Zinc 50 terang');
  assert.equal(hslToHex(declare(block, 'sidebar-foreground')), '#09090b');
  assert.equal(hslToHex(declare(block, 'sidebar-border')), '#e4e4e7');
  assert.equal(hslToHex(declare(block, 'sidebar-accent')), '#ecfdf9');
  assert.equal(CONSOLE_PALETTE.sidebar, '#fafafa');
});

test('geometri shell 58px rail / 48px topbar / 48px pane mengikuti SCALE', () => {
  assert.equal(SCALE.sidebarWidth, 58);
  assert.equal(SCALE.sidebarCollapsedWidth, 58);
  assert.equal(SCALE.topbarHeight, 48);
  assert.equal(SCALE.paneHeaderHeight, 48);
  assert.equal(SCALE.controlHeight, 38);
  assert.equal(SCALE.controlHeightLg, 40);
  assert.equal(SCALE.radiusCard, 12);
  assert.equal(SCALE.radiusControl, 8);
  assert.equal(declare(block, 'vn-rail-w'), '58px');
  assert.equal(declare(block, 'vn-side-w'), '58px');
  assert.equal(declare(block, 'vn-top-h'), '48px');
  assert.equal(declare(block, 'vn-pane-head'), '48px');
  assert.equal(declare(block, 'vn-control-h'), '38px');
});

test('tabs memakai Clean Underline Tabs, bukan track pil abu-abu', () => {
  const tabs = rule(css, '.vn-console .tabs');
  assert.match(tabs, /border-bottom: 1px solid hsl\(var\(--border\)\)/);
  assert.match(tabs, /background: transparent/);
  const tab = rule(css, '.vn-console .tab');
  assert.match(tab, /background: transparent/);
  assert.match(tab, /border-bottom: 2px solid transparent/);
  const active = rule(css, ".vn-console .tab[aria-selected='true']");
  assert.match(active, /border-bottom-color: hsl\(var\(--primary\)\)/);
});

test('tidak ada transition: all / 100vw / overflow-x: hidden di CSS konsol', () => {
  const stripped = css.replace(/\/\*[\s\S]*?\*\//g, '');
  assert.doesNotMatch(stripped, /transition:\s*all\b/i);
  assert.doesNotMatch(stripped, /\b100vw\b/i);
  assert.doesNotMatch(stripped, /overflow-x:\s*hidden/i);
  assert.match(rule(css, '.vn-console .vn-main'), /overflow-x: clip/);
});

test('motion console berhenti di prefers-reduced-motion', () => {
  assert.match(css, /@media \(prefers-reduced-motion: reduce\)\s*\{[\s\S]*?\.vn-console[\s\S]*?transition: none;/);
});

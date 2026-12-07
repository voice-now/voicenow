// parse/format jam operasional (web/lib/business-hours.ts).
// Run: node --test web/tests/business-hours.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');
const src = fs.readFileSync(path.join(WEB_DIR, 'lib', 'business-hours.ts'), 'utf8');
const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const mod = { exports: {} };
new Function('module', 'exports', js)(mod, mod.exports);
const { parseHours, formatHours } = mod.exports;
const ALL = [0, 1, 2, 3, 4, 5, 6];
// Canonical contract (UI-P04, web/lib/business-hours.ts): parseHours always
// returns mode 'schedule' unless the text contains "24 jam"; formatHours for
// 'always' renders "24 jam, <zone>, <days>". H() builds schedule-mode fixtures.
const H = (days, open = '10:00', close = '22:00', zone = 'WITA', mode = 'schedule') => ({ open, close, zone, days, mode });

test('round-trip format kanonik', () => {
  for (const s of [
    '10.00 – 22.00 WITA, setiap hari',
    '09.00 – 18.00 WIB, Senin–Jumat',
    '08.00 – 16.00 WIT, Senin, Rabu, Jumat',
    '10.00 – 22.00 WITA, Sabtu, Minggu',
  ]) assert.equal(formatHours(parseHours(s)), s);
  assert.deepEqual(parseHours('10.00 – 22.00 WITA, setiap hari'), H(ALL));
});

test('pilihan hari → teks', () => {
  assert.equal(formatHours(H([0, 1, 2, 3, 4, 5])), '10.00 – 22.00 WITA, Senin–Sabtu');
  assert.equal(formatHours(H([1, 3])), '10.00 – 22.00 WITA, Selasa, Kamis');
  assert.equal(formatHours(H([4, 5, 6])), '10.00 – 22.00 WITA, Jumat–Minggu');
  assert.equal(formatHours(H(ALL, '', '', 'WITA', 'always')), '24 jam, WITA, setiap hari');
});

test('teks lama bebas → prefill wajar', () => {
  assert.deepEqual(parseHours('Senin-Jumat 9:00-18:00'), H([0, 1, 2, 3, 4], '09:00', '18:00'));
  assert.equal(parseHours('08.30 – 17.00 WIB').zone, 'WIB');
  assert.deepEqual(parseHours('Senin–Minggu 10.00–22.00').days, ALL);
  assert.deepEqual(parseHours('Jumat–Senin 10.00–22.00').days, [0, 4, 5, 6]);
  assert.deepEqual(parseHours(''), H(ALL, '', ''));
});

test('belum lengkap → string kosong (tidak mengarang jam)', () => {
  assert.equal(formatHours(H(ALL, '10:00', '')), '');
  assert.equal(formatHours(H([], '10:00', '22:00')), '');
  assert.equal(formatHours(H([0, 1, 2, 3, 4, 5], '18:00', '02:00', 'WIB')), '18.00 – 02.00 WIB, Senin–Sabtu');
});

test('preview and validation follow UI language without changing stored hours', () => {
  const { hoursAnswer, validateTimeSegments } = mod.exports;
  assert.match(hoursAnswer(H(ALL, '', ''), 'en'), /opening and closing/i);
  assert.match(hoursAnswer(H(ALL, '', '', 'WITA', 'always'), 'en'), /24 hours.*every day/i);
  assert.match(hoursAnswer(H([0, 1, 2, 3, 4]), 'en'), /Monday–Friday/);
  assert.equal(validateTimeSegments('', '', '', '').code, 'incomplete');
  assert.equal(validateTimeSegments('25', '00', '20', '00').code, 'range');
  assert.equal(formatHours(H(ALL, '', '', 'WITA', 'always')), '24 jam, WITA, setiap hari');
});

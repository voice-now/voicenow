// CSV export helpers (web/lib/csv.ts). Run: node --test web/tests/csv.test.mjs
import { test, mock } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');
const src = fs.readFileSync(path.join(WEB_DIR, 'lib', 'csv.ts'), 'utf8');
const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const mod = { exports: {} };
// React/sonner/api imports are only used inside the hook, which these tests don't call.
new Function('module', 'exports', 'require', js)(mod, mod.exports, () => ({}));
const { csvCell, toCsv, csvFilename, csvDateTime, zonedHeader, downloadCsv, collectPages, EXPORT_ROW_CAP } = mod.exports;

test('RFC 4180 quoting: comma, quote and line breaks are quoted; quotes doubled', () => {
  assert.equal(csvCell('Budi'), 'Budi');
  assert.equal(csvCell('Jl. Sunset, Bali'), '"Jl. Sunset, Bali"');
  assert.equal(csvCell('dia bilang "besok"'), '"dia bilang ""besok"""');
  assert.equal(csvCell('baris 1\nbaris 2'), '"baris 1\nbaris 2"');
  assert.equal(csvCell('a\r\nb'), '"a\r\nb"');
  assert.equal(csvCell('a;=1+1'), '"a;=1+1"'); // ';'-separator locales keep it one text cell
  assert.equal(csvCell(null), '');
  assert.equal(csvCell(undefined), '');
  assert.equal(csvCell(''), '');
});

test('formula-injection guard: = + - @ tab CR at the start get an apostrophe', () => {
  assert.equal(csvCell('=HYPERLINK("http://x")'), `"'=HYPERLINK(""http://x"")"`);
  assert.equal(csvCell('+62 812-3456-7890'), "'+62 812-3456-7890");
  assert.equal(csvCell('-1+1'), "'-1+1");
  assert.equal(csvCell('@SUM(A1)'), "'@SUM(A1)");
  assert.equal(csvCell('\tcmd'), "'\tcmd");
  assert.equal(csvCell('\rcmd'), `"'\rcmd"`);
  assert.equal(csvCell('=1,2'), `"'=1,2"`);
  // Only the first character counts; a formula sign later on is plain text.
  assert.equal(csvCell('a=b'), 'a=b');
  // Real numbers are written as numbers (a negative amount stays numeric).
  assert.equal(csvCell(-5), '-5');
  assert.equal(csvCell(81), '81');
  assert.equal(csvCell(Number.NaN), '');
});

test('file: UTF-8 BOM, header first, CRLF between and after records', () => {
  const out = toCsv(['ID', 'Nama'], [['c1', 'Ayu'], ['c2', 'Budi, S.E.']]);
  assert.equal(out, '﻿ID,Nama\r\nc1,Ayu\r\nc2,"Budi, S.E."\r\n');
  // No bare LF outside quoted fields.
  const unquoted = out.replace(/"(?:[^"]|"")*"/g, '');
  assert.equal(/(^|[^\r])\n/.test(unquoted), false);
  assert.equal(toCsv(['ID'], []), '﻿ID\r\n');
});

test('filename: voice-now-<dataset>-<YYYYMMDD>.csv on the local day', () => {
  assert.equal(csvFilename('calls', new Date(2026, 10, 4, 23, 59)), 'voice-now-calls-20261104.csv');
  assert.equal(csvFilename('reservations', new Date(2026, 0, 5, 0, 0)), 'voice-now-reservations-20260105.csv');
});

test('timestamps: local "YYYY-MM-DD HH:mm", empty when missing or invalid', () => {
  assert.equal(csvDateTime(new Date(2026, 10, 4, 9, 5, 59).toISOString()), '2026-11-04 09:05');
  assert.equal(csvDateTime(null), '');
  assert.equal(csvDateTime(''), '');
  assert.equal(csvDateTime('besok'), '');
});

test('zone header names the viewer clock (WITA for Asia/Makassar)', () => {
  const before = process.env.TZ;
  process.env.TZ = 'Asia/Makassar';
  try {
    assert.equal(zonedHeader('Waktu mulai'), 'Waktu mulai (WITA)');
    process.env.TZ = 'Asia/Jakarta';
    assert.equal(zonedHeader('Waktu mulai'), 'Waktu mulai (WIB)');
  } finally {
    if (before === undefined) delete process.env.TZ;
    else process.env.TZ = before;
  }
});

test('download: Blob with BOM bytes, named anchor clicked, object URL revoked afterwards', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const created = [];
  const revoked = [];
  const clicks = [];
  const origCreate = URL.createObjectURL;
  const origRevoke = URL.revokeObjectURL;
  URL.createObjectURL = (blob) => { created.push(blob); return 'blob:test/1'; };
  URL.revokeObjectURL = (url) => { revoked.push(url); };
  const anchor = { click() { clicks.push({ href: this.href, download: this.download }); }, remove() { this.removed = true; } };
  globalThis.document = { createElement: () => anchor, body: { appendChild: (el) => { el.attached = true; } } };
  try {
    downloadCsv('voice-now-calls-20261104.csv', toCsv(['ID'], [['c1']]));
    assert.deepEqual(clicks, [{ href: 'blob:test/1', download: 'voice-now-calls-20261104.csv' }]);
    assert.equal(anchor.attached && anchor.removed, true);
    assert.equal(created[0].type, 'text/csv;charset=utf-8');
    const bytes = new Uint8Array(await created[0].arrayBuffer());
    assert.deepEqual([...bytes.slice(0, 3)], [0xef, 0xbb, 0xbf]);
    assert.deepEqual(revoked, [], 'not revoked in the same tick as the click');
    mock.timers.runAll();
    assert.deepEqual(revoked, ['blob:test/1']);
  } finally {
    URL.createObjectURL = origCreate;
    URL.revokeObjectURL = origRevoke;
    delete globalThis.document;
    mock.timers.reset();
  }
});

// Fake offset API over ids n..1 (newest first), page size 3.
const fakeApi = (n, calls = []) => async (offset) => {
  calls.push(offset);
  return Array.from({ length: n }, (_, i) => ({ id: `c${n - i}` })).slice(offset, offset + 3);
};
const all = () => true;
const idOf = (x) => x.id;

test('paging: walks every page and stops on a short page', async () => {
  const calls = [];
  const { items, capped } = await collectPages(fakeApi(7, calls), 3, all, idOf, 100);
  assert.equal(items.length, 7);
  assert.equal(capped, false);
  assert.deepEqual(calls, [0, 3, 6]);
});

test('paging cap: capped only when one more matching row exists', async () => {
  let r = await collectPages(fakeApi(6), 3, all, idOf, 6);
  assert.deepEqual([r.items.length, r.capped], [6, false]);
  r = await collectPages(fakeApi(7), 3, all, idOf, 6);
  assert.deepEqual([r.items.length, r.capped], [6, true]);
  assert.deepEqual(r.items.map(idOf), ['c7', 'c6', 'c5', 'c4', 'c3', 'c2'], 'newest rows are the ones kept');
  // The cap counts matching rows, not scanned rows.
  r = await collectPages(fakeApi(9), 3, (x) => Number(x.id.slice(1)) % 2 === 1, idOf, 3);
  assert.deepEqual([r.items.map(idOf), r.capped], [['c9', 'c7', 'c5'], true]);
  assert.equal(EXPORT_ROW_CAP, 5000);
});

test('paging: a row shifted onto the next page by a new call is kept once', async () => {
  const pages = [[{ id: 'c5' }, { id: 'c4' }, { id: 'c3' }], [{ id: 'c3' }, { id: 'c2' }, { id: 'c1' }], []];
  const { items } = await collectPages(async (offset) => pages[offset / 3], 3, all, idOf, 100);
  assert.deepEqual(items.map(idOf), ['c5', 'c4', 'c3', 'c2', 'c1']);
});

test('paging: a failed page rejects instead of returning a partial export', async () => {
  const failing = async (offset) => { if (offset > 0) throw new Error('HTTP 503'); return [{ id: 'a' }, { id: 'b' }, { id: 'c' }]; };
  await assert.rejects(collectPages(failing, 3, all, idOf, 100), /503/);
});

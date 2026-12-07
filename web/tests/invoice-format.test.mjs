// Nomor invoice/kwitansi + identitas penjual (web/lib/legal-entity.ts).
// Run: node --test web/tests/invoice-format.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');
const src = fs.readFileSync(path.join(WEB_DIR, 'lib', 'legal-entity.ts'), 'utf8');
const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const mod = { exports: {} };
new Function('module', 'exports', js)(mod, mod.exports);
const { invoiceNumber, LEGAL_ENTITY, DOCUMENT_TIME_ZONE } = mod.exports;
const ID = '1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d';

test('format VN-YYYYMMDD-<8 hex pertama id>, huruf besar', () => {
  assert.equal(invoiceNumber(ID, '2026-11-04T06:05:00+00:00'), 'VN-20261104-1A2B3C4D');
});

test('tanggal = hari terbit di WITA (UTC+8)', () => {
  assert.equal(invoiceNumber(ID, '2026-11-04T15:59:59.999Z'), 'VN-20261104-1A2B3C4D'); // 23:59:59 WITA
  assert.equal(invoiceNumber(ID, '2026-11-04T16:00:00Z'), 'VN-20261105-1A2B3C4D'); // 00:00 WITA
  assert.equal(invoiceNumber(ID, '2026-11-05T00:30:00+08:00'), 'VN-20261105-1A2B3C4D');
  assert.equal(invoiceNumber(ID, '2026-12-31T16:00:00Z'), 'VN-20270101-1A2B3C4D');
});

test('timestamptz PostgREST bermikrodetik terbaca', () => {
  assert.equal(invoiceNumber(ID, '2026-11-04T06:05:00.123456+00:00'), 'VN-20261104-1A2B3C4D');
});

test('deterministik: tidak bergantung zona waktu mesin pembaca', () => {
  const before = process.env.TZ;
  try {
    for (const tz of ['UTC', 'Asia/Jakarta', 'Asia/Jayapura', 'America/Los_Angeles']) {
      process.env.TZ = tz;
      assert.equal(invoiceNumber(ID, '2026-11-04T16:30:00Z'), 'VN-20261105-1A2B3C4D', tz);
    }
  } finally {
    if (before === undefined) delete process.env.TZ; else process.env.TZ = before;
  }
});

test('tanggal rusak tidak melempar', () => {
  assert.equal(invoiceNumber(ID, 'bukan-tanggal'), 'VN-1A2B3C4D');
});

test('identitas penjual sama dengan identitas legal Voice Now', () => {
  assert.equal(LEGAL_ENTITY.name, 'PT Contoh Teknologi Digital');
  assert.equal(LEGAL_ENTITY.address, 'Jl. Tunjung Tutur III Gg. Mawar No. 2, Peguyangan Kaja, Kec. Denpasar Utara, Kota Denpasar, Bali 80115');
  assert.equal(LEGAL_ENTITY.phone, '+62 896-7694-9700');
  assert.equal(LEGAL_ENTITY.email, 'support@voicenow.id');
  assert.equal(LEGAL_ENTITY.privacyEmail, 'privacy@voicenow.id');
  assert.equal(LEGAL_ENTITY.website, 'https://voicenow.id');
  assert.doesNotMatch(JSON.stringify(LEGAL_ENTITY), /NIB|NPWP/i);
  assert.equal(DOCUMENT_TIME_ZONE, 'Asia/Makassar');
});

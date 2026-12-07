// CS-1/CS-3 regression (review independen opencode-wave-20261028):
// /security harus menampilkan halaman penuh di semua kondisi gate (pola /support),
// metadata root statis (D-16) dengan gate tetap di body, dan dead code PrelaunchGate dihapus.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (p) => fs.readFileSync(path.join(web, p), 'utf8');

test('/security renders full content with the client gate notice, never a ComingSoon replacement', () => {
  const security = read('app/(marketing)/security/page.tsx');
  assert.ok(!security.includes("from '@/lib/prelaunch'"), 'const build-time tidak boleh mengganti konten halaman');
  assert.ok(!security.includes('ComingSoon'), '/security tidak boleh diganti penuh ComingSoon');
  assert.ok(security.includes('<PrelaunchLegalNotice />'), 'harus memakai pola /support: konten penuh + notice klien');
  // SEO-EN-20261118: judul berbahasa Inggris, tetap literal statis (bukan ternary pada konstanta).
  assert.ok(security.includes("title: 'Security · Voice Now'"), 'metadata /security tidak boleh ternary pada konstanta');
});

// CS-1 digantikan D-16 (12 Nov 2026, docs/01): metadata publik TIDAK lagi mengikuti
// gate runtime. Alasannya terbukti di produksi — endpoint status mengembalikan
// {"enabled":true} (tertutup), sehingga SELURUH situs yang publik dan terindeks
// mendeskripsikan dirinya "sedang dalam persiapan". Gate tetap mengatur AKSI
// (CTA, /signup, API); metadata mengatur representasi publik dan tidak boleh
// menjadi turunan gate yang fail-closed.
test('root metadata is static product truth; the admission gate stays in the body', () => {
  const layout = read('app/layout.tsx');
  assert.ok(layout.includes('export const metadata: Metadata ='), 'metadata root harus statis (D-16)');
  assert.doesNotMatch(layout, /export\s+(async\s+)?function\s+generateMetadata/, 'metadata tidak boleh diturunkan dari gate runtime');
  const metaBlock = layout.slice(layout.indexOf('export const metadata'), layout.indexOf('export default async function RootLayout'));
  for (const stale of ['sedang dalam persiapan', 'Coming Soon']) {
    assert.ok(!metaBlock.includes(stale), `metadata root masih memuat frasa prelaunch: ${stale}`);
  }
  assert.ok(!/canonical/.test(metaBlock), 'canonical global di root layout akan menunjuk semua halaman ke beranda');
  assert.ok(layout.includes('await getPrelaunch()'), 'gate admission tetap dipakai di body');
  const server = read('lib/prelaunch-server.ts');
  assert.ok(server.includes('cache('), 'fetch status didedup per-request (React cache)');
  assert.ok(server.includes("cache: 'no-store'") && server.includes('return true'), 'fail-closed tidak berubah');
});

test('dead PrelaunchGate component is removed', () => {
  assert.equal(fs.existsSync(path.join(web, 'components/marketing/prelaunch-gate.tsx')), false);
  for (const dir of ['app', 'components', 'lib', 'hooks']) {
    walk(path.join(web, dir));
  }
  function walk(dir) {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const p = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(p);
      else if (/\.(tsx?|mjs)$/.test(entry.name)) {
        assert.ok(!read(path.relative(web, p)).includes('PrelaunchGate'), `referensi sisa di ${p}`);
      }
    }
  }
});

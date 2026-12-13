// Clean Underline Tabs & crisp settings hierarchy (DESIGN.md §5).
//
// Navigasi tidak boleh kembali ke track pil abu-abu, garis tebal 3px, bayangan
// berat, atau warna mentah. Tes ini membaca sumber komponen yang disepakati dan
// menjaga kontraknya tetap bisa diaudit tanpa browser.
//
// Jalankan: node --test web/tests/underline-tabs-design.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function read(relativePath) {
  return fs.readFileSync(path.join(WEB_DIR, relativePath), 'utf8');
}

const TABS = read(path.join('components', 'ui', 'tabs.tsx'));
const AGENTS_TABS = read(path.join('components', 'flow', 'agents-tabs.tsx'));
const STUDIO_HEADER = read(path.join('components', 'agents', 'AgentStudioHeader.tsx'));
const SETTINGS = read(path.join('app', '(app)', 'settings', 'page.tsx'));

const SOURCES = [
  ['components/ui/tabs.tsx', TABS],
  ['components/flow/agents-tabs.tsx', AGENTS_TABS],
  ['components/agents/AgentStudioHeader.tsx', STUDIO_HEADER],
  ['app/(app)/settings/page.tsx', SETTINGS],
];

/** Semua larangan DESIGN.md yang bisa diperiksa dari sumber. */
const FORBIDDEN = [
  { label: 'transition-all', pattern: /\btransition-all\b/ },
  { label: 'warna hex mentah', pattern: /#[0-9a-fA-F]{3,8}\b/ },
  { label: 'warna rgb()/rgba() mentah', pattern: /\brgba?\s*\(/ },
  { label: 'shadow-lg/shadow-xl/shadow-2xl', pattern: /\bshadow-(?:lg|xl|2xl)\b/ },
  { label: 'shadow arbitrari', pattern: /\bshadow-\[/ },
  { label: 'titik status dekoratif', pattern: /●/ },
];

test('tabs.tsx memakai Clean Underline Tabs, bukan track pil abu-abu', () => {
  // Track: transparan, satu garis rambut di bawah, tanpa padding track.
  assert.match(
    TABS,
    /border-b border-border bg-transparent p-0/,
    'TabsList harus berupa strip transparan bergaris rambut bawah',
  );
  assert.doesNotMatch(TABS, /bg-muted p-1/, 'TabsList tidak boleh memakai track pil bg-muted p-1');
  assert.doesNotMatch(TABS, /rounded-lg bg-muted/, 'TabsList tidak boleh memakai track pil rounded-lg bg-muted');

  // Trigger: garis teal 2px untuk state aktif, tanpa isian atau bayangan.
  assert.match(TABS, /border-b-2 border-transparent/, 'TabsTrigger butuh garis bawah 2px transparan');
  assert.match(TABS, /data-\[state=active\]:border-primary/, 'State aktif butuh garis bawah border-primary');
  assert.match(TABS, /transition-colors/, 'Transisi trigger harus transition-colors');
  assert.doesNotMatch(TABS, /data-\[state=active\]:bg-background/, 'State aktif tidak boleh berupa isian latar');
  assert.doesNotMatch(TABS, /data-\[state=active\]:shadow/, 'State aktif tidak boleh memakai bayangan');
});

test('strip tab Agent Studio menggeser mendatar tanpa pil dan tanpa titik', () => {
  assert.match(
    AGENTS_TABS,
    /border-b border-border bg-transparent/,
    'Strip tab agen butuh garis rambut bawah di atas latar transparan',
  );
  assert.match(AGENTS_TABS, /overflow-x-auto/, 'Strip tab agen harus menggeser mendatar');
  assert.match(AGENTS_TABS, /min-w-0/, 'Strip tab agen butuh min-w-0 agar halaman tidak ikut melebar');
  assert.match(AGENTS_TABS, /border-b-2 border-transparent/, 'Tab agen butuh garis bawah 2px transparan');
  assert.match(AGENTS_TABS, /aria-selected:border-primary/, 'Tab aktif agen butuh garis bawah border-primary');
  assert.doesNotMatch(AGENTS_TABS, /bg-muted/, 'Tab agen tidak boleh memakai pil bg-muted');
  assert.doesNotMatch(AGENTS_TABS, /rounded-(?:md|lg|full)/, 'Tab agen tidak boleh memakai bentuk pil');
});

test('kepala Agent Studio: skala H1, tabular-nums, garis rambut, tanpa bayangan', () => {
  assert.match(STUDIO_HEADER, /text-2xl/, 'Nama agen harus pada skala H1 (22px-26px)');
  assert.match(STUDIO_HEADER, /tracking-\[-0\.02em\]/, 'H1 memakai letter-spacing -0.02em');
  assert.match(STUDIO_HEADER, /tabular-nums/, 'Waktu/kounter memakai tabular-nums');
  assert.match(STUDIO_HEADER, /border-t border-border/, 'Pemisah kaki memakai garis rambut 1px');
  assert.doesNotMatch(STUDIO_HEADER, /\bshadow-(?:sm|md|lg|xl|2xl)\b/, 'Kepala agen tidak boleh memakai bayangan');
});

test('settings: Clean Underline Tabs di atas, tanpa rail kiri lama', () => {
  assert.match(SETTINGS, /from '@\/components\/ui\/tabs'/, 'Settings harus memakai Tabs shadcn');
  assert.match(SETTINGS, /<TabsList/, 'Settings butuh TabsList');
  assert.match(SETTINGS, /<TabsTrigger/, 'Settings butuh TabsTrigger');
  assert.doesNotMatch(SETTINGS, /settings-shell/, 'Rail kiri .settings-shell harus sudah diganti');
  assert.doesNotMatch(SETTINGS, /settings-nav/, 'Rail kiri .settings-nav harus sudah diganti');
  assert.doesNotMatch(SETTINGS, /settings-nav__link/, 'Tautan rail kiri harus sudah diganti');
});

test('settings mempertahankan seluruh bagian dan tautan hash-nya', () => {
  // Enam bagian lama tidak boleh hilang saat navigasi diganti; `model` adalah
  // bagian ketujuh yang hanya tampil untuk pemilik.
  for (const key of ['business', 'channels', 'agents', 'model', 'team', 'privacy', 'help']) {
    assert.match(SETTINGS, new RegExp(`id="set-${key}"`), `Bagian #set-${key} hilang`);
    assert.match(SETTINGS, new RegExp(`data-section="${key}"`), `Section key "${key}" hilang`);
  }
  // Tab Model AI tetap dijaga peran pemilik, bukan dipaksakan ke staf.
  assert.match(SETTINGS, /actor\?\.role === 'owner'/, 'Tab model harus memeriksa peran pemilik');
  assert.match(SETTINGS, /<TabsContent value="model"/, 'Tab model harus memakai TabsContent shadcn');
  // Tautan langsung lama tetap memilih bagian yang benar.
  assert.match(SETTINGS, /#set-\$\{next\}/, 'Tab harus menulis hash #set-<bagian>');
  assert.match(SETTINGS, /integrations: 'channels'/, '#set-integrations harus tetap memilih bagian channels');
  assert.match(SETTINGS, /hashchange/, 'Perubahan hash harus tetap memilih bagian');
  assert.match(SETTINGS, /replaceState/, 'Pilihan tab harus memperbarui hash tanpa menumpuk riwayat');
  // Satu tombol simpan untuk seluruh halaman.
  const saveButtons = SETTINGS.match(/data-testid="settings-save"/g) ?? [];
  assert.equal(saveButtons.length, 1, 'Harus ada tepat satu tombol simpan');
});

test('tidak ada transition-all, warna mentah, atau bayangan berat di keempat berkas', () => {
  for (const [name, source] of SOURCES) {
    for (const rule of FORBIDDEN) {
      const match = source.match(rule.pattern);
      assert.equal(
        match,
        null,
        `${name}: ${rule.label} ditemukan (${match?.[0] ?? ''})`,
      );
    }
  }
});

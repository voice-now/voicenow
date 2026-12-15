// Clean Underline Tabs primitive + universal 3-pane shell navigation contracts.
//
// Shared `ui/tabs.tsx` stays a Clean Underline Tabs primitive (no gray pill
// track), while Agent Studio and Settings use vertical Panel 2 navigation and
// never render horizontal `<AgentsTabs />` or `<TabsList>` strips. Tests read
// the agreed component sources so the contracts stay auditable without a browser.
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
const STUDIO_HEADER = read(path.join('components', 'agents', 'AgentStudioHeader.tsx'));
const AGENTS_LAYOUT = read(path.join('app', '(app)', 'agents', 'layout.tsx'));
const SETTINGS = read(path.join('app', '(app)', 'settings', 'page.tsx'));
const SETTINGS_NAV = read(path.join('components', 'app-shell', 'settings-nav-pane.tsx'));
const AGENTS_NAV = read(path.join('components', 'agents', 'agents-nav-pane.tsx'));

const SOURCES = [
  ['components/ui/tabs.tsx', TABS],
  ['components/agents/AgentStudioHeader.tsx', STUDIO_HEADER],
  ['app/(app)/agents/layout.tsx', AGENTS_LAYOUT],
  ['app/(app)/settings/page.tsx', SETTINGS],
  ['components/app-shell/settings-nav-pane.tsx', SETTINGS_NAV],
  ['components/agents/agents-nav-pane.tsx', AGENTS_NAV],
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

test('Agent Studio layout tidak merender strip tab mendatar', () => {
  assert.doesNotMatch(
    AGENTS_LAYOUT,
    /AgentsTabs|agents-tabs/,
    'Agent Studio tidak boleh merender AgentsTabs mendatar di Panel 3',
  );
  assert.doesNotMatch(
    AGENTS_LAYOUT,
    /from '@\/components\/ui\/tabs'/,
    'Agent Studio tidak boleh mengimpor Tabs untuk strip mendatar',
  );
  assert.doesNotMatch(
    AGENTS_LAYOUT,
    /<Tabs[\s>]|TabsList|TabsTrigger|TabsContent/,
    'Agent Studio tidak boleh kembali ke TabsList/TabsTrigger mendatar',
  );
  assert.match(AGENTS_LAYOUT, /min-\[901px\]:hidden/, 'pemilih bagian mobile tetap ada');
  assert.match(AGENTS_LAYOUT, /aria-label="Agent Studio section"/);
});

test('Agent Studio Panel 2 memuat navigasi vertikal semua bagian termasuk Flows & Knowledge', () => {
  assert.match(AGENTS_NAV, /export function AgentsNavPane/);
  assert.match(AGENTS_NAV, /aria-label="Agent Studio"/);
  assert.doesNotMatch(AGENTS_NAV, /AgentsTabs|agents-tabs|from '@\/components\/ui\/tabs'/);
  for (const href of ['/agents/alur', '/agents/alur/graf', '/agents/pengetahuan']) {
    assert.ok(AGENTS_NAV.includes(href), `AgentsNavPane harus memuat ${href}`);
  }
});

test('kepala Agent Studio: skala H1, tabular-nums, garis rambut, tanpa bayangan', () => {
  assert.match(STUDIO_HEADER, /text-2xl/, 'Nama agen harus pada skala H1 (22px-26px)');
  assert.match(STUDIO_HEADER, /tracking-\[-0\.02em\]/, 'H1 memakai letter-spacing -0.02em');
  assert.match(STUDIO_HEADER, /tabular-nums/, 'Waktu/kounter memakai tabular-nums');
  assert.match(STUDIO_HEADER, /border-t border-border/, 'Pemisah kaki memakai garis rambut 1px');
  assert.doesNotMatch(STUDIO_HEADER, /\bshadow-(?:sm|md|lg|xl|2xl)\b/, 'Kepala agen tidak boleh memakai bayangan');
});

test('settings: tanpa strip tab mendatar, navigasi lewat Panel 2 SettingsNavPane', () => {
  assert.doesNotMatch(SETTINGS, /from '@\/components\/ui\/tabs'/, 'Settings tidak boleh memakai Tabs shadcn');
  assert.doesNotMatch(
    SETTINGS,
    /<Tabs[\s>]|TabsList|TabsTrigger|TabsContent/,
    'Settings tidak boleh merender TabsList/TabsTrigger mendatar',
  );
  assert.doesNotMatch(SETTINGS, /settings-shell/, 'Rail kiri .settings-shell harus sudah diganti');
  assert.doesNotMatch(SETTINGS, /settings-nav__link/, 'Tautan rail kiri harus sudah diganti');
  assert.match(SETTINGS, /min-\[901px\]:hidden/, 'Select bagian mobile tetap ada');
  assert.match(SETTINGS, /data-testid="settings-section-select"/);
  assert.match(SETTINGS_NAV, /export function SettingsNavPane/, 'Panel 2 SettingsNavPane terpasang');
  assert.match(SETTINGS_NAV, /vn-settings-section/);
  assert.match(SETTINGS_NAV, /hashchange/);
});

test('settings mempertahankan seluruh bagian, guard model owner-only, dan hash-nya', () => {
  // Enam bagian lama tidak boleh hilang saat navigasi diganti; `model` adalah
  // bagian ketujuh yang hanya tampil untuk pemilik.
  for (const key of ['business', 'channels', 'agents', 'model', 'team', 'privacy', 'help']) {
    assert.match(SETTINGS, new RegExp(`id="set-${key}"`), `Bagian #set-${key} hilang`);
    assert.match(SETTINGS, new RegExp(`data-section="${key}"`), `Section key "${key}" hilang`);
  }
  // Bagian Model AI tetap dijaga peran pemilik, bukan dipaksakan ke staf.
  assert.match(SETTINGS, /actor\?\.role === 'owner'/, 'Bagian model harus memeriksa peran pemilik');
  assert.match(SETTINGS, /\{section === 'model' && \(/, 'Bagian model dirender kondisional di Panel 3');
  assert.match(
    SETTINGS,
    /active === 'model' && !canManageModel \? 'business' : active/,
    'Pemilihan model tanpa peran owner jatuh kembali ke business',
  );
  // Tautan langsung lama tetap memilih bagian yang benar.
  assert.match(SETTINGS, /#set-\$\{next\}/, 'Navigasi harus menulis hash #set-<bagian>');
  assert.match(SETTINGS, /integrations: 'channels'/, '#set-integrations harus tetap memilih bagian channels');
  assert.match(SETTINGS, /hashchange/, 'Perubahan hash harus tetap memilih bagian');
  assert.match(SETTINGS, /replaceState/, 'Pilihan bagian harus memperbarui hash tanpa menumpuk riwayat');
  // Satu tombol simpan untuk seluruh halaman.
  const saveButtons = SETTINGS.match(/data-testid="settings-save"/g) ?? [];
  assert.equal(saveButtons.length, 1, 'Harus ada tepat satu tombol simpan');
});

test('tidak ada transition-all, warna mentah, atau bayangan berat di semua berkas', () => {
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

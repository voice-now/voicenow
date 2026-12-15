// Navigasi app shell (FE-2): 58px slim rail kanonik + hide legacy + secondary pane.
// Run: node --test web/tests/app-shell-nav.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');

/**
 * Muat modul TS murni tanpa bundler. Stub `require` cukup: `nav-config.ts`
 * hanya mengimpor ikon Lucide (tipe + nilai yang tidak dieksekusi di tes) dan
 * tipe kamus yang hilang saat transpile.
 */
function loadTs(rel) {
  const src = fs.readFileSync(path.join(WEB_DIR, rel), 'utf8');
  const js = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const mod = { exports: {} };
  new Function('module', 'exports', 'require', js)(mod, mod.exports, () => ({}));
  return mod.exports;
}

const V = loadTs('lib/nav-config.ts');
const { commonId } = loadTs('lib/i18n/dictionaries/common.id.ts');
const { commonEn } = loadTs('lib/i18n/dictionaries/common.en.ts');

const NAV_ITEMS = V.navConfig.flatMap((group) => group.items);
const NAV_HREFS = NAV_ITEMS.map((item) => item.href);
const NAV_IDS = NAV_ITEMS.map((item) => item.id);

const LEGACY_ROUTES = [
  '/calls',
  '/call',
  '/live',
  '/realtime',
  '/broadcasts',
  '/reservations',
  '/operations',
  '/ops',
  '/tickets',
  '/analytics',
  '/automations',
  '/activity',
];

test('rail hanya memuat enam tujuan kanonik DESIGN.md §4', () => {
  assert.deepEqual(NAV_IDS, ['inbox', 'agents', 'flows', 'knowledge', 'setup', 'settings']);
  assert.deepEqual(NAV_HREFS, [
    '/inbox',
    '/agents/config',
    '/agents/alur',
    '/agents/pengetahuan',
    '/setup',
    '/settings',
  ]);
  assert.equal(V.navItems.length, NAV_ITEMS.length, 'navItems harus mencerminkan navConfig');
  // Dashboard hidup sebagai monogram, bukan ikon rail ketujuh.
  assert.ok(!NAV_IDS.includes('dashboard'));
});

test('route lama tidak pernah diiklankan di rail', () => {
  for (const legacy of LEGACY_ROUTES) {
    assert.ok(!NAV_HREFS.includes(legacy), `${legacy} tidak boleh menjadi tujuan rail`);
    assert.ok(
      !NAV_ITEMS.some((item) => item.href.startsWith(legacy + '/')),
      `${legacy}/* tidak boleh menjadi tujuan rail`,
    );
    assert.ok(V.NAV_ALIASES[legacy], `${legacy} harus dipetakan di NAV_ALIASES`);
  }
  for (const dead of ['/calls', '/broadcasts', '/live', '/realtime']) {
    assert.ok(!NAV_HREFS.includes(dead));
  }
});

test('setiap alias menunjuk tujuan kanonik, bukan rute mati', () => {
  const canonical = new Set([...NAV_HREFS, '/dashboard']);
  for (const [legacy, target] of Object.entries(V.NAV_ALIASES)) {
    assert.ok(canonical.has(target), `${legacy} menunjuk ${target} yang bukan tujuan kanonik`);
  }
});

test('label nav resolve di kamus ID dan EN tanpa menambah kunci', () => {
  for (const item of V.navItems) {
    for (const dict of [commonId, commonEn]) {
      const label = V.navItemLabel(item, dict.nav);
      assert.equal(typeof label, 'string');
      assert.ok(label.trim().length > 0, `label ${item.id} kosong`);
    }
  }
  const flows = NAV_ITEMS.find((item) => item.id === 'flows');
  const setup = NAV_ITEMS.find((item) => item.id === 'setup');
  assert.equal(V.navItemLabel(flows, commonId.nav), 'Flows');
  assert.equal(V.navItemLabel(flows, commonEn.nav), 'Flows');
  assert.equal(V.navItemLabel(setup, commonId.nav), 'Meta Setup');
  assert.equal(V.navItemLabel(setup, commonEn.nav), 'Meta Setup');
  // Tujuan yang memang punya NavKey tetap mengikuti bahasa UI.
  const agents = NAV_ITEMS.find((item) => item.id === 'agents');
  assert.equal(V.navItemLabel(agents, commonEn.nav), 'Agent Studio');
  assert.equal(V.navItemLabel(agents, commonId.nav), 'Agent Studio');
});

test('hasSecondaryPane tidak aktif di rute mana pun, termasuk /inbox', () => {
  // Inbox memakai filter bar tunggal di dalam workspace; pane kedua menduplikasi
  // chip filter dengan key lama (`needs_human` vs `needs_you`).
  assert.equal(V.hasSecondaryPane('/inbox'), false);
  assert.equal(V.hasSecondaryPane('/inbox/thread'), false);

  // Agent Studio dan Pengaturan memakai Clean Underline Tabs mendatar; pane
  // vertikal tidak boleh menduplikasi sub-navigasi yang sama.
  assert.equal(V.hasSecondaryPane('/agents/config'), false);
  assert.equal(V.hasSecondaryPane('/agents/suara'), false);
  assert.equal(V.hasSecondaryPane('/agents/alur'), false);
  assert.equal(V.hasSecondaryPane('/agents/galeri'), false);
  assert.equal(V.hasSecondaryPane('/agents/aksi'), false);
  assert.equal(V.hasSecondaryPane('/settings'), false);

  assert.equal(V.hasSecondaryPane('/dashboard'), false);
  assert.equal(V.hasSecondaryPane('/setup'), false);
  assert.equal(V.hasSecondaryPane('/console'), false);
  assert.equal(V.hasSecondaryPane('/agents/alur/graf'), false);
  assert.equal(V.hasSecondaryPane('/agents/alur/graf/node-1'), false);
  assert.equal(V.hasSecondaryPane('/calls'), false);
  assert.equal(V.hasSecondaryPane(''), false);
});

test('/agents/aksi tidak lagi menjadi tab Agent Studio dan dialihkan ke /agents/tools', () => {
  const features = loadTs('lib/agent-features.ts');
  const tabs = features.AGENT_STUDIO_TABS;
  assert.ok(Array.isArray(tabs), 'AGENT_STUDIO_TABS harus tersedia');
  assert.equal(tabs.length, 9, 'Agent Studio harus punya sembilan tab bersih');
  assert.ok(
    !tabs.some((tab) => tab.href === '/agents/aksi'),
    '/agents/aksi tidak boleh kembali menjadi tab terpisah',
  );
  const tools = tabs.find((tab) => tab.href === '/agents/tools');
  assert.ok(tools, 'Tab Alat harus ada');
  assert.deepEqual(tools.match, ['/agents/tools', '/agents/aksi']);
  assert.match(features.TEST_STATUS_LABELS.menunggu.hint, /./);
  assert.doesNotMatch(features.TEST_STATUS_LABELS.menunggu.hint, /layanan suara/i);

  const aksiPage = fs.readFileSync(
    path.join(WEB_DIR, 'app', '(app)', 'agents', 'aksi', 'page.tsx'),
    'utf8',
  );
  assert.match(aksiPage, /redirect\(['"]\/agents\/tools['"]\)/, 'halaman /agents/aksi harus redirect ke /agents/tools');
  assert.doesNotMatch(aksiPage, /GuidedToolsPanel/, 'halaman /agents/aksi tidak boleh merender panel duplikat');
});

test('secondary pane tidak menduplikasi tab Agent Studio atau bagian Pengaturan', () => {
  const pane = fs.readFileSync(
    path.join(WEB_DIR, 'components', 'app-shell', 'secondary-pane.tsx'),
    'utf8',
  );
  assert.match(pane, /data-testid="secondary-pane"/);
  assert.match(pane, /w-\[248px\]/);
  assert.match(pane, /w-0/);
  assert.doesNotMatch(pane, /AGENT_STUDIO_TABS/, 'pane tidak boleh merender ulang tab Agent Studio');
  assert.doesNotMatch(pane, /#set-business/, 'pane tidak boleh merender ulang anchor Pengaturan');
  assert.doesNotMatch(pane, /#set-/, 'pane tidak boleh memuat anchor Pengaturan');
  assert.match(pane, /\/inbox\?filter=all/, 'pane tetap mengurus filter antrean inbox');
});

test('canonicalNavHref dan isNavActive menangani alias tanpa merusak rute langsung', () => {
  assert.equal(V.canonicalNavHref('/operations'), '/inbox');
  assert.equal(V.canonicalNavHref('/ops'), '/inbox');
  assert.equal(V.canonicalNavHref('/tickets'), '/inbox');
  assert.equal(V.canonicalNavHref('/reservations'), '/inbox');
  assert.equal(V.canonicalNavHref('/calls'), '/inbox');
  assert.equal(V.canonicalNavHref('/calls/abc'), '/inbox');
  assert.equal(V.canonicalNavHref('/live'), '/inbox');
  assert.equal(V.canonicalNavHref('/broadcasts'), '/inbox');
  assert.equal(V.canonicalNavHref('/analytics'), '/inbox');
  assert.equal(V.canonicalNavHref('/activity'), '/inbox');
  assert.equal(V.canonicalNavHref('/realtime'), '/agents/config');
  assert.equal(V.canonicalNavHref('/automations'), '/agents/alur');
  assert.equal(V.canonicalNavHref('/knowledge'), '/agents/pengetahuan');

  assert.equal(V.isNavActive('/inbox', '/operations'), true);
  assert.equal(V.isNavActive('/agents/config', '/realtime'), true);
  assert.equal(V.isNavActive('/agents/pengetahuan', '/knowledge'), true);
  assert.equal(V.isNavActive('/settings', '/connect'), true);
  assert.equal(V.isNavActive('/agents/alur', '/agents/alur/graf'), true);
  assert.equal(V.isNavActive('/agents/config', '/agents/uji'), true);
  assert.equal(V.isNavActive('/settings', '/inbox'), false);

  assert.equal(V.canonicalNavHref('/setup'), '/setup');
  assert.equal(V.canonicalNavHref('/dashboard'), null);
  assert.equal(V.canonicalNavHref('/'), null);
});

test('navKeyForPath tetap type-safe untuk judul header', () => {
  assert.equal(V.navKeyForPath('/inbox'), 'inbox');
  assert.equal(V.navKeyForPath('/agents/config'), 'agents');
  assert.equal(V.navKeyForPath('/agents/suara'), 'agents');
  // Flows belum punya NavKey; labelnya dipinjam dari Agent Studio.
  assert.equal(V.navKeyForPath('/agents/alur'), 'agents');
  assert.equal(V.navKeyForPath('/dashboard'), 'dashboard');
  assert.equal(V.navKeyForPath('/setup'), null);
  assert.equal(V.navKeyForPath('/tidak-ada'), null);
});

test('setiap URL kanonik dan URL lama tetap punya halaman (tidak 404)', () => {
  const directRoutes = [
    ...NAV_HREFS,
    '/dashboard',
    '/console',
    '/agents/alur/graf',
    ...LEGACY_ROUTES,
    '/knowledge',
    '/connect',
    '/integrations',
    '/help',
  ];
  for (const route of directRoutes) {
    const page = path.join(WEB_DIR, 'app', '(app)', route.slice(1), 'page.tsx');
    assert.ok(fs.existsSync(page), `halaman ${route} hilang — tautan langsung akan 404`);
  }
});

test('sumber rail memakai Tooltip shadcn dan tidak mengiklankan panggilan', () => {
  const sidebar = fs.readFileSync(path.join(WEB_DIR, 'components', 'app-shell', 'app-sidebar.tsx'), 'utf8');
  const mobile = fs.readFileSync(path.join(WEB_DIR, 'components', 'app-shell', 'mobile-tab-bar.tsx'), 'utf8');
  assert.match(sidebar, /data-testid="app-sidebar"/);
  assert.match(sidebar, /w-\[58px\]/);
  assert.match(sidebar, /TooltipProvider/);
  assert.match(sidebar, /tabular-nums/);
  assert.doesNotMatch(sidebar, /calls/);
  assert.doesNotMatch(mobile, /TAB_IDS:\s*NavId\[\]\s*=\s*\[[^\]]*'calls'/);
  assert.match(mobile, /data-testid="mobile-tab-bar"/);
});

test('rail dan drawer memakai Logo VoiceNow resmi, bukan teks placeholder VN', () => {
  const sidebar = fs.readFileSync(path.join(WEB_DIR, 'components', 'app-shell', 'app-sidebar.tsx'), 'utf8');
  assert.match(sidebar, /import\s*\{\s*Logo\s*\}\s*from\s*['"]@\/components\/brand\/logo['"]/);
  const logos = sidebar.match(/<Logo\s+variant="symbol"\s+tone="white"/g) ?? [];
  assert.equal(logos.length, 2, 'rail desktop dan drawer mobile sama-sama merender symbol putih');
  assert.doesNotMatch(sidebar, />\s*VN\s*</, 'tidak boleh ada teks placeholder VN di sidebar');
  assert.match(sidebar, /Voice Now — \{nav\.fallback\}/);
});

test('console shell merender /inbox sebagai workspace flush edge-to-edge', () => {
  const shell = fs.readFileSync(
    path.join(WEB_DIR, 'components', 'app-shell', 'console-shell.tsx'),
    'utf8',
  );
  assert.match(
    shell,
    /const workspaceRoute =[\s\S]*?pathname === '\/inbox'[\s\S]*?pathname\.startsWith\('\/inbox\/'\)/,
  );
  assert.match(shell, /vn-main-inner--flush/);
});

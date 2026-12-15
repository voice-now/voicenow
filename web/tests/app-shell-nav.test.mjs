// Navigasi app shell: rail 4 ikon terpadu (logo hitam) + 3-pane universal + Panel 2.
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

test('rail hanya memuat empat tujuan kanonik terpadu DESIGN.md §4', () => {
  assert.deepEqual(NAV_IDS, ['inbox', 'agents', 'setup', 'settings']);
  assert.deepEqual(NAV_HREFS, [
    '/inbox',
    '/agents/config',
    '/setup',
    '/settings',
  ]);
  assert.equal(V.navItems.length, NAV_ITEMS.length, 'navItems harus mencerminkan navConfig');
  // Dashboard hidup sebagai logo hitam di puncak rail, bukan ikon rail kelima.
  assert.ok(!NAV_IDS.includes('dashboard'));
  // Flows dan Knowledge Base hidup di dalam Agent Studio — bukan ikon rail duplikat.
  for (const duplicate of ['flows', 'knowledge']) {
    assert.ok(!NAV_IDS.includes(duplicate), `${duplicate} tidak boleh menjadi ikon rail terpisah`);
  }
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
    assert.ok(
      canonical.has(target) || target.startsWith('/agents/'),
      `${legacy} menunjuk ${target} yang bukan tujuan kanonik`,
    );
    assert.equal(V.canonicalNavHref(legacy), target, `${legacy} harus resolve ke ${target}`);
  }
  assert.equal(V.NAV_ALIASES['/automations'], '/agents/config');
  assert.equal(V.NAV_ALIASES['/knowledge'], '/agents/config');
  assert.equal(V.NAV_ALIASES['/connect'], '/settings');
});

test('label nav resolve di kamus ID dan EN tanpa menambah kunci', () => {
  for (const item of V.navItems) {
    for (const dict of [commonId, commonEn]) {
      const label = V.navItemLabel(item, dict.nav);
      assert.equal(typeof label, 'string');
      assert.ok(label.trim().length > 0, `label ${item.id} kosong`);
    }
  }
  const setup = NAV_ITEMS.find((item) => item.id === 'setup');
  assert.equal(V.navItemLabel(setup, commonId.nav), 'Meta Setup');
  assert.equal(V.navItemLabel(setup, commonEn.nav), 'Meta Setup');
  // Tujuan yang memang punya NavKey tetap mengikuti bahasa UI.
  const agents = NAV_ITEMS.find((item) => item.id === 'agents');
  assert.equal(V.navItemLabel(agents, commonEn.nav), 'Agent Studio');
  assert.equal(V.navItemLabel(agents, commonId.nav), 'Agent Studio');
  assert.equal(commonEn.nav.items.knowledge, 'Knowledge Base');
  assert.equal(commonId.nav.items.knowledge, 'Basis Pengetahuan');
});

test('hasSecondaryPane aktif di semua rute console dan false untuk string kosong', () => {
  const consoleRoutes = [
    '/inbox',
    '/inbox/thread',
    '/inbox/123',
    '/agents',
    '/agents/config',
    '/agents/suara',
    '/agents/alur',
    '/agents/alur/graf',
    '/agents/alur/graf/node-1',
    '/agents/pengetahuan',
    '/agents/galeri',
    '/agents/aksi',
    '/settings',
    '/settings/channels',
    '/dashboard',
    '/setup',
    '/connect',
    '/console',
    '/knowledge',
    '/automations',
    '/realtime',
    '/reservations',
    '/operations',
    '/ops',
    '/calls',
    '/broadcasts',
    '/tickets',
    '/analytics',
    '/activity',
    '/integrations',
    '/help',
  ];
  for (const route of consoleRoutes) {
    assert.equal(V.hasSecondaryPane(route), true, `${route} harus punya Panel 2`);
  }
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
  assert.equal(tools.label, 'Tools');
  assert.match(features.TEST_STATUS_LABELS.menunggu.hint, /./);
  assert.doesNotMatch(features.TEST_STATUS_LABELS.menunggu.hint, /layanan suara/i);

  const aksiPage = fs.readFileSync(
    path.join(WEB_DIR, 'app', '(app)', 'agents', 'aksi', 'page.tsx'),
    'utf8',
  );
  assert.match(aksiPage, /redirect\(['"]\/agents\/tools['"]\)/, 'halaman /agents/aksi harus redirect ke /agents/tools');
  assert.doesNotMatch(aksiPage, /GuidedToolsPanel/, 'halaman /agents/aksi tidak boleh merender panel duplikat');
});

test('secondary pane memasang keempat Panel 2 modular tanpa menduplikasi tab mendatar', () => {
  const pane = fs.readFileSync(
    path.join(WEB_DIR, 'components', 'app-shell', 'secondary-pane.tsx'),
    'utf8',
  );
  assert.match(pane, /data-testid="secondary-pane"/);
  assert.match(pane, /w-\[300px\]/, 'Panel 2 Inbox selebar 300px');
  assert.match(pane, /w-\[248px\]/, 'Panel 2 Agent Studio/Settings/Overview selebar 248px');
  assert.match(pane, /w-0/, 'pane dapat diciutkan lewat ⌘B');
  assert.match(pane, /from '@\/components\/inbox\/inbox-queue-pane'/, 'InboxQueuePane terpasang');
  assert.match(pane, /from '@\/components\/agents\/agents-nav-pane'/, 'AgentsNavPane terpasang');
  assert.match(pane, /from '@\/components\/app-shell\/settings-nav-pane'/, 'SettingsNavPane terpasang');
  assert.match(pane, /from '@\/components\/dashboard\/overview-nav-pane'/, 'OverviewNavPane terpasang');
  assert.match(pane, /<InboxQueuePane \/>/);
  assert.match(pane, /<AgentsNavPane pathname=\{pathname\} \/>/);
  assert.match(pane, /<SettingsNavPane \/>/);
  assert.match(pane, /<OverviewNavPane mode="setup" \/>/);
  assert.match(pane, /<OverviewNavPane mode="dashboard" \/>/);
  assert.doesNotMatch(pane, /AGENT_STUDIO_TABS/, 'pane tidak boleh merender ulang tab Agent Studio');
  assert.doesNotMatch(pane, /#set-/, 'anchor Pengaturan dimiliki SettingsNavPane, bukan ditulis ulang');
  assert.doesNotMatch(pane, /inbox\?filter=/, 'filter antrean lama sudah diganti InboxQueuePane');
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

  // Flows & Knowledge Base terpadu ke Agent Studio (/agents/config).
  assert.equal(V.canonicalNavHref('/realtime'), '/agents/config');
  assert.equal(V.canonicalNavHref('/automations'), '/agents/config');
  assert.equal(V.canonicalNavHref('/agents/alur'), '/agents/config');
  assert.equal(V.canonicalNavHref('/agents/alur/graf'), '/agents/config');
  assert.equal(V.canonicalNavHref('/agents/pengetahuan'), '/agents/config');
  assert.equal(V.canonicalNavHref('/knowledge'), '/agents/config');

  assert.equal(V.isNavActive('/inbox', '/operations'), true);
  assert.equal(V.isNavActive('/agents/config', '/realtime'), true);
  assert.equal(V.isNavActive('/agents/config', '/agents/alur'), true);
  assert.equal(V.isNavActive('/agents/config', '/agents/alur/graf'), true);
  assert.equal(V.isNavActive('/agents/config', '/agents/pengetahuan'), true);
  assert.equal(V.isNavActive('/agents/config', '/knowledge'), true);
  assert.equal(V.isNavActive('/agents/config', '/automations'), true);
  assert.equal(V.isNavActive('/settings', '/connect'), true);
  assert.equal(V.isNavActive('/agents/config', '/agents/uji'), true);
  assert.equal(V.isNavActive('/settings', '/inbox'), false);

  assert.equal(V.canonicalNavHref('/setup'), '/setup');
  assert.equal(V.canonicalNavHref('/dashboard'), null);
  assert.equal(V.canonicalNavHref('/'), null);
});

test('navKeyForPath tetap type-safe untuk judul header Flows dan Knowledge Base', () => {
  assert.equal(V.navKeyForPath('/inbox'), 'inbox');
  assert.equal(V.navKeyForPath('/agents/config'), 'agents');
  assert.equal(V.navKeyForPath('/agents/suara'), 'agents');
  // Flows belum punya NavKey; ikon rail dan judulnya milik Agent Studio.
  assert.equal(V.navKeyForPath('/agents/alur'), 'agents');
  assert.equal(V.navKeyForPath('/agents/pengetahuan'), 'knowledge');
  assert.equal(V.navKeyForPath('/knowledge'), 'knowledge');
  assert.equal(V.navKeyForPath('/dashboard'), 'dashboard');
  assert.equal(V.navKeyForPath('/setup'), null);
  assert.equal(V.navKeyForPath('/tidak-ada'), null);

  const header = fs.readFileSync(
    path.join(WEB_DIR, 'components', 'app-shell', 'app-header.tsx'),
    'utf8',
  );
  assert.match(header, /'\/agents\/alur': 'agents'/, 'Flows memakai judul Agent Studio');
  assert.match(header, /'\/agents\/pengetahuan': 'knowledge'/, 'Pengetahuan memakai judul Knowledge Base');
  assert.match(header, /'\/knowledge': 'knowledge'/);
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

test('sumber rail memakai Tooltip shadcn, empat tab mobile, dan tidak mengiklankan panggilan', () => {
  const sidebar = fs.readFileSync(path.join(WEB_DIR, 'components', 'app-shell', 'app-sidebar.tsx'), 'utf8');
  const mobile = fs.readFileSync(path.join(WEB_DIR, 'components', 'app-shell', 'mobile-tab-bar.tsx'), 'utf8');
  assert.match(sidebar, /data-testid="app-sidebar"/);
  assert.match(sidebar, /w-\[58px\]/);
  assert.match(sidebar, /TooltipProvider/);
  assert.match(sidebar, /tabular-nums/);
  assert.doesNotMatch(sidebar, /calls/);
  assert.match(mobile, /data-testid="mobile-tab-bar"/);
  assert.match(
    mobile,
    /const TAB_IDS: NavId\[\] = \['inbox', 'agents', 'setup', 'settings'\]/,
    'bottom bar memuat empat tab terpadu yang sama dengan rail',
  );
  assert.doesNotMatch(mobile, /TAB_IDS: NavId\[\] = \[[^\]]*'calls'/);
  assert.doesNotMatch(mobile, /TAB_IDS: NavId\[\] = \[[^\]]*'flows'/);
});

test('rail dan drawer memakai Logo VoiceNow resmi dengan tile hitam bg-foreground', () => {
  const sidebar = fs.readFileSync(path.join(WEB_DIR, 'components', 'app-shell', 'app-sidebar.tsx'), 'utf8');
  assert.match(sidebar, /import\s*\{\s*Logo\s*\}\s*from\s*['"]@\/components\/brand\/logo['"]/);
  const logos = sidebar.match(/<Logo\s+variant="symbol"\s+tone="white"/g) ?? [];
  assert.equal(logos.length, 2, 'rail desktop dan drawer mobile sama-sama merender symbol putih');

  // Kedua tile 38×38 memakai bg-foreground (#09090B), bukan bg-primary.
  const blackTiles = sidebar.match(/className="[^"]*h-\[38px\] w-\[38px\][^"]*bg-foreground[^"]*"/g) ?? [];
  assert.equal(blackTiles.length, 2, 'tile logo rail dan drawer harus memakai bg-foreground hitam');
  assert.doesNotMatch(sidebar, /h-\[38px\] w-\[38px\][^"]*bg-primary/, 'tile logo tidak boleh kembali hijau/teal');
  assert.match(sidebar, /<span className="sr-only">Voice Now: \{nav\.fallback\}<\/span>/);
  assert.match(sidebar, /href="\/dashboard"[\s\S]{0,600}bg-foreground[\s\S]{0,600}Voice Now: \{nav\.fallback\}/);
  assert.doesNotMatch(sidebar, />\s*VN\s*</, 'tidak boleh ada teks placeholder VN di sidebar');
  assert.doesNotMatch(sidebar, /#[0-9a-fA-F]{3,8}\b/, 'tidak boleh ada hex mentah di JSX sidebar');
});

test('console shell membungkus Panel 2 + workspace dengan InboxWorkspaceProvider dan flush /inbox', () => {
  const shell = fs.readFileSync(
    path.join(WEB_DIR, 'components', 'app-shell', 'console-shell.tsx'),
    'utf8',
  );
  assert.match(shell, /import \{ InboxWorkspaceProvider \} from '@\/components\/inbox\/inbox-workspace-store'/);
  assert.match(shell, /const isInboxRoute = pathname === '\/inbox' \|\| pathname\.startsWith\('\/inbox\/'\)/);
  assert.match(
    shell,
    /<InboxWorkspaceProvider active=\{isInboxRoute\}>[\s\S]*?<SecondaryPane[\s\S]*?<main className="vn-main print:!bg-white">[\s\S]*?<\/InboxWorkspaceProvider>/,
    'provider membungkus SecondaryPane dan main bersama',
  );
  assert.match(
    shell,
    /const workspaceRoute =\s*isInboxRoute \|\|\s*pathname === '\/agents\/alur\/graf' \|\|\s*pathname\.startsWith\('\/agents\/alur\/graf\/'\)/,
  );
  assert.match(shell, /vn-main-inner--flush/);
});

test('CSS console menghapus gutter tengah, memakai permukaan kartu, dan 4 tab mobile', () => {
  const css = fs.readFileSync(path.join(WEB_DIR, 'app', 'globals.css'), 'utf8');
  const mainInner = css.match(/\.vn-console \.vn-main-inner\s*\{([\s\S]*?)\}/)?.[1] ?? '';
  assert.match(mainInner, /width:\s*100%/);
  assert.match(mainInner, /max-width:\s*none/, 'Panel 3 tidak boleh dibatasi kotak 1320px');
  assert.doesNotMatch(mainInner, /max-width:\s*1320px/);

  const main = css.match(/\.vn-console \.vn-main\s*\{([\s\S]*?)\}/)?.[1] ?? '';
  assert.match(main, /background:\s*hsl\(var\(--card\)\)/);
  assert.match(main, /overflow-x:\s*clip/);

  const flush = css.match(/\.vn-console \.vn-main-inner--flush\s*\{([\s\S]*?)\}/)?.[1] ?? '';
  assert.match(flush, /padding:\s*0/);
  assert.match(flush, /height:\s*100%/);

  const thread = css.match(/\.vn-console \.inbox-ai-thread\s*\{([\s\S]*?)\}/)?.[1] ?? '';
  assert.match(thread, /width:\s*100%/);
  assert.match(thread, /flex:\s*1 1 auto/);
  assert.match(css, /grid-template-columns:\s*repeat\(4,\s*minmax\(0,\s*1fr\)\)/);
});

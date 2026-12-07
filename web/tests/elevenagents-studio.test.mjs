/**
 * ELEVENAGENTS-13 — pengujian Agent Studio (web).
 *
 * `node --test` tanpa DOM library dan tanpa dependency baru. Semua berkas
 * dibaca sebagai teks; tidak ada React yang dijalankan. Tiga kelompok uji:
 *
 * 1. Kontrak navigasi: sembilan tab, label, redirect, dan rute workspace.
 * 2. Kontrak copy: istilah teknis terlarang tidak boleh muncul sebagai teks
 *    yang dibaca pengguna. Karena berkas sumber memakai kunci JSON `node_id`
 *    dan `JSON.stringify`, pemindaian dibatasi pada **copy manusia**: teks JSX,
 *    atribut label/placeholder/judul, dan literal string yang berupa kalimat.
 * 3. Kontrak angka: matriks fitur per paket (CONTRACTS.md §1) sama dengan
 *    `PLAN_FEATURES_D24` backend, katalog 10 template vertikal, peta label
 *    status uji, dan path REST (§4).
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.resolve(HERE, '..');
const ROOT = path.resolve(WEB, '..');

const readWeb = (relative) => readFileSync(path.join(WEB, relative), 'utf8');
const readRoot = (relative) => readFileSync(path.join(ROOT, relative), 'utf8');

const NEW_COMPONENTS = [
  'components/agents/TemplateGallerySplitPane.tsx',
  'components/agents/GuidedProceduresPanel.tsx',
  'components/agents/GuidedWorkflowPanel.tsx',
  'components/agents/GuidedAudioQueuePanel.tsx',
  'components/agents/GuidedGuardrailsPanel.tsx',
  'components/agents/GuidedToolsPanel.tsx',
  'components/agents/EvaluationTopicsPanel.tsx',
  'components/agents/AutomatedTestingPanel.tsx',
];

const AGENT_PAGES = [
  'app/(app)/agents/page.tsx',
  'app/(app)/agents/layout.tsx',
  'app/(app)/agents/galeri/page.tsx',
  'app/(app)/agents/alur/page.tsx',
  'app/(app)/agents/suara/page.tsx',
  'app/(app)/agents/pengaman/page.tsx',
  'app/(app)/agents/aksi/page.tsx',
  'app/(app)/agents/pengetahuan/page.tsx',
  'app/(app)/agents/evaluasi/page.tsx',
  'app/(app)/agents/uji/page.tsx',
];

const COPY_FILES = [...NEW_COMPONENTS, 'components/flow/agents-tabs.tsx', ...AGENT_PAGES];

// --------------------------------------------------------------- utilities --

/** Buang komentar supaya contoh kode di komentar tidak dihitung sebagai copy. */
function stripComments(source) {
  return source
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .replace(/(^|[^:])\/\/.*$/gm, '$1 ');
}

/**
 * Ambil teks yang benar-benar dibaca pengguna:
 * - teks JSX di antara tag,
 * - atribut copy (placeholder/title/aria-label/alt),
 * - literal berkutip tunggal dan template literal yang berbentuk kalimat.
 * Nama kelas Tailwind juga ikut (aman: tidak memuat istilah terlarang).
 */
function humanCopy(source) {
  const code = stripComments(source);
  const parts = [];
  // Teks JSX hanya diambil per baris supaya generic TypeScript (`useState<{…}>`)
  // tidak terbaca sebagai kalimat.
  for (const line of code.split('\n')) {
    for (const match of line.matchAll(/>([^<>{}]{2,})</g)) parts.push(match[1]);
  }
  for (const match of code.matchAll(/(?:placeholder|title|aria-label|alt)="([^"]{2,})"/g)) parts.push(match[1]);
  for (const match of code.matchAll(/'([^'\\\n]{6,})'/g)) {
    // Literal berkutip hanya dihitung sebagai copy bila berbentuk kalimat.
    if (/\s/.test(match[1])) parts.push(match[1]);
  }
  for (const match of code.matchAll(/`([^`$\n]{8,})`/g)) {
    if (/\s/.test(match[1])) parts.push(match[1]);
  }
  return parts
    .map((part) => part.replace(/\s+/g, ' ').trim())
    .filter((part) => part.length > 2)
    .filter((part) => /[A-Za-z]{2}/.test(part))
    .filter((part) => !/[={};]|=>/.test(part))
    .join('\n');
}

const FORBIDDEN_COPY = [
  [/\bJSON\b/, 'istilah JSON'],
  [/\bnode_id\b/, 'kunci node_id'],
  [/webhook payload/i, 'frasa "webhook payload"'],
  [/\bqwen\s*36\b|\bqwen36\b/i, 'nama model'],
  [/\bclaude[- ][\w.]/i, 'nama model'],
  [/\bgpt-\d/i, 'nama model'],
  [/\bSSRF\b/, 'istilah SSRF'],
  [/API[_ ]?key/i, 'istilah API key'],
  [/\bprompt injection\b/i, 'istilah prompt injection'],
  [/\bCIDR\b/, 'istilah CIDR'],
  [/\bembedding(s)?\b/i, 'istilah embedding'],
  [/\bRAG\b/, 'istilah RAG'],
  [/\bendpoint\b/i, 'istilah endpoint'],
  [/\bprovider\b/i, 'istilah provider'],
  [/\btoken\b/i, 'istilah token'],
];

/** Literal path `/api/...` termasuk awalan template literal (berhenti di `${`). */
function apiPaths(source) {
  const found = new Set();
  for (const match of source.matchAll(/['"`](\/api\/[^'"`$\s]*)/g)) found.add(match[1]);
  return [...found];
}

// ------------------------------------------------------------ 1. navigasi --

// OPS-24 — urutan kerja baru: identitas langsung setelah template, dan label
// sentence case.
const EXPECTED_TABS = [
  ['/agents/galeri', 'Template'],
  ['/agents/config', 'Identitas & sapaan'],
  ['/agents/alur', 'Alur & SOP'],
  ['/agents/suara', 'Suara & antrean'],
  ['/agents/pengaman', 'Pagar pengaman'],
  ['/agents/aksi', 'Aksi & integrasi'],
  ['/agents/pengetahuan', 'Pengetahuan'],
  ['/agents/evaluasi', 'Evaluasi & topik'],
  ['/agents/uji', 'Uji otomatis'],
];

test('Agent Studio punya sembilan tab dengan label dan urutan yang dikontrakkan', () => {
  const features = readWeb('lib/agent-features.ts');
  const tabs = readWeb('components/flow/agents-tabs.tsx');
  const entries = [...features.matchAll(/\{ href: '(\/agents\/[^']+)', label: '([^']+)'/g)].map((m) => [m[1], m[2]]);
  assert.equal(entries.length, 9, 'AGENT_STUDIO_TABS harus berisi 9 entri');
  assert.deepEqual(entries, EXPECTED_TABS);
  assert.match(tabs, /AGENT_STUDIO_TABS/, 'agents-tabs harus membaca daftar tab bersama');
  assert.match(tabs, /role="tablist"/);
  assert.match(tabs, /role="tab"/);
  assert.match(tabs, /aria-selected=\{active\}/);
});

test('pintu /agents mengarah ke galeri dan semua tab agen hadir di layout', () => {
  const page = readWeb('app/(app)/agents/page.tsx');
  assert.match(page, /redirect\('\/agents\/galeri'\)/);
  // OPS-24: kepala agen dan strip sembilan tab hadir di SEMUA rute agen,
  // termasuk layar kerja (alur, uji), supaya konteks tidak hilang.
  const layout = readWeb('app/(app)/agents/layout.tsx');
  assert.match(layout, /<AgentStudioHeader \/>/);
  assert.match(layout, /<AgentsTabs \/>/);
});

test('sembilan halaman agen ada di berkas', () => {
  for (const page of AGENT_PAGES) {
    assert.ok(existsSync(path.join(WEB, page)), `${page} harus ada`);
  }
});

// ---------------------------------------------------------------- 2. copy --

test('copy Agent Studio bebas istilah teknis terlarang', () => {
  let scanned = 0;
  for (const file of COPY_FILES) {
    const copy = humanCopy(readWeb(file));
    scanned += copy.length;
    for (const [pattern, label] of FORBIDDEN_COPY) {
      const match = copy.match(pattern);
      assert.equal(match, null, `${file}: dilarang memakai ${label} (ditemukan "${match?.[0] ?? ''}")`);
    }
  }
  // Penjaga agar uji tidak lolos karena ekstraksi copy kosong.
  assert.ok(scanned > 5000, `copy yang dipindai terlalu sedikit (${scanned} karakter)`);
});

test('panel pagar pengaman menyatakan privasi v1.7 sebagai janji tetap', () => {
  const guardrails = readWeb('components/agents/GuidedGuardrailsPanel.tsx');
  assert.match(guardrails, /Audio dan transkrip tidak disimpan\./);
  assert.match(guardrails, /Selalu aktif/);
  assert.doesNotMatch(stripComments(guardrails), /record_voice/, 'UI tidak membuka kunci privasi mentah');
});

test('panel aksi tidak pernah menampilkan referensi kunci akses kembali', () => {
  const tools = readWeb('components/agents/GuidedToolsPanel.tsx');
  assert.doesNotMatch(tools, /secret_ref/);
  assert.match(tools, /\{ACCESS_KEY_HELP\}/);
  assert.match(readWeb('lib/agent-features.ts'), /Kunci akses hanya dikirim sekali saat disimpan dan tidak pernah ditampilkan lagi\./);
});

test('komponen baru tidak menulis payload atau respons ke konsol', () => {
  for (const file of [...NEW_COMPONENTS, 'lib/elevenagents-api.ts']) {
    const source = stripComments(readWeb(file));
    assert.doesNotMatch(source, /console\.(log|debug|info|warn|error)/, `${file} tidak boleh mencetak payload`);
  }
});

// -------------------------------------------------------- 3. matriks paket --

const EXPECTED_MATRIX = {
  starter: {
    templates: true,
    workflow_branches: 1,
    procedures_max: 0,
    evaluation: false,
    data_collection_fields: 3,
    audio_advanced: false,
    queue: false,
    queue_slots: 0,
    queue_custom_hold_audio: false,
    llm_presets: ['hemat'],
    tools: ['handoff', 'note'],
    kb_limit: 5,
    kb_crawl: false,
    guardrails_custom: false,
    voice_cloning: false,
    topics: false,
    testing_runs_per_month: 5,
    testing_credit_fee: 5,
  },
  pro: {
    templates: true,
    workflow_branches: null,
    procedures_max: 5,
    evaluation: true,
    data_collection_fields: 10,
    audio_advanced: true,
    queue: true,
    queue_slots: 3,
    queue_custom_hold_audio: false,
    llm_presets: ['hemat', 'mendalam'],
    tools: ['handoff', 'note', 'booking', 'notify'],
    kb_limit: 20,
    kb_crawl: true,
    guardrails_custom: false,
    voice_cloning: false,
    topics: true,
    testing_runs_per_month: 25,
    testing_credit_fee: 5,
  },
  business: {
    templates: true,
    workflow_branches: null,
    procedures_max: 20,
    evaluation: true,
    data_collection_fields: 20,
    audio_advanced: true,
    queue: true,
    queue_slots: 5,
    queue_custom_hold_audio: true,
    llm_presets: ['hemat', 'mendalam'],
    tools: ['handoff', 'note', 'booking', 'notify', 'webhook'],
    kb_limit: null,
    kb_crawl: true,
    guardrails_custom: true,
    voice_cloning: true,
    topics: true,
    testing_runs_per_month: 100,
    testing_credit_fee: 5,
  },
  trial: {
    templates: true,
    workflow_branches: 1,
    procedures_max: 0,
    evaluation: false,
    data_collection_fields: 3,
    audio_advanced: false,
    queue: false,
    queue_slots: 0,
    queue_custom_hold_audio: false,
    llm_presets: ['hemat'],
    tools: ['handoff', 'note'],
    kb_limit: 5,
    kb_crawl: false,
    guardrails_custom: false,
    voice_cloning: false,
    topics: false,
    testing_runs_per_month: 5,
    testing_credit_fee: 5,
  },
};

function parseArray(raw) {
  return raw
    .replace(/^\[|\]$/g, '')
    .split(',')
    .map((item) => item.trim().replace(/^['"]|['"]$/g, ''))
    .filter(Boolean);
}

function parseNumberOrNull(raw) {
  if (raw === 'null' || raw === 'None') return null;
  if (raw === 'true' || raw === 'True') return true;
  if (raw === 'false' || raw === 'False') return false;
  return Number(raw);
}

/** Baca literal `PLAN_FEATURES_D24` dari modul TypeScript (tanpa mengeksekusi). */
function parseFrontendMatrix(source) {
  const start = source.indexOf('export const PLAN_FEATURES_D24');
  assert.ok(start >= 0, 'PLAN_FEATURES_D24 harus diekspor dari lib/agent-features.ts');
  const body = source.slice(start, source.indexOf('\n};', start));
  const matrix = {};
  for (const plan of ['starter', 'pro', 'business', 'trial']) {
    const planStart = body.indexOf(`  ${plan}: {`);
    assert.ok(planStart >= 0, `blok paket ${plan} harus ada`);
    const planEnd = body.indexOf('\n  },', planStart);
    const block = body.slice(planStart, planEnd > planStart ? planEnd : body.length);
    const row = {};
    for (const match of block.matchAll(/(\w+):\s*(true|false|null|-?\d+|\[[^\]]*\])/g)) {
      row[match[1]] = match[2].startsWith('[') ? parseArray(match[2]) : parseNumberOrNull(match[2]);
    }
    matrix[plan] = row;
  }
  return matrix;
}

/** Baca `PLAN_FEATURES_D24` dari modul Python tanpa menjalankannya. */
function parseBackendMatrix(source) {
  const start = source.indexOf('PLAN_FEATURES_D24: Final = MappingProxyType(');
  assert.ok(start >= 0, 'PLAN_FEATURES_D24 harus ada di catalog_d24.py');
  const tail = source.indexOf('PLAN_FEATURES_TRIAL', start);
  const body = source.slice(start, tail > start ? tail : source.length);
  const starts = ['starter', 'pro', 'business'].map((plan) => body.indexOf(`"${plan}": MappingProxyType(`));
  const matrix = {};
  starts.forEach((planStart, index) => {
    assert.ok(planStart >= 0, `blok paket ${index} harus ada`);
    const planEnd = index + 1 < starts.length ? starts[index + 1] : body.length;
    const block = body.slice(planStart, planEnd);
    const row = {};
    for (const match of block.matchAll(/"(\w+)":\s*(True|False|None|-?\d+|\([^)]*\))/g)) {
      const raw = match[2];
      row[match[1]] = raw.startsWith('(')
        ? raw.replace(/^\(|\)$/g, '').split(',').map((item) => item.trim().replace(/^['"]|['"]$/g, '')).filter(Boolean)
        : parseNumberOrNull(raw);
    }
    matrix[['starter', 'pro', 'business'][index]] = row;
  });
  return matrix;
}

test('matriks fitur frontend sama dengan CONTRACTS.md §1', () => {
  const matrix = parseFrontendMatrix(readWeb('lib/agent-features.ts'));
  for (const [plan, expected] of Object.entries(EXPECTED_MATRIX)) {
    assert.deepEqual(matrix[plan], expected, `fitur paket ${plan} harus sama dengan kontrak`);
  }
});

test('matriks fitur frontend sama dengan PLAN_FEATURES_D24 backend', () => {
  const backendPath = 'src/commercial/catalog_d24.py';
  assert.ok(existsSync(path.join(ROOT, backendPath)), 'catalog_d24.py harus ada');
  const backend = parseBackendMatrix(readRoot(backendPath));
  const frontend = parseFrontendMatrix(readWeb('lib/agent-features.ts'));
  for (const plan of ['starter', 'pro', 'business']) {
    assert.equal(Object.keys(backend[plan]).length, 18, `backend ${plan} harus memuat 18 kunci`);
    assert.deepEqual(frontend[plan], backend[plan], `paket ${plan} harus identik dengan backend`);
  }
  assert.deepEqual(frontend.trial, frontend.starter, 'trial memakai fitur Starter');
});

// ------------------------------------------------------- 4. katalog template --

const REQUIRED_TEMPLATE_IDS = [
  'klinik-kesehatan',
  'hotel-villa',
  'salon-barbershop',
  'restoran-cafe',
  'customer-support',
  'sales-lead',
  'properti-kpr',
  'bengkel-otomotif',
  'pendidikan-kursus',
  'travel-tour',
];

test('katalog template berisi sepuluh vertikal Indonesia yang unik', () => {
  const catalogPath = path.join(ROOT, 'shared/agent-templates-id.json');
  assert.ok(existsSync(catalogPath), 'shared/agent-templates-id.json harus tersedia');
  const catalog = JSON.parse(readFileSync(catalogPath, 'utf8'));
  const templates = catalog.templates ?? [];
  assert.equal(templates.length, 10);
  assert.deepEqual(templates.map((item) => item.template_id).sort(), [...REQUIRED_TEMPLATE_IDS].sort());
  const verticals = templates.map((item) => item.vertical);
  assert.equal(new Set(verticals).size, 10, 'setiap template memakai vertikal berbeda');
  for (const template of templates) {
    assert.ok(template.name && template.tagline && template.recommended_plan, `${template.template_id} wajib lengkap`);
    const steps = template.steps ?? [];
    assert.ok(steps.length >= 3 && steps.length <= 8, `${template.template_id}: 3–8 langkah`);
    assert.ok((template.knowledge_suggestions ?? []).length >= 3, `${template.template_id}: minimal 3 saran pengetahuan`);
    const scenarios = template.test_scenarios ?? [];
    assert.ok(scenarios.length >= 1 && scenarios.length <= 5, `${template.template_id}: 1–5 skenario uji`);
    const previews = template.preview_turns ?? [];
    assert.ok(previews.length >= 2 && previews.length <= 4, `${template.template_id}: 2–4 preview turn`);
  }
});

test('galeri memakai sepuluh vertikal cadangan yang selaras katalog', () => {
  const features = readWeb('lib/agent-features.ts');
  const start = features.indexOf('export const TEMPLATE_VERTICALS');
  const body = features.slice(start, features.indexOf('];', start));
  const ids = [...body.matchAll(/template_id: '([^']+)'/g)].map((m) => m[1]);
  assert.deepEqual(ids.sort(), [...REQUIRED_TEMPLATE_IDS].sort());
});

// -------------------------------------------------------- 5. label status uji --

test('status hasil uji dipetakan ke teks manusia yang jujur', () => {
  const features = readWeb('lib/agent-features.ts');
  const body = features.slice(
    features.indexOf('export const TEST_STATUS_LABELS'),
    features.indexOf('export function testStatusMeta'),
  );
  const expected = {
    lulus: 'Lulus',
    perlu_perbaikan: 'Perlu perbaikan',
    gagal: 'Gagal',
    menunggu: 'Menunggu',
  };
  for (const [status, label] of Object.entries(expected)) {
    const block = new RegExp(`${status}: \\{([\\s\\S]*?)\\n  \\}`);
    const match = body.match(block);
    assert.ok(match, `status ${status} harus punya entri`);
    assert.ok(match[1].includes(`label: '${label}'`), `status ${status} → "${label}"`);
  }
  assert.match(body, /hint: 'Simulasi belum berjalan karena agen belum terhubung ke layanan suara\.'/);
  assert.match(features, /return TEST_STATUS_LABELS\.menunggu;/);
});

// ------------------------------------------------------------- 6. path REST --

const REQUIRED_API_PATHS = [
  '/api/agents/templates',
  '/api/agents/templates/',
  '/api/agents/me/blueprint',
  '/api/agents/me/blueprint/publish',
  '/api/agents/llm-presets',
  '/api/agents/me/llm-usage/estimate',
  '/api/agents/me/procedures',
  '/api/agents/me/procedures/compile',
  '/api/agents/tools',
  '/api/agents/me/tools',
  '/api/agents/me/tools/webhook',
  '/api/agents/me/tools/webhook/validate',
  '/api/agents/knowledge-base',
  '/api/agents/knowledge-base/text',
  '/api/agents/knowledge-base/url',
  '/api/agents/knowledge-base/file',
  '/api/agents/knowledge-base/crawl',
  '/api/agents/knowledge-base/size',
  '/api/agents/me/insights/topics',
  '/api/agents/me/insights/evaluations',
  '/api/agents/tests',
  '/api/agents/tests/run',
  '/api/agents/tests/results',
];

test('klien Agent Studio memakai path REST yang dikontrakkan', () => {
  const source = readWeb('lib/elevenagents-api.ts');
  const paths = apiPaths(source);
  assert.ok(paths.length >= REQUIRED_API_PATHS.length, 'harus memuat seluruh path kontrak');
  for (const required of REQUIRED_API_PATHS) {
    const found = paths.some((candidate) => candidate === required || candidate.startsWith(`${required}/`));
    assert.ok(found, `path ${required} harus ada`);
  }
  for (const candidate of paths) {
    assert.match(candidate, /^\/api\/agents\//, `path ${candidate} harus berada di bawah /api/agents/`);
  }
  assert.doesNotMatch(stripComments(source), /\bfetch\(/, 'wajib lewat apiFetch, bukan fetch mentah');
  assert.match(source, /method: 'PUT'/);
  assert.match(source, /method: 'DELETE'/);
  assert.match(source, /method: 'PATCH'/);
});

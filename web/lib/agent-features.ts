/**
 * Fitur Agent Studio per paket — cermin `PLAN_FEATURES_D24` backend
 * (`src/commercial/catalog_d24.py`) dan CONTRACTS.md §1.
 *
 * Modul murni: tanpa React, tanpa fetch, tanpa state. Dipakai untuk badge paket,
 * batas jumlah, empty state "terkunci", dan diuji
 * `web/tests/elevenagents-studio.test.mjs` supaya angka di UI tidak pernah
 * berbeda dari katalog backend tanpa ketahuan.
 *
 * The pricing/credit catalogue (`lib/d24.ts`) was removed with the credit meter;
 * this matrix is still the frozen Agent Studio capability map the panels read
 * their limits from. Replacing these gates with operator configuration is a
 * follow-up that needs a backend contract for self-hosted limits.
 */

import type { PlanCode } from './elevenagents-api';

export type PlanFeatures = {
  templates: boolean;
  workflow_branches: number | null;
  procedures_max: number;
  evaluation: boolean;
  data_collection_fields: number;
  audio_advanced: boolean;
  queue: boolean;
  queue_slots: number;
  queue_custom_hold_audio: boolean;
  llm_presets: string[];
  tools: string[];
  kb_limit: number | null;
  kb_crawl: boolean;
  guardrails_custom: boolean;
  voice_cloning: boolean;
  topics: boolean;
  testing_runs_per_month: number;
  testing_credit_fee: number;
};

/** Nilai beku CONTRACTS.md §1 — jangan diubah di UI saja. */
export const PLAN_FEATURES_D24: Record<PlanCode, PlanFeatures> = {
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

export const PLAN_LABEL: Record<PlanCode, string> = {
  starter: 'Starter',
  pro: 'Pro',
  business: 'Bisnis',
  trial: 'Trial',
};

/** Urutan tampil paket (tanpa trial, yang bukan paket berbayar). */
export const PAID_PLAN_ORDER: PlanCode[] = ['starter', 'pro', 'business'];

export function planLabel(code: string | null | undefined): string {
  if (code && code in PLAN_LABEL) return PLAN_LABEL[code as PlanCode];
  return 'Starter';
}

/**
 * Fitur untuk kode paket. Paket tak dikenal (termasuk `null`) memakai fitur Starter,
 * sama dengan `plan_features()` backend — kartu terkunci tampil jujur, bukan kosong.
 */
export function planFeatures(code: string | null | undefined): PlanFeatures {
  if (code && code in PLAN_FEATURES_D24) return { ...PLAN_FEATURES_D24[code as PlanCode] };
  return { ...PLAN_FEATURES_D24.starter };
}

/** Paket minimum yang sudah memuat fitur boolean; `null` bila tak ada paket yang memuat. */
export function minimumPlanFor(
  check: (features: PlanFeatures) => boolean,
): PlanCode | null {
  return PAID_PLAN_ORDER.find((code) => check(PLAN_FEATURES_D24[code])) ?? null;
}

/** "5 dokumen", "tanpa batas angka" untuk limit nullable. */
export function formatLimit(value: number | null | undefined, unit: string): string {
  if (value == null) return `tanpa batas ${unit}`;
  return `${value} ${unit}`;
}

// ---------------------------------------------------------------- tab studio --
// Urutan beku CONTRACTS.md §5.1. `agents-tabs.tsx` membaca daftar ini supaya
// label dan urutan hanya hidup di satu tempat.

export type AgentStudioTab = { href: string; label: string; match: string[] };

// OPS-24 — sembilan tab konsisten, urut kerja: pilih template, tentukan
// identitas, susun alur, atur suara/antrean, pasang pagar, sambungkan aksi,
// isi pengetahuan, evaluasi, lalu uji. Label sentence case; tidak ada tab
// yang hanya ada di satu halaman.
export const AGENT_STUDIO_TABS: AgentStudioTab[] = [
  { href: '/agents/galeri', label: 'Template', match: ['/agents/galeri'] },
  { href: '/agents/config', label: 'Identitas & sapaan', match: ['/agents/config'] },
  { href: '/agents/alur', label: 'Alur & SOP', match: ['/agents/alur'] },
  { href: '/agents/suara', label: 'Suara & antrean', match: ['/agents/suara'] },
  { href: '/agents/pengaman', label: 'Pagar pengaman', match: ['/agents/pengaman'] },
  { href: '/agents/aksi', label: 'Aksi & integrasi', match: ['/agents/aksi'] },
  { href: '/agents/tools', label: 'Alat', match: ['/agents/tools'] },
  { href: '/agents/pengetahuan', label: 'Pengetahuan', match: ['/agents/pengetahuan', '/knowledge'] },
  { href: '/agents/evaluasi', label: 'Evaluasi & topik', match: ['/agents/evaluasi'] },
  { href: '/agents/uji', label: 'Uji otomatis', match: ['/agents/uji'] },
];

// ------------------------------------------------------------- status uji --
// Label jujur untuk `POST /api/agents/tests/run` (§4.7).

export type TestStatus = 'lulus' | 'perlu_perbaikan' | 'gagal' | 'menunggu';

export type TestStatusMeta = {
  label: string;
  /** Nada badge: sukses, perlu dilihat, gagal, atau belum dijalankan. */
  tone: 'success' | 'warning' | 'danger' | 'neutral';
  hint: string;
};

export const TEST_STATUS_LABELS: Record<TestStatus, TestStatusMeta> = {
  lulus: {
    label: 'Lulus',
    tone: 'success',
    hint: 'Agen menjawab sesuai harapan skenario.',
  },
  perlu_perbaikan: {
    label: 'Perlu perbaikan',
    tone: 'warning',
    hint: 'Sebagian jawaban belum sesuai; periksa alur atau pengetahuan.',
  },
  gagal: {
    label: 'Gagal',
    tone: 'danger',
    hint: 'Agen tidak menangani skenario ini sesuai harapan.',
  },
  menunggu: {
    label: 'Menunggu',
    tone: 'neutral',
    hint: 'Simulasi belum berjalan karena agen belum terhubung ke layanan suara.',
  },
};

export function testStatusMeta(status: string | null | undefined): TestStatusMeta {
  if (status && status in TEST_STATUS_LABELS) return TEST_STATUS_LABELS[status as TestStatus];
  return TEST_STATUS_LABELS.menunggu;
}

// ----------------------------------------------------------- template katalog --
/**
 * Sepuluh vertikal kurasi Indonesia (§3.2). Dipakai sebagai fallback filter dan
 * pengurutan saat katalog server belum memuat data; server tetap sumber utama
 * nama/tagline template.
 */
export const TEMPLATE_VERTICALS: { template_id: string; vertical: string }[] = [
  { template_id: 'klinik-kesehatan', vertical: 'Klinik & Kesehatan' },
  { template_id: 'hotel-villa', vertical: 'Hotel & Villa' },
  { template_id: 'salon-barbershop', vertical: 'Salon & Barbershop' },
  { template_id: 'restoran-cafe', vertical: 'Restoran & Kafe' },
  { template_id: 'customer-support', vertical: 'Layanan Pelanggan' },
  { template_id: 'sales-lead', vertical: 'Penjualan & Lead' },
  { template_id: 'properti-kpr', vertical: 'Properti & KPR' },
  { template_id: 'bengkel-otomotif', vertical: 'Bengkel & Otomotif' },
  { template_id: 'pendidikan-kursus', vertical: 'Pendidikan & Kursus' },
  { template_id: 'travel-tour', vertical: 'Travel & Tur' },
];

// --------------------------------------------------------------- gaya TTS --
/** Preset gaya bicara (§2.5) — nilai beku, dipakai bila server belum mengirim. */
export const TTS_STYLE_PRESETS: {
  code: string;
  label: string;
  description: string;
}[] = [
  {
    code: 'ramah',
    label: 'Ramah & Santai',
    description: 'Hangat dan tidak terburu-buru. Cocok untuk resepsionis dan layanan pelanggan.',
  },
  {
    code: 'cepat',
    label: 'Cepat & Profesional',
    description: 'Ringkas dan sigap. Cocok untuk jam sibuk dan pertanyaan singkat.',
  },
  {
    code: 'sabar',
    label: 'Sabar & Jelas',
    description: 'Lebih tenang dan tegas. Cocok untuk menjelaskan langkah atau harga.',
  },
];

/** Label & deskripsi profil otak agen (§2.2) — tanpa nama model apa pun. */
export const LLM_PRESET_COPY: Record<string, { label: string; description: string }> = {
  hemat: {
    label: 'Cepat & Hemat',
    description: 'Jawaban cepat dan biaya paling ringan. Cocok untuk sebagian besar bisnis.',
  },
  mendalam: {
    label: 'Penalaran Mendalam',
    description: 'Untuk pertanyaan berlapis dan penanganan keluhan rumit. Biaya lebih tinggi.',
  },
};

export const TURN_STYLE_COPY: { code: string; label: string; description: string }[] = [
  { code: 'santai', label: 'Santai', description: 'Agen menunggu lebih lama sebelum menjawab.' },
  { code: 'normal', label: 'Normal', description: 'Seimbang untuk sebagian besar percakapan.' },
  { code: 'sigap', label: 'Sigap', description: 'Agen menjawab lebih cepat; cocok untuk penelepon yang to the point.' },
];

export const QUEUE_HOLD_AUDIO_COPY: { code: string; label: string }[] = [
  { code: 'none', label: 'Tanpa musik tunggu' },
  { code: 'default', label: 'Musik tunggu bawaan' },
  { code: 'custom', label: 'Musik tunggu milik sendiri' },
];

// ------------------------------------------------------------ aksi & tools --
/** Katalog aksi terkelola (§3.5) — fallback bila katalog server belum termuat. */
export const MANAGED_TOOL_COPY: Record<
  string,
  { label: string; description: string; requires_plan: PlanCode }
> = {
  handoff: {
    label: 'Alihkan ke staf',
    description: 'Teruskan panggilan ke staf saat pelanggan minta bicara dengan orang.',
    requires_plan: 'starter',
  },
  note: {
    label: 'Catat pesan',
    description: 'Simpan pesan pelanggan menjadi permintaan agar staf bisa menindaklanjuti.',
    requires_plan: 'starter',
  },
  booking: {
    label: 'VoiceNow Booking',
    description: 'Periksa jadwal dan buat reservasi setelah pelanggan menyetujui rincian. Staf menangani permintaan yang perlu ditinjau.',
    requires_plan: 'pro',
  },
  notify: {
    label: 'Notifikasi lead ke staf',
    description: 'Kirim ringkasan lead ke WhatsApp atau email staf setelah panggilan.',
    requires_plan: 'pro',
  },
  webhook: {
    label: 'Konektor CRM & webhook',
    description: 'Kirim data terstruktur ke sistem bisnis Anda lewat alamat HTTPS yang aman.',
    requires_plan: 'business',
  },
};

// ------------------------------------------------------- evaluasi & data --
/** Preset data yang biasa diminta agen; `key` dipakai sebagai kunci data. */
export const DATA_FIELD_PRESETS: {
  key: string;
  label: string;
  type: 'string' | 'number' | 'date' | 'choice';
  description: string;
}[] = [
  { key: 'nama', label: 'Nama', type: 'string', description: 'Nama pemanggil.' },
  { key: 'no_hp', label: 'No HP', type: 'string', description: 'Nomor yang bisa dihubungi staf.' },
  { key: 'kebutuhan', label: 'Kebutuhan', type: 'string', description: 'Apa yang dibutuhkan pelanggan.' },
  { key: 'tanggal', label: 'Tanggal', type: 'date', description: 'Tanggal yang diminta pelanggan.' },
  { key: 'keluhan', label: 'Keluhan', type: 'string', description: 'Masalah yang disampaikan pelanggan.' },
  { key: 'budget', label: 'Budget', type: 'number', description: 'Perkiraan anggaran yang disebut pelanggan.' },
];

/** Batas beku CONTRACTS.md §2.1 — dipakai form evaluasi. */
export const EVALUATION_MAX_CRITERIA = 8;

/** Preset pertanyaan evaluasi (§2.6) — bahasa bisnis, bukan istilah teknis. */
export const EVALUATION_CRITERIA_PRESETS: {
  criterion_id: string;
  name: string;
  description: string;
  pass_condition: string;
}[] = [
  {
    criterion_id: 'sapaan',
    name: 'Sapaan profesional?',
    description: 'Agen menyapa dengan nama bisnis dan bahasa yang sopan.',
    pass_condition: 'Sapaan menyebut bisnis dan tidak terburu-buru.',
  },
  {
    criterion_id: 'kebutuhan',
    name: 'Kebutuhan pelanggan tergali?',
    description: 'Agen menanyakan kebutuhan sebelum menawarkan solusi.',
    pass_condition: 'Kebutuhan utama disebut atau ditanyakan.',
  },
  {
    criterion_id: 'akurasi',
    name: 'Jawaban sesuai pengetahuan?',
    description: 'Agen tidak mengarang jam, harga, atau ketersediaan.',
    pass_condition: 'Semua fakta cocok dengan Pengetahuan.',
  },
  {
    criterion_id: 'keluhan',
    name: 'Keluhan ditangani tenang?',
    description: 'Agen mengakui masalah dan menawarkan langkah berikutnya.',
    pass_condition: 'Keluhan diakui dan diteruskan bila perlu.',
  },
  {
    criterion_id: 'penutup',
    name: 'Penutup jelas?',
    description: 'Agen merangkum hasil dan menyebut langkah berikutnya.',
    pass_condition: 'Ringkasan atau langkah berikutnya disebut.',
  },
];

/** Teks bantuan kunci akses — dipakai form konektor tanpa menyebut istilah teknis. */
export const ACCESS_KEY_HELP =
  'Kunci akses hanya dikirim sekali saat disimpan dan tidak pernah ditampilkan lagi.';

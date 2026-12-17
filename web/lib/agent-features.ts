/**
 * Pure Agent Studio constants and labels for the self-hosted OSS build.
 * No React, no fetch, no state. The build sells no plans or credits, so no
 * commercial feature matrix or plan metadata lives here.
 */

// ---------------------------------------------------------------- tab studio --
// Urutan beku CONTRACTS.md §5.1. `agents-tabs.tsx` membaca daftar ini supaya
// label dan urutan hanya hidup di satu tempat.

export type AgentStudioTab = { href: string; label: string; match: string[] };

// OPS-24 — sembilan tab konsisten, urut kerja: pilih template, tentukan
// identitas, susun alur, atur suara/antrean, pasang pagar, sambungkan alat,
// isi pengetahuan, evaluasi, lalu uji. Label sentence case; tidak ada tab
// yang hanya ada di satu halaman. `/agents/aksi` dialihkan ke `/agents/tools`
// sehingga tidak lagi menjadi tab terpisah.
export const AGENT_STUDIO_TABS: AgentStudioTab[] = [
  { href: '/agents/galeri', label: 'Templates', match: ['/agents/galeri'] },
  { href: '/agents/config', label: 'Identity & greeting', match: ['/agents/config'] },
  { href: '/agents/alur', label: 'Flow & SOP', match: ['/agents/alur'] },
  { href: '/agents/suara', label: 'Voice & queue', match: ['/agents/suara'] },
  { href: '/agents/pengaman', label: 'Guardrails', match: ['/agents/pengaman'] },
  { href: '/agents/tools', label: 'Tools', match: ['/agents/tools', '/agents/aksi'] },
  { href: '/agents/pengetahuan', label: 'Knowledge Base', match: ['/agents/pengetahuan', '/knowledge'] },
  { href: '/agents/evaluasi', label: 'Evaluation & topics', match: ['/agents/evaluasi'] },
  { href: '/agents/uji', label: 'Test agent', match: ['/agents/uji'] },
];

// ------------------------------------------------------------- status uji --
// Honest labels for `POST /api/agents/tests/run`.

export type TestStatus = 'lulus' | 'perlu_perbaikan' | 'gagal' | 'menunggu';

export type TestStatusMeta = {
  label: string;
  /** Nada badge: sukses, perlu dilihat, gagal, atau belum dijalankan. */
  tone: 'success' | 'warning' | 'danger' | 'neutral';
  hint: string;
};

export const TEST_STATUS_LABELS: Record<TestStatus, TestStatusMeta> = {
  lulus: {
    label: 'Passed',
    tone: 'success',
    hint: 'The scenario matched the expected behavior.',
  },
  perlu_perbaikan: {
    label: 'Needs review',
    tone: 'warning',
    hint: 'Review the flow and knowledge sources.',
  },
  gagal: {
    label: 'Failed',
    tone: 'danger',
    hint: 'The scenario did not match the expected behavior.',
  },
  menunggu: {
    label: 'Pending',
    tone: 'neutral',
    hint: 'Run the simulation to see a result.',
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
  { template_id: 'klinik-kesehatan', vertical: 'Healthcare & Clinics' },
  { template_id: 'hotel-villa', vertical: 'Hotels & Villas' },
  { template_id: 'salon-barbershop', vertical: 'Salons & Barbershops' },
  { template_id: 'restoran-cafe', vertical: 'Restaurants & Cafés' },
  { template_id: 'customer-support', vertical: 'Customer Support' },
  { template_id: 'sales-lead', vertical: 'Sales & Lead Qualification' },
  { template_id: 'properti-kpr', vertical: 'Real Estate & Mortgages' },
  { template_id: 'bengkel-otomotif', vertical: 'Automotive Repair' },
  { template_id: 'pendidikan-kursus', vertical: 'Education & Courses' },
  { template_id: 'travel-tour', vertical: 'Travel & Tours' },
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
    label: 'Warm & relaxed',
    description: 'A warm, unhurried style for reception and support.',
  },
  {
    code: 'cepat',
    label: 'Quick & professional',
    description: 'Brief, direct replies for busy periods and simple questions.',
  },
  {
    code: 'sabar',
    label: 'Patient & clear',
    description: 'A steady, clear style for explaining steps or prices.',
  },
];

/** Label & deskripsi profil otak agen (§2.2) — tanpa nama model apa pun. */
export const LLM_PRESET_COPY: Record<string, { label: string; description: string }> = {
  hemat: {
    label: 'Fast & efficient',
    description: 'Quick replies to common questions.',
  },
  mendalam: {
    label: 'Deep reasoning',
    description: 'For complex questions and complaints.',
  },
};

export const TURN_STYLE_COPY: { code: string; label: string; description: string }[] = [
  { code: 'santai', label: 'Relaxed', description: 'Wait longer before replying.' },
  { code: 'normal', label: 'Normal', description: 'Balanced timing for most conversations.' },
  { code: 'sigap', label: 'Quick', description: 'Reply sooner when brief exchanges are expected.' },
];

export const QUEUE_HOLD_AUDIO_COPY: { code: string; label: string }[] = [
  { code: 'none', label: 'No hold audio' },
  { code: 'default', label: 'Default hold audio' },
  { code: 'custom', label: 'Custom hold audio' },
];

// ------------------------------------------------------------ aksi & tools --
/** Katalog aksi terkelola (§3.5) — fallback bila katalog server belum termuat. */
export const MANAGED_TOOL_COPY: Record<
  string,
  { label: string; description: string }
> = {
  handoff: {
    label: 'Alihkan ke staf',
    description: 'Teruskan panggilan ke staf saat pelanggan minta bicara dengan orang.',
  },
  note: {
    label: 'Catat pesan',
    description: 'Simpan pesan pelanggan menjadi permintaan agar staf bisa menindaklanjuti.',
  },
  booking: {
    label: 'VoiceNow Booking',
    description: 'Periksa jadwal dan buat reservasi setelah pelanggan menyetujui rincian. Staf menangani permintaan yang perlu ditinjau.',
  },
  notify: {
    label: 'Notifikasi lead ke staf',
    description: 'Kirim ringkasan lead ke WhatsApp atau email staf setelah panggilan.',
  },
  webhook: {
    label: 'Konektor CRM & webhook',
    description: 'Kirim data terstruktur ke sistem bisnis Anda lewat alamat HTTPS yang aman.',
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
  { key: 'nama', label: 'Name', type: 'string', description: 'Customer name.' },
  { key: 'no_hp', label: 'Phone number', type: 'string', description: 'Number staff can use for follow-up.' },
  { key: 'kebutuhan', label: 'Request', type: 'string', description: 'What the customer needs.' },
  { key: 'tanggal', label: 'Date', type: 'date', description: 'Date requested by the customer.' },
  { key: 'keluhan', label: 'Issue', type: 'string', description: 'Issue reported by the customer.' },
  { key: 'budget', label: 'Budget', type: 'number', description: 'Approximate budget given by the customer.' },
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
    name: 'Professional greeting?',
    description: 'The agent greets the customer politely and names the business.',
    pass_condition: 'The greeting names the business and feels unhurried.',
  },
  {
    criterion_id: 'kebutuhan',
    name: 'Understood the customer’s request?',
    description: 'The agent asks what the customer needs before offering a solution.',
    pass_condition: 'The main request is identified or clarified.',
  },
  {
    criterion_id: 'akurasi',
    name: 'Answer supported by the knowledge base?',
    description: 'The agent uses verified hours, prices, and availability.',
    pass_condition: 'All facts match the knowledge base.',
  },
  {
    criterion_id: 'keluhan',
    name: 'Handled the complaint calmly?',
    description: 'The agent acknowledges the issue and offers a next step.',
    pass_condition: 'The issue is acknowledged and handed off if needed.',
  },
  {
    criterion_id: 'penutup',
    name: 'Clear closing?',
    description: 'The agent summarizes the outcome and explains the next step.',
    pass_condition: 'The agent shares a summary or a next step.',
  },
];

/** Access-key help text used by the connector form. */
export const ACCESS_KEY_HELP =
  'The access key is sent once when saved and is never shown again.';

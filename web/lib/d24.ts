/**
 * D-24 — katalog komersial kredit terpadu (keputusan 28 November 2026).
 *
 * Satu-satunya sumber angka D-24 di `web/**`. Nilai di sini WAJIB sama persis dengan
 * `docs/11-commercial-plan.md`; jangan menambah atau membulatkan angka baru di sini
 * tanpa memperbarui dokumen itu lebih dulu. Semua penyajian ke pengguna memakai
 * bahasa manusia — "hingga X menit telepon atau Y balasan chat AI, bebas campur" —
 * bukan angka kredit mentah (docs/11 §Sistem kredit terpadu).
 *
 * Tidak ada dependency, tidak menyimpan state, aman dipakai server maupun klien.
 */

/** 1 menit telepon AI = 20 kredit (`ceil(detik/3)`, min 1 untuk panggilan terangkat). */
export const CREDITS_PER_MINUTE = 20;
/** 1 balasan chat AI = 1 kredit. */
export const CREDITS_PER_REPLY = 1;

export type PlanCodeD24 = 'starter' | 'pro' | 'business';

export type PlanD24 = {
  code: PlanCodeD24;
  /** Harga bulanan normal, Rupiah. */
  monthly: number;
  /** Harga tahunan normal (bayar 10 bulan untuk 12 siklus), Rupiah. */
  annual: number;
  /** Kredit per siklus kuota 30 hari. */
  credits: number;
  /** Nomor/channel yang bisa dihubungkan. */
  channels: number;
  /** Dokumen/URL knowledge base. `null` = "lanjutan" (tanpa batas angka publik). */
  kbLimit: number | null;
  /** Panggilan serentak. */
  concurrency: number;
  /** `FOUNDING -50%` hanya Pro & Bisnis (aturan non-stacking). */
  founding: boolean;
  features: {
    inbox: boolean;
    booking: boolean;
    multiBranch: boolean;
    dataCollection: boolean;
    voiceCloning: boolean;
    webhookApiCrm: boolean;
    analytics: boolean;
    workflowTemplate: boolean;
    ticketEscalation: boolean;
  };
};

/** Pro & Bisnis. Starter TIDAK PERNAH mendapat `FOUNDING`. */
export const PLANS_D24: Record<PlanCodeD24, PlanD24> = {
  starter: {
    code: 'starter',
    monthly: 399_000,
    annual: 3_990_000,
    credits: 1_500,
    channels: 1,
    kbLimit: 5,
    concurrency: 2,
    founding: false,
    features: {
      inbox: true,
      booking: false,
      multiBranch: false,
      dataCollection: false,
      voiceCloning: false,
      webhookApiCrm: false,
      analytics: false,
      workflowTemplate: false,
      ticketEscalation: true,
    },
  },
  pro: {
    code: 'pro',
    monthly: 999_000,
    annual: 9_990_000,
    credits: 5_500,
    channels: 2,
    kbLimit: 20,
    concurrency: 3,
    founding: true,
    features: {
      inbox: true,
      booking: true,
      multiBranch: false,
      dataCollection: true,
      voiceCloning: false,
      webhookApiCrm: false,
      analytics: true,
      workflowTemplate: true,
      ticketEscalation: true,
    },
  },
  business: {
    code: 'business',
    monthly: 2_999_000,
    annual: 29_990_000,
    credits: 20_000,
    channels: 5,
    kbLimit: null,
    concurrency: 5,
    founding: true,
    features: {
      inbox: true,
      booking: true,
      multiBranch: true,
      dataCollection: true,
      voiceCloning: true,
      webhookApiCrm: true,
      analytics: true,
      workflowTemplate: true,
      ticketEscalation: true,
    },
  },
};

/** Urutan tampil: Starter → Pro (hero) → Bisnis. Enterprise hanya "hubungi tim". */
export const PLAN_ORDER_D24: PlanCodeD24[] = ['starter', 'pro', 'business'];

/** Trial one-time: 300 kredit, 7 hari, 1× per nomor WhatsApp. */
export const TRIAL_D24 = { credits: 300, days: 7 } as const;

/**
 * `FOUNDING -50%` non-stacking: potongan 50% dihitung dari **12× harga bulanan**
 * untuk siklus tahunan (bukan dari harga promo tahunan), hanya pembayaran pertama.
 */
export const FOUNDING_D24 = {
  code: 'FOUNDING',
  percentOff: 50,
  slots: 10,
  plans: ['pro', 'business'] as PlanCodeD24[],
  /** Pembayaran pertama, bulanan. */
  firstMonthly: { pro: 499_500, business: 1_499_500 } as Record<PlanCodeD24, number>,
  /** Pembayaran pertama, tahunan non-stacking (`50% × 12 × bulanan`). */
  firstAnnual: { pro: 5_994_000, business: 17_994_000 } as Record<PlanCodeD24, number>,
} as const;

/** Top-up anti-kanibal: berlaku 90 hari, tanpa `FOUNDING`. */
export type TopupD24 = { code: 's' | 'm' | 'l'; price: number; credits: number };

export const TOPUPS_D24: TopupD24[] = [
  { code: 's', price: 150_000, credits: 800 },
  { code: 'm', price: 500_000, credits: 3_000 },
  { code: 'l', price: 1_000_000, credits: 6_500 },
];

/** Masa berlaku kredit top-up (hari). */
export const TOPUP_VALIDITY_DAYS = 90;

/**
 * Klaim hemat hero: 3 shift × UMK Badung 2026 − Pro bulanan.
 * 3 × Rp3.791.002 − Rp999.000 = Rp10.374.006 → ditampilkan "hemat Rp10,3 juta/bulan".
 */
export const HERO_SAVING_D24 = {
  shifts: 3,
  umkBadung2026: 3_791_002,
  proMonthly: PLANS_D24.pro.monthly,
  exact: 3 * 3_791_002 - 999_000,
  display: 'Rp10,3 juta',
} as const;

/** Batas AI saat kredit habis: `ai_paused_quota` (hard-stop AI + Human Inbox fallback). */
export const AI_PAUSED_QUOTA = 'ai_paused_quota';

/** Ambang peringatan pemakaian kredit (persen). */
export const CREDIT_ALERT_THRESHOLDS = [80, 100] as const;

/** Menit telepon setara untuk sejumlah kredit (dibulatkan ke bawah). */
export function creditsToMinutes(credits: number): number {
  if (!Number.isFinite(credits) || credits <= 0) return 0;
  return Math.floor(credits / CREDITS_PER_MINUTE);
}

/** Balasan chat setara untuk sejumlah kredit. */
export function creditsToReplies(credits: number): number {
  if (!Number.isFinite(credits) || credits <= 0) return 0;
  return Math.floor(credits / CREDITS_PER_REPLY);
}

/** Kredit per siklus untuk kode paket; `null` bila kode tidak dikenal (mis. `trial`). */
export function planCredits(code: string | null | undefined): number | null {
  if (!code) return null;
  if (code === 'trial') return TRIAL_D24.credits;
  const plan = PLANS_D24[code as PlanCodeD24];
  return plan ? plan.credits : null;
}

/** Batas KB per paket; `null` = "lanjutan"/tak terbatas angka publik. */
export function planKbLimit(code: string | null | undefined): number | null {
  if (!code) return null;
  return PLANS_D24[code as PlanCodeD24]?.kbLimit ?? null;
}

/** Panggilan serentak per paket (0 = tidak diketahui). */
export function planConcurrency(code: string | null | undefined): number {
  if (!code) return 0;
  return PLANS_D24[code as PlanCodeD24]?.concurrency ?? 0;
}

/** Fitur bergerbang: booking Pro+, data collection Pro+, voice cloning Bisnis. */
export function planHas(code: string | null | undefined, feature: keyof PlanD24['features']): boolean {
  if (!code) return false;
  return PLANS_D24[code as PlanCodeD24]?.features[feature] === true;
}

/**
 * Paket minimum untuk sebuah fitur bergerbang — dipakai kalimat upsell
 * ("tersedia di Pro ke atas"), bukan hardcode di komponen.
 */
export function minimumPlanFor(feature: keyof PlanD24['features']): PlanCodeD24 {
  const order: PlanCodeD24[] = ['starter', 'pro', 'business'];
  return order.find((code) => PLANS_D24[code].features[feature]) ?? 'business';
}

/**
 * Kredit siklus untuk paket dari respons server `/api/billing/plans` (D-15 masih
 * mengirim `minutes_quota`). D-24: kredit = menit × 20, jadi turunan ini eksak —
 * bukan angka karangan.
 */
export function creditsFromPlan(row: { code?: string | null; minutes_quota?: number | null; credits_per_cycle?: number | null }): number | null {
  if (typeof row.credits_per_cycle === 'number' && Number.isFinite(row.credits_per_cycle)) return row.credits_per_cycle;
  if (typeof row.minutes_quota === 'number' && Number.isFinite(row.minutes_quota) && row.minutes_quota > 0) {
    return row.minutes_quota * CREDITS_PER_MINUTE;
  }
  return planCredits(row.code);
}

/** Rupiah tanpa desimal, format Indonesia. */
export function rupiah(n: number): string {
  return 'Rp ' + Math.round(n).toLocaleString('id-ID');
}

/** Klaim hemat per bulan dalam rupiah (angka display) — selalu dari katalog. */
export function heroSavingPerMonth(): number {
  return HERO_SAVING_D24.exact;
}

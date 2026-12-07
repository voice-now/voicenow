/**
 * Klien status kredit D-24 (`GET /api/billing/credits`).
 *
 * Endpoint ini ditulis paralel oleh pemilik billing; klien harus jujur untuk setiap
 * keadaan: 4xx/5xx/503/timeout bukan crash dan bukan angka karangan. Semua field
 * opsional karena kontraknya belum final — turunan yang hilang dihitung dari angka
 * yang ada, dan bila tidak ada angka sama sekali hasilnya `null` (UI menampilkan
 * "belum dapat dimuat", bukan 0 kredit palsu).
 *
 * Tidak pernah menampilkan kredit mentah ke pengguna sebagai satu-satunya angka:
 * komponen meter memakai `usagePhrase()` untuk bahasa manusia (docs/11 §Kredit).
 */

import { apiFetch, ApiError } from './api';
import { CREDITS_PER_MINUTE, creditsToMinutes, creditsToReplies, planCredits, planConcurrency } from './d24';

/** Bentuk respons yang diharapkan dari `GET /api/billing/credits`. Semua opsional. */
export type CreditsResponse = {
  plan_code?: string | null;
  tenant_status?: string | null;
  /** Kredit paket untuk siklus kuota berjalan. */
  credits_allocated?: number | null;
  /** Kredit yang sudah terpakai pada siklus berjalan. */
  credits_used?: number | null;
  /** Sisa kredit (paket + top-up) bila server menghitungnya sendiri. */
  credits_remaining?: number | null;
  /** Sisa kredit top-up (opsional, terpisah dari paket). */
  topup_credits_remaining?: number | null;
  used_percent?: number | null;
  cycle_start?: string | null;
  cycle_end?: string | null;
  /** True bila AI dihentikan karena kredit habis (hard-stop + Human Inbox fallback). */
  ai_paused_quota?: boolean | null;
  /** Peringatan terakhir yang sudah dikirim server (80/100). */
  alert_level?: number | string | null;
  concurrency?: { active?: number | null; cap?: number | null } | null;
};

export type Credits = {
  planCode: string;
  allocated: number;
  used: number;
  remaining: number;
  topupRemaining: number;
  usedPercent: number;
  /** Menit telepon setara dari sisa kredit. */
  minutesLeft: number;
  /** Balasan chat setara dari sisa kredit. */
  repliesLeft: number;
  cycleStart: string | null;
  cycleEnd: string | null;
  /** `ai_paused_quota` — AI berhenti, pesan masuk tetap ke Inbox untuk dibalas staf. */
  paused: boolean;
  alertLevel: 80 | 100 | null;
  concurrency: { active: number | null; cap: number | null };
};

function num(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function clampPercent(value: number): number {
  return Math.min(100, Math.max(0, Math.round(value)));
}

/**
 * Normalisasi respons server. `null` = server tidak mengirim angka kredit apa pun,
 * sehingga UI tidak boleh mengarang saldo.
 */
export function normalizeCredits(raw: CreditsResponse | null | undefined): Credits | null {
  if (!raw || typeof raw !== 'object') return null;
  const planCode = typeof raw.plan_code === 'string' ? raw.plan_code : '';
  const allocated = num(raw.credits_allocated) ?? planCredits(planCode) ?? 0;
  const used = num(raw.credits_used) ?? 0;
  const serverRemaining = num(raw.credits_remaining);
  const remaining = serverRemaining ?? Math.max(0, allocated - used);
  if (serverRemaining == null && allocated <= 0 && used <= 0) return null;
  const topupRemaining = num(raw.topup_credits_remaining) ?? 0;
  const percent = num(raw.used_percent) ?? (allocated > 0 ? (used / allocated) * 100 : 0);
  const alertRaw = num(raw.alert_level) ?? (typeof raw.alert_level === 'string' ? Number(raw.alert_level) : NaN);
  const alertLevel = alertRaw >= 100 ? 100 : alertRaw >= 80 ? 80 : null;
  const cap = num(raw.concurrency?.cap) ?? (planConcurrency(planCode) || null);
  return {
    planCode,
    allocated,
    used,
    remaining,
    topupRemaining,
    usedPercent: clampPercent(percent),
    minutesLeft: creditsToMinutes(remaining),
    repliesLeft: creditsToReplies(remaining),
    cycleStart: raw.cycle_start ?? null,
    cycleEnd: raw.cycle_end ?? null,
    paused: raw.ai_paused_quota === true || (allocated > 0 && remaining <= 0),
    alertLevel: raw.ai_paused_quota === true ? 100 : alertLevel,
    concurrency: { active: num(raw.concurrency?.active), cap },
  };
}

/** Alasan kegagalan yang bisa dibedakan UI: demo belum dikonfigurasi vs galat biasa. */
export type CreditsFailure = 'unconfigured' | 'auth' | 'network' | 'error';

export function creditsFailure(error: unknown): CreditsFailure {
  if (error instanceof ApiError) {
    if (error.status === 503) return 'unconfigured';
    if (error.status === 401 || error.status === 403) return 'auth';
    if (error.status === 0) return 'network';
    return 'error';
  }
  return 'error';
}

/** `GET /api/billing/credits[?tenant_id=…]` — token dari sesi Supabase (lewat apiFetch). */
export async function fetchCredits(tenantId?: string): Promise<Credits | null> {
  const raw = await apiFetch<CreditsResponse>('/api/billing/credits', {
    params: tenantId ? { tenant_id: tenantId } : undefined,
  });
  return normalizeCredits(raw);
}

/** Kalimat manusia untuk sejumlah kredit; satu tempat agar semua layar konsisten. */
export function usagePhrase(credits: number, locale: 'id' | 'en', tpl: { minutes: string; replies: string }): string {
  const minutes = creditsToMinutes(credits);
  const replies = creditsToReplies(credits);
  return tpl.minutes
    .replace('{minutes}', String(minutes))
    .replace('{replies}', String(replies))
    .replace('{credits}', String(credits))
    .replace('{perMinute}', String(CREDITS_PER_MINUTE));
}

/** Setara menit/balasan tanpa kalimat — untuk komponen yang butuh angka saja. */
export function creditsEquivalents(credits: number): { minutes: number; replies: number } {
  return { minutes: creditsToMinutes(credits), replies: creditsToReplies(credits) };
}

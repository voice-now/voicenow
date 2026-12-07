/**
 * Shared policy-metadata reader (PERSONA-UI-COPY): GET /api/policy via the
 * canonical configured-API contract (buildApiUrl/apiFetch). Single reader:
 * both the react-query hook and the consent write path consume this module.
 *
 * Fail-closed contract (UI-R1):
 * - metadata is VALID only when {terms:v1.9, privacy:v1.7, consent:c1.6,
 *   status:candidate|active, effective_at:null|validUTC} and, when
 *   status=active, effective_at is a non-null valid UTC date.
 * - loading / network error / 401 / 404 / malformed JSON / unknown versions /
 *   malformed date / active-with-null-date => status 'unavailable', NEVER
 *   silent fallback. Callers must show retry and BLOCK consent INSERT/publish.
 * - the pinned contract default may be DISPLAYED as a draft only (clearly
 *   labeled unavailable/candidate) and must never be stored as accepted.
 */

import { ApiError, buildApiUrl } from './api';

export type PolicyMetadata = {
  terms_version: string;
  privacy_version: string;
  consent_version: string;
  status: 'candidate' | 'active';
  /** null until explicit protected runtime activation; never invented. */
  effective_at: string | null;
};

export type PolicySource = 'api' | 'fallback';

export type PolicyResult = {
  policy: PolicyMetadata;
  source: PolicySource;
  /** URL that answered (evidence that the configured contract was used). */
  url?: string;
};

/** Immutable snapshot the user actually saw and acknowledged (UI-R1). The
 *  consent write path must record THESE versions, never a refetched copy. */
export type AcknowledgedSnapshot = {
  policy: PolicyMetadata;
  acknowledgedAt: string;
};

export const POLICY_DEFAULT: PolicyMetadata = {
  terms_version: 'v1.9',
  privacy_version: 'v1.7',
  consent_version: 'c1.6',
  status: 'candidate',
  effective_at: null,
};

// Hanya tuple yang DIRENDER bundle ini: versi yang dicatat di consents harus
// sama dengan teks yang tampil. API/bundle beda versi saat deploy = unavailable
// (consent diblokir, retry) — bukan mencatat versi yang tidak dilihat user.
const KNOWN = {
  terms_version: new Set([POLICY_DEFAULT.terms_version]),
  privacy_version: new Set([POLICY_DEFAULT.privacy_version]),
  consent_version: new Set([POLICY_DEFAULT.consent_version]),
};

function isValidUtcDate(s: string): boolean {
  // Accept actual contract UTC forms: trailing Z or +00:00 (incl. fractional
  // seconds), then verify REAL calendar validity via round-trip (rejects
  // normalized invalid dates like 2026-02-30, non-UTC offsets, bad shapes).
  // Number the parts by position: YYYY-MM-DDTHH:MM:SS(.frac)?(Z|+00:00).
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|\+00:00)$/.exec(s);
  if (!m) return false;
  const [, ys, mos, ds, hs, mis, ss, frac] = m;
  const y = Number(ys);
  const mo = Number(mos);
  const d = Number(ds);
  const h = Number(hs);
  const mi = Number(mis);
  const sec = Number(ss);
  if (mo < 1 || mo > 12 || d < 1 || d > 31 || h > 23 || mi > 59 || sec > 60) return false;
  // Calendar check: rebuild in UTC and compare every field back.
  // UIF03-FRACTION: Python serialises microseconds (e.g. .999999); rounding
  // to ms can yield 1000 and roll the second, so truncate instead — the
  // contract keeps millisecond-or-finer precision, never invented ms.
  const ms = frac ? Math.floor(Number(`0.${frac}`) * 1000) : 0;
  const t = Date.UTC(y, mo - 1, d, h, mi, sec, ms);
  const dt = new Date(t);
  if (
    dt.getUTCFullYear() !== y ||
    dt.getUTCMonth() !== mo - 1 ||
    dt.getUTCDate() !== d ||
    dt.getUTCHours() !== h ||
    dt.getUTCMinutes() !== mi ||
    dt.getUTCSeconds() !== sec
  ) return false;
  // Fractional precision: UTC ms must round-trip exactly.
  if (dt.getUTCMilliseconds() !== ms) return false;
  return true;
}

/** Strict contract check. Unknown versions, malformed dates, and
 *  active-with-null-date are rejected (UI-R1). */
export function isPolicyMetadata(v: unknown): v is PolicyMetadata {
  if (typeof v !== 'object' || v === null) return false;
  const o = v as Record<string, unknown>;
  if (typeof o.terms_version !== 'string' || !KNOWN.terms_version.has(o.terms_version)) return false;
  if (typeof o.privacy_version !== 'string' || !KNOWN.privacy_version.has(o.privacy_version)) return false;
  if (typeof o.consent_version !== 'string' || !KNOWN.consent_version.has(o.consent_version)) return false;
  if (o.status !== 'candidate' && o.status !== 'active') return false;
  if (o.effective_at === null) return o.status === 'candidate';
  if (typeof o.effective_at !== 'string' || !isValidUtcDate(o.effective_at)) return false;
  return true;
}

export type PolicyFailure =
  | { kind: 'network'; detail: string }
  | { kind: 'http'; status: number; detail: string }
  | { kind: 'malformed'; detail: string };

export type PolicyRead =
  | { ok: true; result: PolicyResult }
  | { ok: false; failure: PolicyFailure };

export function policyFailureMessage(f: PolicyFailure, lang: 'id' | 'en' = 'id'): string {
  if (lang === 'en') {
    if (f.kind === 'http' && f.status === 401) return 'Policy metadata needs sign-in (401). Retry after signing in.';
    if (f.kind === 'http' && f.status === 404) return 'Policy metadata not found (404). Retry — consent stays blocked.';
    if (f.kind === 'http') return `Policy metadata unavailable (HTTP ${f.status}). Retry — consent stays blocked.`;
    if (f.kind === 'malformed') return 'Policy metadata is invalid. Retry — consent stays blocked.';
    return 'Policy metadata unreachable. Retry — consent stays blocked.';
  }
  if (f.kind === 'http' && f.status === 401) return 'Metadata kebijakan perlu masuk (401). Coba lagi setelah masuk.';
  if (f.kind === 'http' && f.status === 404) return 'Metadata kebijakan tidak ditemukan (404). Coba lagi — persetujuan tetap diblokir.';
  if (f.kind === 'http') return `Metadata kebijakan tidak tersedia (HTTP ${f.status}). Coba lagi — persetujuan tetap diblokir.`;
  if (f.kind === 'malformed') return 'Metadata kebijakan tidak valid. Coba lagi — persetujuan tetap diblokir.';
  return 'Metadata kebijakan tidak terjangkau. Coba lagi — persetujuan tetap diblokir.';
}

/** Canonical reader: the configured buildApiUrl origin ONLY. A network error
 *  or non-OK status fails closed (callers show retry and block consent) —
 *  never a second-origin attempt. */
export async function readPolicy(): Promise<PolicyRead> {
  const url = buildApiUrl('/api/policy');
  let res: Response;
  try {
    res = await fetch(url, { cache: 'no-store' });
  } catch (e) {
    return { ok: false, failure: { kind: 'network', detail: `${url}: ${e instanceof Error ? e.message : String(e)}` } };
  }
  if (!res.ok) {
    let detail = '';
    try {
      detail = (await res.text()).slice(0, 300);
    } catch {}
    return { ok: false, failure: { kind: 'http', status: res.status, detail } };
  }
  let body: unknown;
  try {
    body = await res.json();
  } catch (e) {
    return { ok: false, failure: { kind: 'malformed', detail: e instanceof Error ? e.message : String(e) } };
  }
  if (typeof body !== 'object' || body === null || Array.isArray(body)) {
    return { ok: false, failure: { kind: 'malformed', detail: 'policy body must be an object' } };
  }
  const inner = (body as { policy?: unknown }).policy ?? body;
  if (Array.isArray(inner) || !isPolicyMetadata(inner)) {
    return { ok: false, failure: { kind: 'malformed', detail: 'unknown version or invalid effective_at' } };
  }
  return { ok: true, result: { policy: inner, source: 'api', url } };
}

/** Legacy-compatible fetch used by read-only UI: valid API metadata, else the
 *  pinned draft default labeled 'fallback' for DISPLAY ONLY (never stored). */
export async function fetchPolicy(): Promise<PolicyResult> {
  const read = await readPolicy();
  if (read.ok) return read.result;
  return { policy: POLICY_DEFAULT, source: 'fallback' };
}

export function policyUsedUrl(): string {
  return buildApiUrl('/api/policy');
}

export function voidApiError(_e: unknown): void {
  if (_e instanceof ApiError) return;
}

export function policyStatusLabel(p: PolicyMetadata, lang: 'id' | 'en' = 'id'): string {
  if (p.status === 'active' && p.effective_at) {
    return lang === 'en' ? `Effective ${p.effective_at}` : `Berlaku sejak ${p.effective_at}`;
  }
  return lang === 'en' ? 'Release candidate' : 'Kandidat rilis';
}

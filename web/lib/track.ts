'use client';

/**
 * B-TRACKWEB — util tracking anonim untuk situs marketing & demo voice.
 *
 * Tanpa PII, tanpa cookie identitas: hanya session key acak (UUID) yang hidup
 * di sessionStorage ('vn_anon_sid', fallback localStorage bila sessionStorage
 * terblokir) dan dirotasi per sesi browser. Semua pengiriman senyap —
 * kegagalan tracking tidak boleh pernah mengganggu atau mencemari console
 * pengguna. Backend: POST /api/track/pageview & /api/track/event (fail-open
 * 204, device class & IP di-resolve server).
 */

import { getApiBase } from './env';
import { trackLanding } from './analytics';
import type { DemoContext } from './demo-context';

import { observeLanding, observeMode, type OutreachDemo, type OutreachVisit } from './outreach-visit';

const SESSION_KEY_STORAGE = 'vn_anon_sid';
const UTM_STORAGE = 'vn_anon_utm';
const UTM_KEYS = ['utm_source', 'utm_medium', 'utm_campaign'] as const;

export type UtmFields = Partial<Record<(typeof UTM_KEYS)[number], string>>;

export type DemoTrackEvent = 'demo_call_started' | 'demo_call_ended';

// Fallback terakhir bila sessionStorage & localStorage sama-sama terblokir
// (mis. mode privat ketat): key hidup hanya selama modul termuat.
let memoryKey: string | null = null;

/** UUID bila tersedia; fallback acak berbasis Math.random. */
function newSessionKey(): string {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return crypto.randomUUID();
    }
  } catch {}
  return `anon-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

/** Ambil Storage dengan probe baca — beberapa setup privacy melempar saat akses. */
function safeStorage(kind: 'session' | 'local'): Storage | null {
  try {
    const s = kind === 'session' ? window.sessionStorage : window.localStorage;
    s.getItem(SESSION_KEY_STORAGE);
    return s;
  } catch {
    return null;
  }
}

/**
 * Key anonim per sesi browser. Prioritas sessionStorage ('vn_anon_sid');
 * localStorage hanya dipakai bila sessionStorage terblokir. Bila keduanya
 * terblokir, fallback ke variabel modul (hilang saat reload — tetap anonim).
 */
export function getOrCreateSessionKey(): string {
  if (typeof window === 'undefined') return '';
  const primary = safeStorage('session');
  if (primary) {
    try {
      const existing = primary.getItem(SESSION_KEY_STORAGE);
      if (existing) return existing;
    } catch {}
    const key = newSessionKey();
    try {
      primary.setItem(SESSION_KEY_STORAGE, key);
      return key;
    } catch {}
  }
  const backup = safeStorage('local');
  if (backup) {
    try {
      const existing = backup.getItem(SESSION_KEY_STORAGE);
      if (existing) return existing;
    } catch {}
    const key = newSessionKey();
    try {
      backup.setItem(SESSION_KEY_STORAGE, key);
      return key;
    } catch {}
  }
  if (!memoryKey) memoryKey = newSessionKey();
  return memoryKey;
}

/** UTM di-capture sekali per sesi (entry) lalu dipersist di sessionStorage. */
function readUtm(): UtmFields {
  if (typeof window === 'undefined') return {};
  try {
    const raw = window.sessionStorage.getItem(UTM_STORAGE);
    if (raw) {
      const saved = JSON.parse(raw) as UtmFields;
      if (saved && typeof saved === 'object') return saved;
    }
  } catch {}
  const parsed: UtmFields = {};
  try {
    const q = new URLSearchParams(window.location.search);
    for (const k of UTM_KEYS) {
      const v = q.get(k)?.trim();
      if (v) parsed[k] = v.slice(0, 80);
    }
  } catch {}
  if (parsed.utm_source || parsed.utm_medium || parsed.utm_campaign) {
    try {
      window.sessionStorage.setItem(UTM_STORAGE, JSON.stringify(parsed));
    } catch {}
  }
  return parsed;
}

/**
 * Kirim JSON senyap: fetch keepalive sebagai jalur utama; sendBeacon sebagai
 * fallback saat halaman sudah hidden (pagehide/unload) agar payload kecil
 * tetap sampai. Tidak pernah melempar, tidak pernah log.
 */
function sendJson(url: string, payload: Record<string, unknown>): void {
  const body = JSON.stringify(payload);
  if (typeof document !== 'undefined' && document.visibilityState === 'hidden') {
    try {
      if (typeof navigator !== 'undefined' && typeof navigator.sendBeacon === 'function') {
        if (navigator.sendBeacon(url, new Blob([body], { type: 'application/json' }))) return;
      }
    } catch {}
  }
  try {
    fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      keepalive: true,
    }).catch(() => {});
  } catch {}
}

/** Pageview anonim: path, referrer host-only (self-referral di-skip), UTM sesi. */
export function trackPageview(): void {
  if (typeof window === 'undefined') return;
  try {
    const path = window.location.pathname;
    if (!path.startsWith('/')) return;
    const payload: Record<string, unknown> = {
      path: path.slice(0, 300),
      session_key: getOrCreateSessionKey(),
    };
    let referrerHost: string | null = null;
    if (document.referrer) {
      try {
        // Kirim URL penuh bila lintas-host; server (unified_server_track_routes)
        // yang meng-host-parse (urlparse → netloc) dan hanya menyimpan host —
        // host-only tercapai di sisi simpanan, bukan di payload.
        const host = new URL(document.referrer).host;
        if (host && host !== window.location.host) {
          payload.referrer = new URL(document.referrer).origin;
          referrerHost = host;
        }
      } catch {}
    }
    Object.assign(payload, readUtm());
    const visit = observeLanding();
    if (visit) Object.assign(payload, { utm_source: 'wa_sales', utm_medium: 'call', utm_campaign: 'outreach', utm_content: visit.token, outreach: visit });
    sendJson(`${getApiBase()}/api/track/pageview`, payload);
    // POSTHOG-01: titik masuk marketing yang sama, sekali per sesi tab.
    trackLanding(path, referrerHost);
  } catch {}
}

/** Event demo anonim — selalu senyap; gagal tracking tak pernah terlihat user. */
export function trackDemoEvent(
  event: DemoTrackEvent,
  payload?: { context?: DemoContext; duration_sec?: number },
): void {
  if (typeof window === 'undefined') return;
  try {
    const body: Record<string, unknown> = {
      event,
      session_key: getOrCreateSessionKey(),
    };
    if (payload?.context) body.context = payload.context;
    if (
      typeof payload?.duration_sec === 'number' &&
      Number.isFinite(payload.duration_sec) &&
      payload.duration_sec > 0
    ) {
      body.duration_sec = Math.round(payload.duration_sec * 10) / 10;
    }
    sendJson(`${getApiBase()}/api/track/event`, body);
  } catch {}
}


function sendAttributedLanding(visit: OutreachVisit): void {
  sendJson(`${getApiBase()}/api/track/pageview`, {
    path: '/', utm_source: 'wa_sales', utm_medium: 'call', utm_campaign: 'outreach',
    utm_content: visit.token, session_key: visit.session_id, outreach: visit, attribution_only: true,
  });
}

/** Called only after a fresh explicit public admission observation. */
export function trackOutreachMode(closed: boolean): void {
  try { const visit = observeMode(closed); if (visit) sendAttributedLanding(visit); } catch {}
}

export function trackOutreachDemo(kind: 'demo_started' | 'demo_failed', attempt?: OutreachDemo | null): void {
  if (!attempt) return;
  sendJson(`${getApiBase()}/api/track/event`, {
    event: kind, outreach: attempt.visit, utm_content: attempt.visit.token,
    session_id: attempt.session_id, occurred_at: new Date().toISOString(),
  });
}

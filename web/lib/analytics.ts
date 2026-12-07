'use client';

/**
 * POSTHOG-01 — analitik produk (PostHog), sisi browser.
 *
 * Hanya event funnel eksplisit + $pageview/$pageleave. Autocapture, replay,
 * survei, feature flag, heatmap, exception dan performance dimatikan di
 * instrumentation-client.ts. Persistensi sessionStorage (tanpa cookie).
 * Atribut per event dibangun di sini dari nilai enum/angka — tidak pernah
 * email, nomor telepon, isi percakapan, atau data pembayaran. URL dipangkas
 * ke origin+path (token reset password/OAuth ada di query/hash). Semua senyap:
 * kegagalan analitik tidak boleh mengganggu alur aplikasi.
 * Kontrak event: docs/14-funnel-and-payment.md#analitik-funnel-posthog.
 */
import type { CaptureResult, PostHog } from 'posthog-js';

export type ClientEvent =
  | 'landing_viewed'
  | 'demo_started'
  | 'demo_ended'
  | 'demo_failed'
  | 'trial_start_clicked'
  | 'signup_completed'
  | 'demo_agent_action'
  // LANDING-V3-T1: jangkauan section beranda dan bukti yang disentuh pengunjung.
  | 'section_viewed'
  | 'calculator_used'
  | 'sample_call_played'
  | 'sales_contact_clicked';

type Props = Record<string, string | number | boolean | null | undefined>;

const DEMO_FLAG = 'vn_ph_demo';
const LANDING_FLAG = 'vn_ph_landing';
const PLANS = new Set(['trial', 'starter', 'pro', 'business']);
let identified: string | null = null;
// Diikat oleh instrumentation-client.ts setelah init berhasil; tanpa token = null
// (modul ini sendiri tidak memuat SDK, jadi hook/test tidak ikut memuatnya).
let ph: Pick<PostHog, 'capture' | 'identify' | 'reset'> | null = null;

export function bindAnalytics(client: Pick<PostHog, 'capture' | 'identify' | 'reset'>): void {
  ph = client;
}

function session(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function track(event: ClientEvent, props: Props = {}): void {
  try {
    ph?.capture(event, props);
  } catch {}
}

/** Distinct id = UUID akun Supabase (pseudonim). */
export function identifyUser(userId: string): void {
  try {
    if (ph && identified !== userId) ph.identify(userId);
    identified = userId;
  } catch {}
}

/** Logout → id anonim baru, agar kunjungan berikutnya di tab ini tidak tertaut ke akun. */
export function resetAnalytics(): void {
  try {
    ph?.reset();
    session()?.removeItem('vn_outreach_visit_v1');
    identified = null;
    session()?.removeItem(DEMO_FLAG);
    session()?.removeItem(LANDING_FLAG);
  } catch {}
}

export function demoSeen(): boolean {
  try {
    return session()?.getItem(DEMO_FLAG) === '1';
  } catch {
    return false;
  }
}

export function markDemoStarted(): void {
  try {
    session()?.setItem(DEMO_FLAG, '1');
  } catch {}
}

function plan(v: string | null | undefined): string | null {
  const p = (v || '').toLowerCase();
  return PLANS.has(p) ? p : null;
}

/** Sekali per sesi tab (sejalan dengan persistensi sessionStorage PostHog). */
export function trackLanding(path: string, referrerHost: string | null): void {
  try {
    const s = session();
    if (!s || s.getItem(LANDING_FLAG)) return;
    s.setItem(LANDING_FLAG, '1');
    track('landing_viewed', { landing_path: path.slice(0, 200), referrer_host: referrerHost });
  } catch {}
}

/** Akun baru dibuat (bukan login ulang). method = email | google | … */
export function trackSignupCompleted(userId: string, method: string, confirmationPending: boolean): void {
  identifyUser(userId);
  let intent: string | null = null;
  try {
    intent = plan(window.localStorage.getItem('plan_intent'));
  } catch {}
  track('signup_completed', {
    method: method.slice(0, 20),
    email_confirmation_pending: confirmationPending,
    plan_intent: intent,
    after_demo: demoSeen(),
  });
}

function isSignup(u: URL): boolean {
  return u.origin === window.location.origin && u.pathname.replace(/\/+$/, '') === '/signup';
}

function trialStart(source: 'link' | 'demo_agent', u: URL, section: string | null): void {
  if (window.location.pathname.replace(/\/+$/, '') === '/signup') return;
  track('trial_start_clicked', {
    source,
    plan: plan(u.searchParams.get('plan')),
    cta_section: section,
    after_demo: demoSeen(),
  });
}

/**
 * Satu listener untuk semua CTA ke /signup (navbar, hero, harga, use-case,
 * kartu pasca-demo) + navigasi agen demo ke /signup — tanpa onClick per tombol.
 */
export function installCtaTracking(): void {
  document.addEventListener(
    'click',
    (e) => {
      try {
        const a = (e.target as Element | null)?.closest?.('a[href]') as HTMLAnchorElement | null;
        if (!a) return;
        const u = new URL(a.href, window.location.href);
        // LANDING-V3-T2: blok bertanda (mis. kartu pasca-demo) menang atas section induknya.
        const tagged = a.closest('[data-cta-section]')?.getAttribute('data-cta-section');
        const box = tagged ? null : a.closest('nav,header,footer,section[id]');
        const section = (tagged || (box ? box.id || box.tagName.toLowerCase() : '')).slice(0, 40) || null;
        // Kontak sales lewat WhatsApp (Enterprise, bantuan) = lead, bukan trial.
        if (u.hostname === 'wa.me') {
          if (a.hasAttribute('data-launch-notice')) return;
          track('sales_contact_clicked', { channel: 'whatsapp', cta_section: section });
          return;
        }
        if (!isSignup(u)) return;
        trialStart('link', u, section);
      } catch {}
    },
    true,
  );
  window.addEventListener('voice-now:navigate', (e) => {
    try {
      const raw = (e as CustomEvent<{ url?: string }>).detail?.url;
      if (!raw) return;
      const u = new URL(raw, window.location.href);
      if (isSignup(u)) trialStart('demo_agent', u, 'demo_agent');
      // DEMO-V2: setiap aksi browser agen (halaman#bagian yang ditunjukkan).
      track('demo_agent_action', { action: 'navigate', target: (u.pathname + u.hash).slice(0, 60) });
    } catch {}
  });
  window.addEventListener('voice-now:calc', (e) => {
    try {
      const d = (e as CustomEvent<{ missed?: number; value?: number }>).detail;
      track('demo_agent_action', { action: 'calc', missed: Number(d?.missed) || null, order_value: Number(d?.value) || null });
    } catch {}
  });
}

/**
 * Sekali per muat halaman: tiap section yang sudah masuk 60% atas layar.
 * Section yang lebih tinggi dari layar tetap terhitung (tanpa ambang rasio).
 */
export function trackSectionViews(ids: readonly string[]): () => void {
  try {
    const seen = new Set<string>();
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          const id = e.target.id;
          if (!e.isIntersecting || seen.has(id)) continue;
          seen.add(id);
          io.unobserve(e.target);
          track('section_viewed', { section: id });
        }
      },
      { rootMargin: '0px 0px -40% 0px' },
    );
    for (const id of ids) {
      const el = document.getElementById(id);
      if (el) io.observe(el);
    }
    return () => io.disconnect();
  } catch {
    return () => {};
  }
}

// Click id iklan = pengenal lintas situs; tidak dikirim (UTM tetap).
const DROP = new Set([
  'utm_content', 'gclid', 'gclsrc', 'gad_source', 'gad_campaignid', 'dclid', 'gbraid', 'wbraid', 'fbclid', 'msclkid',
  'twclid', 'li_fat_id', 'igshid', 'ttclid', 'rdt_cid', 'epik', 'qclid', 'sccid', 'irclid', '_kx', 'mc_cid',
]);

function trimUrl(v: unknown, originOnly: boolean): unknown {
  if (typeof v !== 'string' || !v || v === '$direct') return v;
  try {
    const u = new URL(v);
    return originOnly ? u.origin : u.origin + u.pathname;
  } catch {
    return null;
  }
}

function clean(obj: Record<string, unknown> | undefined): void {
  if (!obj) return;
  for (const k of Object.keys(obj)) {
    const base = k.replace(/^\$(?:initial_|session_entry_)?/, '');
    if (DROP.has(base)) delete obj[k];
    else if ((k === '$set' || k === '$set_once') && obj[k] && typeof obj[k] === 'object') clean(obj[k] as Record<string, unknown>);
    else if (base === 'current_url' || k === '$session_entry_url') obj[k] = trimUrl(obj[k], false);
    else if (base === 'referrer') obj[k] = trimUrl(obj[k], true);
  }
}

/** before_send: buang event halaman admin/internal; pangkas URL; gagal → event dibuang. */
export function sanitizeEvent(e: CaptureResult | null): CaptureResult | null {
  if (!e) return e;
  try {
    if (/^\/(admin|internal)(\/|$)/.test(window.location.pathname)) return null;
    clean(e.properties);
    clean(e.$set as Record<string, unknown> | undefined);
    clean(e.$set_once as Record<string, unknown> | undefined);
    return e;
  } catch {
    return null;
  }
}

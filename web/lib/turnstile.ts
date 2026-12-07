'use client';

// D6-B: Cloudflare Turnstile utk panggilan demo (anti-abuse). Aktif HANYA bila
// NEXT_PUBLIC_TURNSTILE_SITE_KEY diset (Vercel env); tanpa itu demo berperilaku lama.

const SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY || '';
const SCRIPT_SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';

type TurnstileApi = {
  render: (el: HTMLElement, opts: Record<string, unknown>) => string;
  reset: (id?: string) => void;
  getResponse: (id?: string) => string;
};

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

let widgetId: string | null = null;
// DEMO-V2-SPEED: null = belum diketahui (perilaku lama: tunggu token); false = server tidak
// memverifikasi Turnstile (/api/demo/status turnstile_required) → jangan muat/menunggu.
let required: boolean | null = null;
export function setTurnstileRequired(value: boolean): void {
  required = value;
}
let token: string | null = null;
let pending: Promise<string | null> | null = null;

function loadScript(): Promise<void> {
  return new Promise((resolve, reject) => {
    if (window.turnstile) { resolve(); return; }
    const existing = document.querySelector<HTMLScriptElement>(`script[src^="${SCRIPT_SRC}"]`);
    if (existing) {
      existing.addEventListener('load', () => resolve());
      existing.addEventListener('error', () => reject(new Error('turnstile script gagal')));
      return;
    }
    const s = document.createElement('script');
    s.src = SCRIPT_SRC;
    s.async = true;
    s.defer = true;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error('turnstile script gagal dimuat'));
    document.head.appendChild(s);
  });
}

function renderWidget(): void {
  if (widgetId !== null || !window.turnstile) return;
  const host = document.createElement('div');
  host.style.position = 'fixed';
  host.style.bottom = '8px';
  host.style.right = '8px';
  host.style.width = '0';
  host.style.height = '0';
  host.style.overflow = 'hidden';
  document.body.appendChild(host);
  widgetId = window.turnstile.render(host, {
    sitekey: SITE_KEY,
    callback: (t: string) => { token = t; },
    'expired-callback': () => { token = null; },
  });
}

/**
 * LAT-G6: pra-panen token — muat script + render widget SEJAK HALAMAN DIMUAT,
 * bukan saat tombol ditekan. Token Turnstile butuh 1-8 dtk untuk terbit
 * (terukur 5 Okt: 8,2-10,4 dtk di tab throttled) dan `getTurnstileToken()`
 * menunggunya SECARA SERIAL di jalur offer → itu sumber utama jeda
 * "Connecting" panggilan demo. Dengan widget ter-render lebih awal, token
 * biasanya sudah siap (auto-refresh saat expired, default `refresh-expired:
 * auto`) sehingga klik CTA langsung melaju. Idempoten — aman dipanggil dari
 * banyak permukaan (hook useCallSession, hover CTA).
 */
export function prewarmTurnstile(): void {
  if (!SITE_KEY || typeof window === 'undefined' || required === false) return;
  void loadScript()
    .then(() => renderWidget())
    .catch(() => {
      /* senyap — getTurnstileToken() tetap punya jalur fallback 6 dtk */
    });
}

/** Ambil token Turnstile bila fitur aktif; resolve null bila key tidak diset,
 *  script gagal, atau token belum tersedia dalam 6 dtk (server 403 akan
 *  memberi pesan jelas bila token kosong). */
export async function getTurnstileToken(): Promise<string | null> {
  if (!SITE_KEY || typeof window === 'undefined' || required === false) return null;
  if (token) {
    const t = token;
    token = null; // siteverify bersifat single-use — pakai sekali lalu minta baru
    if (widgetId !== null) window.turnstile?.reset(widgetId);
    return t;
  }
  if (pending) return pending;
  pending = (async () => {
    try {
      await loadScript();
      renderWidget();
      const deadline = Date.now() + 6000;
      while (Date.now() < deadline) {
        if (token) {
          const t = token;
          token = null;
          if (widgetId !== null) window.turnstile?.reset(widgetId);
          return t;
        }
        await new Promise(r => setTimeout(r, 250));
      }
      return null;
    } catch {
      return null;
    } finally {
      pending = null;
    }
  })();
  return pending;
}

export const turnstileEnabled = (): boolean => Boolean(SITE_KEY);

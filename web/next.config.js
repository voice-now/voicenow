/** @type {import('next').NextConfig} */

// ONB-ENV: proxy /api mengikuti port API sesi dev. Dulu hardcode :3000 —
// melanggar AGENTS.md §5.4 (worktree = port sendiri): sesi worktree diam-diam
// mengirim semua panggilan API ke API repo utama (kode berbeda!) tanpa sadar.
// dev.sh mengekspor DEV_API_PORT = nilai --port.
const API_PORT = process.env.DEV_API_PORT || '3000';
// Self-hosted deployments can point the Next.js proxy at an internal service
// (docker compose, sidecar, or a PaaS private network) instead of loopback.
// PaaS providers commonly expose private addresses as `host:port` without a
// scheme (Render's `fromService.hostport`, Railway's private networking), so
// normalise the value to an absolute origin and drop any trailing slash.
function resolveInternalOrigin(rawValue, fallback) {
  const raw = (rawValue || '').trim().replace(/\/+$/, '');
  if (!raw) return fallback;
  return /^https?:\/\//i.test(raw) ? raw : `http://${raw}`;
}
const API_ORIGIN = resolveInternalOrigin(process.env.API_INTERNAL_URL, `http://127.0.0.1:${API_PORT}`);
// Browser auth and REST calls use the dashboard's own origin; the server
// proxies them to Supabase so a self-hoster can change the published Supabase
// port (or terminate TLS) without rebuilding the browser bundle.
const SUPABASE_ORIGIN = resolveInternalOrigin(
  process.env.SUPABASE_INTERNAL_URL || process.env.SUPABASE_URL,
  'http://127.0.0.1:54321',
);

// DEV-TAILNET: origin tambahan untuk dev server (mis. IP LAN atau tailnet) agar
// Next 16 tidak memblokir /_next dan HMR saat diakses dari perangkat lain.
// Daftar host disimpan di web/.env.local (tidak di-commit) supaya nama mesin
// developer tidak masuk repo. Contoh: DEV_ALLOWED_ORIGINS=192.0.2.10,dev.lan.example
const extraDevOrigins = (process.env.DEV_ALLOWED_ORIGINS || '')
  .split(',')
  .map((origin) => origin.trim())
  .filter(Boolean);

module.exports = {
  // Self-hosted image layout expected by the Dockerfile / reverse proxies.
  output: 'standalone',
  // DEV-ORIGINS: izinkan akses dev lewat 127.0.0.1 maupun localhost.
  // Tanpa ini Next 16 memblokir /_next/hmr sebagai cross-origin dan React
  // tidak hydrate (halaman macet di loading). Hanya berlaku di dev server.
  allowedDevOrigins: ['127.0.0.1', 'localhost', ...extraDevOrigins],
  env: {
    NEXT_PUBLIC_API_BASE_URL: process.env.NEXT_PUBLIC_API_BASE_URL || '',
    NEXT_PUBLIC_SUPABASE_URL: process.env.NEXT_PUBLIC_SUPABASE_URL || '',
    NEXT_PUBLIC_SUPABASE_ANON_KEY: process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || '',
    NEXT_PUBLIC_SYNTHETIC_AUTH: process.env.NEXT_PUBLIC_SYNTHETIC_AUTH || '',
  },
  experimental: {
    // Next proxies the /api rewrite through its internal http proxy, which
    // defaults to a 30 s timeout. A self-hosted local model can legitimately
    // spend longer than that on one turn (model load + generation) even though
    // the API's own LLM_READ_TIMEOUT_S budget is 120 s. Without this the
    // browser sees a proxy 500 while the API is still answering, so a slow
    // model looks like a dead conversation instead of the typed retryable
    // error the API returns. Keep the proxy above the API budget.
    proxyTimeout: 180_000,
  },
  async rewrites() {
    return [
      { source: '/api/:path*', destination: `${API_ORIGIN}/api/:path*` },
      { source: '/auth/v1/:path*', destination: `${SUPABASE_ORIGIN}/auth/v1/:path*` },
      { source: '/rest/v1/:path*', destination: `${SUPABASE_ORIGIN}/rest/v1/:path*` },
      { source: '/control/:path*', destination: `${API_ORIGIN}/control/:path*` },
      { source: '/healthz', destination: `${API_ORIGIN}/healthz` },
      { source: '/offer', destination: `${API_ORIGIN}/offer` },
    ];
  },
  async redirects() {
    return [
      { source: '/ops', destination: '/operations?view=board', permanent: true },
      { source: '/tickets', destination: '/operations?view=list', permanent: true },
      // Halaman detail tiket lama dihapus (duplikat TicketDrawer, fetch-nya tanpa auth → 401).
      // permanent:false supaya tidak terkunci cache browser kalau kelak berubah lagi.
      { source: '/tickets/:id', destination: '/operations?view=list&ticket=:id', permanent: false },
      // The public `/language` page is gone with the rest of the marketing
      // routes; `/languages` used to alias it. Nothing serves either now, so
      // the aliases are dropped instead of pointing at a 404. Language is
      // per-install (vn_locale cookie, see app/layout.tsx).
    ];
  },
};

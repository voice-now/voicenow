/** @type {import('next').NextConfig} */

// ONB-ENV: proxy /api mengikuti port API sesi dev. Dulu hardcode :3000 —
// melanggar AGENTS.md §5.4 (worktree = port sendiri): sesi worktree diam-diam
// mengirim semua panggilan API ke API repo utama (kode berbeda!) tanpa sadar.
// dev.sh mengekspor DEV_API_PORT = nilai --port.
const API_PORT = process.env.DEV_API_PORT || '3000';
const API_ORIGIN = `http://127.0.0.1:${API_PORT}`;

// DEV-TAILNET: origin tambahan untuk dev server (mis. IP LAN atau tailnet) agar
// Next 16 tidak memblokir /_next dan HMR saat diakses dari perangkat lain.
// Daftar host disimpan di web/.env.local (tidak di-commit) supaya nama mesin
// developer tidak masuk repo. Contoh: DEV_ALLOWED_ORIGINS=100.88.92.124,host.tailnet.ts.net
const extraDevOrigins = (process.env.DEV_ALLOWED_ORIGINS || '')
  .split(',')
  .map((origin) => origin.trim())
  .filter(Boolean);

module.exports = {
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
  async rewrites() {
    return [
      { source: '/api/:path*', destination: `${API_ORIGIN}/api/:path*` },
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
      { source: '/languages', destination: '/language', permanent: true },
      { source: '/languages/:path*', destination: '/language', permanent: true },
      // DEMO-FIX-404 (redirect layer 1): slug use-case tak dikenal → kanonik
      // (sinonim) atau indeks /use-case. Lapisan kedua ada di [slug]/page.tsx
      // (permanentRedirect) dan di agent-side src/tools.py (sinonim + reject).
      { source: '/use-case/scafe', destination: '/use-case/restoran', permanent: true },
      { source: '/use-case/kafe', destination: '/use-case/restoran', permanent: true },
      { source: '/use-case/cafe', destination: '/use-case/restoran', permanent: true },
      { source: '/use-case/hotel', destination: '/use-case/hospitality', permanent: true },
      { source: '/use-case/villa', destination: '/use-case/hospitality', permanent: true },
      { source: '/use-case/homestay', destination: '/use-case/hospitality', permanent: true },
      { source: '/use-case/spa', destination: '/use-case/klinik', permanent: true },
      { source: '/use-case/toko', destination: '/use-case/retail', permanent: true },
      { source: '/use-case/property', destination: '/use-case/properti', permanent: true },
      { source: '/use-case/kurir', destination: '/use-case/logistik', permanent: true },
    ];
  },
};

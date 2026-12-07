import type { MetadataRoute } from 'next';
import { absoluteUrl } from '@/lib/site-url';

/**
 * Pemilik tunggal /robots.txt (sebelumnya public/robots.txt statis; file itu
 * dihapus agar tidak ada dua sumber yang saling menimpa).
 *
 * Aturan publik tidak berubah: wildcard Allow untuk semua halaman marketing,
 * Disallow untuk route privat. Yang ditambahkan hanya deklarasi sitemap.
 *
 * Sengaja TIDAK menambah grup user-agent khusus (Googlebot/OAI-SearchBot/
 * PerplexityBot/Bingbot). Grup khusus MENGGANTIKAN kecocokan `*` untuk bot itu,
 * jadi menambahkannya berarti setiap Disallow route privat harus ditulis ulang —
 * dan bila terlewat, route privat justru terbuka. Saat ini `*` sudah mengizinkan
 * halaman publik dan memblokir yang privat untuk semua crawler.
 *
 * /login dan /signup tidak di-Disallow: keduanya memakai meta robots noindex,
 * dan directive di dalam HTML hanya terbaca bila halaman boleh di-crawl.
 */
/**
 * Route terautentikasi (grup app/(app) + admin + callback auth). Daftar ini
 * sebelumnya hanya memuat sebagian: /inbox, /calls, /reservations, dan
 * /analytics tidak tercantum, sehingga halaman tenant itu bisa dirayapi.
 * Robots bukan kontrol akses — AuthGate tetap penegak sesungguhnya; ini hanya
 * mencegah crawler membuang anggaran pada halaman yang selalu menolak tamu.
 */
const PRIVATE_PATHS = [
  '/admin',
  '/dashboard',
  '/billing',
  '/settings',
  '/onboarding',
  '/operations',
  '/realtime',
  '/live',
  '/tickets',
  '/inbox',
  '/calls',
  '/call',
  '/reservations',
  '/knowledge',
  '/integrations',
  '/activity',
  '/analytics',
  '/agents',
  '/help',
  '/auth',
  '/internal',
];

export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: '*',
      allow: '/',
      disallow: PRIVATE_PATHS,
    },
    sitemap: absoluteUrl('/sitemap.xml'),
  };
}

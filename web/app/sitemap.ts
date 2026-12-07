import type { MetadataRoute } from 'next';
import { absoluteUrl } from '@/lib/site-url';
import { dict } from '@/lib/i18n/dictionaries/id';

/**
 * Sitemap publik (Next.js metadata route → /sitemap.xml).
 *
 * Aturan isi: hanya canonical URL publik yang kita INGINKAN muncul di hasil
 * pencarian, berstatus 200, memakai domain produksi. Kecualikan auth, akun,
 * tenant, API, aset, parameter tracking, dan URL yang di-redirect.
 *
 * `lastModified` sengaja dihilangkan. Daftar ini statis dan tidak tahu kapan
 * isi tiap halaman benar-benar berubah; menandai "baru diperbarui" setiap
 * request akan berbohong ke crawler, sementara tanpa lastmod Google tetap
 * memakai sinyalnya sendiri.
 *
 * Satu sumber daftar: halaman baru WAJIB ditambahkan di sini pada perubahan
 * yang sama, dan slug use-case dibaca dari kamus agar tidak ada daftar kedua.
 */
const USE_CASE_SLUGS = Object.keys(dict.useCase.pages);

const PUBLIC_PATHS: string[] = [
  '/',
  '/use-case',
  ...USE_CASE_SLUGS.map((slug) => `/use-case/${slug}`),
  '/language',
  '/support',
  '/security',
  '/privacy',
  '/terms',
];

export default function sitemap(): MetadataRoute.Sitemap {
  return PUBLIC_PATHS.map((path) => ({ url: absoluteUrl(path) }));
}

import { cookies, headers } from 'next/headers';
import type { Locale } from './locale-context';

// SEO-04 (12 Nov 2026): deteksi Accept-Language DIMATIKAN.
//
// Alasannya bukan selera: satu URL hanya boleh punya satu representasi yang
// stabil untuk crawler. Dengan deteksi aktif, Googlebot/AI crawler yang mengirim
// "Accept-Language: en" menerima HTML Inggris di URL kanonik berbahasa Indonesia
// (halaman perbandingan dan panduan ikut berubah), sehingga kata kunci Indonesia
// bertabrakan dengan teks Inggris di URL yang sama. Respons juga tidak mengirim
// `Vary: Accept-Language`, jadi cache bersama bisa menyajikan versi yang salah
// ke pengunjung lain.
//
// Now: English is the deterministic default for every visitor and crawler;
// Indonesian only appears when the visitor explicitly chooses it (vn_locale
// cookie set by the language switcher, valid for 1 year).
//
// Konsekuensi yang disengaja: strategi URL bahasa Inggris (/en + hreflang) belum
// ada. Bila kelak dibutuhkan, itu migrasi routing tersendiri — jangan
// mengaktifkan kembali deteksi Accept-Language sebagai penggantinya.
const AUTO_DETECT = false;

/**
 * Order: vn_locale cookie → Accept-Language (when AUTO_DETECT) → 'en'.
 * Dipanggil di root layout; membuat semua route dynamic (konsekuensi yang disengaja).
 */
export async function chosenLocale(): Promise<Locale | undefined> {
  const choice = (await cookies()).get('vn_locale')?.value;
  return choice === 'id' || choice === 'en' ? choice : undefined;
}

export async function resolveServerLocale(): Promise<Locale> {
  const fromCookie = await chosenLocale();
  if (fromCookie === 'id' || fromCookie === 'en') return fromCookie;
  if (AUTO_DETECT) {
    const al = (await headers()).get('accept-language')?.trim().toLowerCase() ?? '';
    if (al.startsWith('en')) return 'en';
  }
  return 'en';
}

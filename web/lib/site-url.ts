/**
 * Satu sumber origin publik untuk metadata, canonical, JSON-LD, robots, sitemap.
 *
 * Default = origin lokal (self-host). Deployment wajib mengisi
 * `NEXT_PUBLIC_SITE_URL` supaya canonical/OG tidak menunjuk localhost; nilai
 * kosong/tidak valid jatuh ke default lokal yang sama.
 *
 * `NEXT_PUBLIC_SITE_URL` juga dipakai staging/dev yang butuh origin sendiri.
 */
const DEFAULT_ORIGIN = 'http://localhost:3000';

export function siteUrl(): string {
  const raw = process.env.NEXT_PUBLIC_SITE_URL?.trim();
  if (!raw) return DEFAULT_ORIGIN;
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') return DEFAULT_ORIGIN;
    return parsed.origin;
  } catch {
    return DEFAULT_ORIGIN;
  }
}

/** URL absolut dari path publik. Selalu origin tunggal, tanpa query tracking. */
export function absoluteUrl(path: string): string {
  const suffix = path.startsWith('/') ? path : `/${path}`;
  return `${siteUrl()}${suffix}`;
}

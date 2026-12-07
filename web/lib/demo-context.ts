'use client';

/** CTX/MIR: enum konteks demo — sumber tunggal dgn server
 *  (D-24: dikirim sebagai dynamic_variables saat inisiasi percakapan ElevenLabs).
 *  Halaman di luar daftar → undefined = tanpa konteks (perilaku lama). */

export type DemoContext = 'hero' | 'booking' | 'pricing' | 'language' | 'use-case';

const DEMO_CONTEXT_BY_PATH: Array<[RegExp, Exclude<DemoContext, 'hero'>]> = [
  [/^\/booking\/?$/, 'booking'],
  [/^\/pricing\/?$/, 'pricing'],
  [/^\/language\/?$/, 'language'],
  [/^\/use-case\//, 'use-case'],
];

export function demoContextForPath(pathname: string | null): DemoContext | undefined {
  if (!pathname) return undefined;
  if (pathname === '/') return 'hero';
  for (const [re, ctx] of DEMO_CONTEXT_BY_PATH) if (re.test(pathname)) return ctx;
  return undefined;
}

/** DEMO-V2: bagian layar live yang dilaporkan saat panggilan — MIRROR kunci
 *  SCREEN_NOTES di src/prompts/context_blocks.py (tests/test_demo_v2_sales.py
 *  membandingkan daftar ini). Server memetakan enum ke teks kaleng. */
export const DEMO_SCREENS = [
  'beranda', 'fitur', 'kalkulator', 'cara-kerja', 'industri', 'harga', 'keamanan', 'faq',
  'booking', 'halaman-harga', 'use-case', 'signup', 'onboarding',
] as const;
export type DemoScreen = (typeof DEMO_SCREENS)[number];

/** id section di beranda → layar (urutan = urutan halaman). */
export const LANDING_SCREEN_SECTIONS: Array<[string, DemoScreen]> = [
  ['top', 'beranda'], ['fitur', 'fitur'], ['kalkulator', 'kalkulator'], ['cara-kerja', 'cara-kerja'],
  ['industri', 'industri'], ['harga', 'harga'], ['keamanan', 'keamanan'], ['faq', 'faq'],
];

/** Halaman non-beranda → layar; beranda dilaporkan per section (IntersectionObserver). */
export function screenForPath(pathname: string | null): DemoScreen | undefined {
  if (!pathname) return undefined;
  if (/^\/booking\/?$/.test(pathname)) return 'booking';
  if (/^\/pricing\/?$/.test(pathname)) return 'halaman-harga';
  if (/^\/use-case(\/|$)/.test(pathname)) return 'use-case';
  if (/^\/signup\/?$/.test(pathname)) return 'signup';
  if (/^\/onboarding\/?$/.test(pathname)) return 'onboarding';
  return undefined;
}

/** DEMO-V2: permukaan tempat panggilan demo boleh hidup — halaman marketing
 *  (web/app/(marketing)) + alur daftar. Di luar ini (dashboard, admin, …) hook
 *  panggilan diam dan panggilan yang masih hidup ditutup. */
const DEMO_SURFACE = /^\/(?:$|booking|pricing|language|compare|use-case|support|security|privacy|terms|refund|signup|login|onboarding)(?:\/|$)/;

export function isDemoSurface(pathname: string | null): boolean {
  return !!pathname && DEMO_SURFACE.test(pathname);
}

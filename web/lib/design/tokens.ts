/**
 * Cermin bertipe dari token yang dipakai JavaScript.
 *
 * `globals.css` tetap pemilik nilai warna (kanal HSL). Berkas ini menyalin
 * nilai console ke hex karena kanvas/SVG butuh warna konkret, bukan `var()`.
 * Salinan itu tidak boleh menyimpang: `web/tests/design-tokens-parity.test.mjs`
 * membandingkan keduanya dan gagal bila berbeda.
 *
 * Bila sebuah warna berubah, ubah di `globals.css` lalu jalankan tesnya —
 * pesan gagal akan menyebut hex yang benar.
 */

/** Palet console (`.vn-console`) — selaras prototipe Operational Open Design (1 Des 2026).
 *  Kanvas slate-teal mist (#E4ECEE), sidebar gelap (#0F1F24), panel putih (#FFFFFF),
 *  topbar (#EFF4F5), aksen teal (#0F766E). Nilai hex ini harus sama dengan
 *  konversi kanal `.vn-console` di globals.css; tes paritas menolak salinan
 *  yang menyimpang. */
export const CONSOLE_PALETTE = {
  background: '#e4ecee',
  foreground: '#131b1f',
  card: '#ffffff',
  primary: '#0f766e',
  secondary: '#eaf0f2',
  muted: '#edf2f4',
  mutedForeground: '#53626a',
  accent: '#ecfdf9',
  border: '#cfdade',
  input: '#bfcbd0',
  destructive: '#b91c1c',
  ring: '#0f766e',
} as const;

/** Kanal HSL sumber, dipakai tes paritas untuk membuktikan hex di atas setia. */
export const CONSOLE_TRIPLETS = {
  background: '192.0 22.7% 91.4%',
  foreground: '200.0 24.0% 9.8%',
  card: '0.0 0.0% 100.0%',
  primary: '175.3 77.4% 26.1%',
  secondary: '195.0 23.5% 93.3%',
  muted: '197.1 24.1% 94.3%',
  mutedForeground: '200.9 12.2% 37.1%',
  accent: '165.9 81.0% 95.9%',
  border: '196.0 18.5% 84.1%',
  input: '197.6 15.3% 78.2%',
  destructive: '0.0 73.7% 41.8%',
  ring: '175.3 77.4% 26.1%',
} as const;

/** Peran tambahan console yang juga dibutuhkan JavaScript (topbar, grafik,
 *  gelembung pesan keluar, catatan internal, chrome sidebar gelap). Sumbernya
 *  blok `.vn-console` di globals.css; di sini hanya salinan hex untuk kanvas/SVG. */
export const CONSOLE_EXTRA = {
  hairline: '#e2eaec',
  hover: '#dfeaed',
  topbar: '#eff4f5',
  paneAlt: '#edf2f4',
  chatCanvas: '#e7eef0',
  sidebarBg: '#0f1f24',
  sidebarSurface: '#162b32',
  sidebarBorder: '#1f3942',
  sidebarHover: '#1a333b',
  sidebarActiveFg: '#5eead4',
  sidebarText: '#d7e2e6',
  sidebarMuted: '#88a0a8',
  accentHover: '#0c625b',
  accentActive: '#094f49',
  accentFg: '#0c5f58',
  accentLine: '#a7e9de',
  bubbleOut: '#0f4c47',
  note: '#fef7dc',
  noteLine: '#f0d278',
  chart1: '#0f766e',
  chart2: '#7edcd0',
  textSecondary: '#36434a',
  textMuted: '#53626a',
  success: '#047857',
  successSoft: '#ecfdf5',
  warning: '#a16207',
  warningSoft: '#fef8e6',
  info: '#1d4ed8',
  infoSoft: '#eff6ff',
  dangerFg: '#7f1d1d',
  shadowSm: '0 1px 2px rgba(19, 27, 31, 0.05)',
  shadowMd: '0 12px 32px rgba(19, 27, 31, 0.14)',
} as const;

/** Skala bersama. Panel console 12, kontrol 8, well 10 mengikuti prototype
 *  Operational; root `tokens.css` tetap 12 untuk admin/marketing. */
export const SCALE = {
  radiusCard: 12,
  radiusControl: 8,
  radiusInner: 10,
  radiusPill: 999,
  controlHeight: 34,
  controlHeightSm: 28,
  controlHeightLg: 40,
  sidebarWidth: 236,
  sidebarCollapsedWidth: 68,
  topbarHeight: 52,
  paneHeaderHeight: 52,
  mobileNavHeight: 64,
} as const;

export type ConsoleToken = keyof typeof CONSOLE_PALETTE;

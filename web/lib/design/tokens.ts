/**
 * Cermin bertipe dari token yang dipakai JavaScript.
 *
 * `globals.css` tetap pemilik nilai warna (kanal HSL). Berkas ini menyalin
 * nilai console ke hex karena kanvas/SVG butuh warna konkret, bukan `var()`.
 * Salinan itu tidak boleh menyimpang: `web/tests/design-tokens-parity.test.mjs`
 * membandingkan keduanya dan gagal bila berbeda.
 *
 * Palet kanonik: DESIGN.md §2 — Crisp Light Zinc + satu VoiceNow Teal.
 * Bila sebuah warna berubah, ubah di `globals.css` lalu jalankan tesnya —
 * pesan gagal akan menyebut hex yang benar.
 */

/** Palet console (`.vn-console`) — Crisp Light Zinc + VoiceNow Teal
 *  (DESIGN.md §2, 12 Desember 2026). Kanvas Zinc 100 (#F4F4F5), permukaan
 *  Zinc 50 (#FAFAFA), kartu putih (#FFFFFF), tinta Zinc 950 (#09090B), garis
 *  Zinc 200 (#E4E4E7), input Zinc 300 (#D4D4D8), aksen teal (#0F766E) dengan
 *  tint #ECFDF9 / garis #99F6E4. Nilai hex ini harus sama dengan konversi
 *  kanal `.vn-console` di globals.css; tes paritas menolak salinan yang
 *  menyimpang. */
export const CONSOLE_PALETTE = {
  background: '#f4f4f5',
  surface: '#fafafa',
  foreground: '#09090b',
  card: '#ffffff',
  primary: '#0f766e',
  secondary: '#f4f4f5',
  muted: '#fafafa',
  mutedForeground: '#52525b',
  accent: '#ecfdf9',
  accentBorder: '#99f6e4',
  accentForeground: '#0f766e',
  border: '#e4e4e7',
  input: '#d4d4d8',
  destructive: '#be123c',
  ring: '#0f766e',
  sidebar: '#fafafa',
  sidebarForeground: '#09090b',
  sidebarBorder: '#e4e4e7',
  sidebarAccent: '#ecfdf9',
  sidebarAccentForeground: '#0f766e',
  sidebarMuted: '#52525b',
} as const;

/** Kanal HSL sumber, dipakai tes paritas untuk membuktikan hex di atas setia. */
export const CONSOLE_TRIPLETS = {
  background: '240.0 4.8% 95.9%',
  surface: '0.0 0.0% 98.0%',
  foreground: '240.0 10.0% 3.9%',
  card: '0.0 0.0% 100.0%',
  primary: '175.3 77.4% 26.1%',
  secondary: '240.0 4.8% 95.9%',
  muted: '0.0 0.0% 98.0%',
  mutedForeground: '240.0 5.2% 33.9%',
  accent: '165.9 81.0% 95.9%',
  accentBorder: '168.4 83.8% 78.2%',
  accentForeground: '175.3 77.4% 26.1%',
  border: '240.0 5.9% 90.0%',
  input: '240.0 4.9% 83.9%',
  destructive: '345.3 82.7% 40.8%',
  ring: '175.3 77.4% 26.1%',
  sidebar: '0.0 0.0% 98.0%',
  sidebarForeground: '240.0 10.0% 3.9%',
  sidebarBorder: '240.0 5.9% 90.0%',
  sidebarAccent: '165.9 81.0% 95.9%',
  sidebarAccentForeground: '175.3 77.4% 26.1%',
  sidebarMuted: '240.0 5.2% 33.9%',
} as const;

/** Peran tambahan console yang juga dibutuhkan JavaScript (topbar, grafik,
 *  gelembung pesan keluar, catatan internal, chrome rail terang). Sumbernya
 *  blok `.vn-console` di globals.css; di sini hanya salinan hex untuk kanvas/SVG. */
export const CONSOLE_EXTRA = {
  hairline: '#e4e4e7',
  hover: '#f4f4f5',
  topbar: '#ffffff',
  paneAlt: '#fafafa',
  chatCanvas: '#fafafa',
  sidebarBg: '#fafafa',
  sidebarSurface: '#f4f4f5',
  sidebarBorder: '#e4e4e7',
  sidebarHover: '#f4f4f5',
  sidebarActiveFg: '#0f766e',
  sidebarText: '#09090b',
  sidebarMuted: '#52525b',
  accentHover: '#0d635c',
  accentActive: '#0b514b',
  accentFg: '#0f766e',
  accentLine: '#99f6e4',
  bubbleOut: '#0f766e',
  note: '#fef3c7',
  noteLine: '#fde68a',
  chart1: '#0f766e',
  chart2: '#99f6e4',
  textSecondary: '#52525b',
  textMuted: '#52525b',
  success: '#0f766e',
  successSoft: '#ecfdf9',
  warning: '#b45309',
  warningSoft: '#fef3c7',
  info: '#1d4ed8',
  infoSoft: '#eff6ff',
  dangerFg: '#881337',
  shadowSm: '0 1px 2px rgba(9, 9, 11, 0.04)',
  shadowMd: '0 12px 32px rgba(9, 9, 11, 0.12)',
} as const;

/** Skala bersama — DESIGN.md §4/§5: rail ikon 58, topbar 48, kepala pane 48,
 *  kontrol 38 (auth/marketing 40), kartu 12, kontrol 8. */
export const SCALE = {
  radiusCard: 12,
  radiusControl: 8,
  radiusInner: 10,
  radiusPill: 999,
  controlHeight: 38,
  controlHeightSm: 28,
  controlHeightLg: 40,
  sidebarWidth: 58,
  sidebarCollapsedWidth: 58,
  topbarHeight: 48,
  paneHeaderHeight: 48,
  mobileNavHeight: 64,
} as const;

export type ConsoleToken = keyof typeof CONSOLE_PALETTE;

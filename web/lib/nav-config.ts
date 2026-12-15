import type { LucideIcon } from 'lucide-react';
import { Bot, Inbox, LayoutDashboard, Plug, Settings } from 'lucide-react';

import type { CommonDict, NavKey } from '@/lib/i18n/dictionaries/common.id';

/**
 * Navigasi console — 58px slim icon rail (DESIGN.md §4).
 *
 * Empat tujuan aktif tanpa duplikasi: Inbox, Agent Studio, Meta Setup, dan
 * Settings. Flows (`/agents/alur`) dan Knowledge Base (`/agents/pengetahuan`)
 * hidup sebagai sub-bagian Agent Studio di Panel 2, bukan ikon rail terpisah.
 * `/dashboard` tetap hidup sebagai monogram workspace (logo hitam → `/dashboard`),
 * bukan ikon rail, karena dashboard adalah titik masuk, bukan tujuan kerja
 * harian.
 *
 * Route lama (panggilan, broadcast, reservasi, operasional, analitik, otomasi,
 * aktivitas) TIDAK dihapus dan tetap dirender oleh `app/(app)` — hanya tidak
 * lagi tampil di rail, bottom bar, atau command palette sebagai tujuan aktif.
 * `NAV_ALIASES` memberi mereka induk navigasi supaya shell tetap menyorot
 * bagian yang masuk akal saat URL lama dibuka langsung.
 */

/** Identitas tujuan navigasi — stabil dan tidak diterjemahkan (dipakai tes/badge). */
export type NavId = 'dashboard' | 'inbox' | 'agents' | 'setup' | 'settings';

export type NavItem = {
  id: NavId;
  href: string;
  icon: LucideIcon;
  /**
   * Key kamus `nav.items` bila label memang ada di kamus bersama. Untuk tujuan
   * kanonik yang belum punya `NavKey` (Meta Setup) field ini kosong dan
   * `fallbackLabel` yang dipakai — kamus tidak perlu diubah untuk itu.
   */
  key?: NavKey;
  fallbackLabel?: string;
};

export type NavGroup = {
  key: 'groupMain' | 'groupKonfigurasi';
  items: NavItem[];
};

/** Monogram workspace di rail menuju dashboard; dashboard bukan item rail. */
export const homeNavItem: NavItem = {
  id: 'dashboard',
  key: 'dashboard',
  href: '/dashboard',
  icon: LayoutDashboard,
};

/**
 * Empat tujuan kanonik slim rail, dalam urutan DESIGN.md §4:
 * Inbox · Agent Studio · Meta Setup · Settings.
 *
 * `agents` sengaja menunjuk `/agents/config` (halaman konfigurasi penuh),
 * bukan `/agents` yang hanya redirect ke galeri template. Flows
 * (`/agents/alur`), Pengetahuan (`/agents/pengetahuan`), dan seluruh
 * `/agents/*` lain berbagi ikon rail ini lewat `canonicalNavHref`.
 */
export const navConfig: NavGroup[] = [
  {
    key: 'groupMain',
    items: [
      { id: 'inbox', key: 'inbox', href: '/inbox', icon: Inbox },
      { id: 'agents', key: 'agents', href: '/agents/config', icon: Bot },
    ],
  },
  {
    key: 'groupKonfigurasi',
    items: [
      { id: 'setup', href: '/setup', icon: Plug, fallbackLabel: 'Meta Setup' },
      { id: 'settings', key: 'settings', href: '/settings', icon: Settings },
    ],
  },
];

/** Daftar rata seluruh tujuan rail (tanpa dashboard) — dipakai rail, tab, palette. */
export const navItems: NavItem[] = navConfig.flatMap((group) => group.items);

/**
 * URL lama → induk navigasi yang masih aktif. Nilai di sini hanya menentukan
 * sorotan nav dan judul; halaman lama tetap dirender di dalam shell karena
 * routenya masih ada di `app/(app)`. Jangan hapus halaman lama saat mengubah peta
 * ini — shell tetap harus bisa membuka tautan langsung tanpa 404.
 */
export const NAV_ALIASES: Record<string, string> = {
  // Panggilan suara belum tersedia: arahkan ke inbox, tempat percakapan nyata.
  '/calls': '/inbox',
  '/call': '/inbox',
  '/live': '/inbox',
  // Uji agen adalah bagian Agent Studio.
  '/realtime': '/agents/config',
  // Siaran & tiket/permintaan berbagi antrean percakapan.
  '/broadcasts': '/inbox',
  '/reservations': '/inbox',
  '/operations': '/inbox',
  '/ops': '/inbox',
  '/tickets': '/inbox',
  // Analitik & feed aktivitas adalah turunan dashboard, bukan tujuan rail.
  '/analytics': '/inbox',
  '/activity': '/inbox',
  // Otomasi = Flows di dalam Agent Studio.
  '/automations': '/agents/config',
  // Basis pengetahuan menyatu dengan Agent Studio.
  '/knowledge': '/agents/config',
  // Kanal, integrasi, dan bantuan menyatu di Pengaturan.
  '/connect': '/settings',
  '/integrations': '/settings',
  '/help': '/settings',
  '/console': '/dashboard',
};

function matches(pathname: string, href: string): boolean {
  if (pathname === href) return true;
  if (href === '/dashboard') return false; // dashboard: exact only
  return pathname.startsWith(href + '/');
}

function aliasTarget(pathname: string): string | null {
  const exact = NAV_ALIASES[pathname];
  if (exact) return exact;
  for (const [legacy, canonical] of Object.entries(NAV_ALIASES)) {
    if (pathname.startsWith(legacy + '/')) return canonical;
  }
  return null;
}

/** Label yang sudah dilokalkan untuk satu item nav. */
export function navItemLabel(item: NavItem, nav: CommonDict['nav']): string {
  if (item.key) {
    const label = nav.items[item.key];
    if (label) return label;
  }
  return item.fallbackLabel ?? item.id;
}

/**
 * Href kanonik untuk sebuah pathname: alias lama lebih dulu, lalu href nav
 * terpanjang yang cocok. Semua rute `/agents/*` (termasuk Flows `/agents/alur`,
 * grafik alur, Pengetahuan `/agents/pengetahuan`, dan Uji) menyorot Agent
 * Studio. `null` = tidak ada rail aktif (mis. `/dashboard`, yang diwakili logo).
 */
export function canonicalNavHref(pathname: string): string | null {
  const aliased = aliasTarget(pathname);
  if (aliased) return aliased;

  let best: string | null = null;
  for (const item of navItems) {
    if (matches(pathname, item.href)) {
      if (!best || item.href.length > best.length) best = item.href;
    }
  }
  if (best) return best;

  // Seluruh Agent Studio berbagi satu ikon rail.
  if (pathname === '/agents' || pathname.startsWith('/agents/')) return '/agents/config';
  return null;
}

export function isNavActive(href: string, pathname: string): boolean {
  return canonicalNavHref(pathname) === href;
}

/**
 * Item navigasi (termasuk dashboard) yang mewakili pathname. Dipakai untuk
 * judul header dan breadcrumb. Alias lama meminjam induknya supaya judul tidak
 * jatuh ke fallback merek.
 */
export function navItemForPath(pathname: string): NavItem | null {
  if (pathname === homeNavItem.href) return homeNavItem;
  for (const item of navItems) {
    if (item.href === pathname) return item;
  }

  let matched: NavItem | null = null;
  for (const item of navItems) {
    if (matches(pathname, item.href) && (!matched || item.href.length > matched.href.length)) {
      matched = item;
    }
  }
  if (matched) return matched;

  if (pathname === '/agents' || pathname.startsWith('/agents/')) {
    return navItems.find((item) => item.id === 'agents') ?? null;
  }

  const canonical = canonicalNavHref(pathname);
  if (!canonical) return null;
  if (canonical === homeNavItem.href) return homeNavItem;
  return navItems.find((item) => item.href === canonical) ?? null;
}

/** Label header/breadcrumb untuk pathname; null = pakai label halaman milik header. */
export function navLabelForPath(pathname: string, nav: CommonDict['nav']): string | null {
  const item = navItemForPath(pathname);
  return item ? navItemLabel(item, nav) : null;
}

/**
 * Key kamus untuk pathname. Basis Pengetahuan (`/agents/pengetahuan` dan
 * `/knowledge`) memakai key `knowledge`; seluruh `/agents/*` lain memakai key
 * `agents`. Tidak ada NavKey "flows" — label Flows memakai Agent Studio.
 */
export function navKeyForPath(pathname: string): NavKey | null {
  if (
    pathname === '/knowledge' ||
    pathname.startsWith('/knowledge/') ||
    pathname === '/agents/pengetahuan' ||
    pathname.startsWith('/agents/pengetahuan/')
  ) {
    return 'knowledge';
  }
  const item = navItemForPath(pathname);
  if (!item) return null;
  return item.key ?? null;
}

/**
 * Apakah rute ini punya contextual secondary pane (DESIGN.md §4).
 *
 * Universal 3-pane shell: setiap rute console yang terautentikasi (pathname
 * tidak kosong) menampilkan Panel 2 di samping rail — antrean Inbox, navigasi
 * Agent Studio, navigasi Settings, atau ringkasan setup/dashboard — tanpa tab
 * mendatar di bagian atas workspace.
 */
export function hasSecondaryPane(pathname: string): boolean {
  if (!pathname) return false;
  return true;
}

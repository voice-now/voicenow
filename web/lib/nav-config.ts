import type { LucideIcon } from 'lucide-react';
import {
  LayoutDashboard,
  Bot,
  Workflow,
  Megaphone,
  Inbox,
  Phone,
  CalendarDays,
  BarChart3,
  Settings,
  History,
} from 'lucide-react';

import type { NavKey } from '@/lib/i18n/dictionaries/common.id';

// Label hidup di kamus (t.common.nav) — di sini hanya key, supaya nav ikut bahasa UI.
export type NavItem = { key: NavKey; href: string; icon: LucideIcon };
export type NavGroup = {
  key: 'groupMain' | 'groupLainnya' | 'groupAgen' | 'groupOperasional' | 'groupKonfigurasi'
    | 'groupSettings' | 'groupPantau' | 'groupBentuk' | 'groupLayani' | 'groupKelola';
  items: NavItem[];
};

// INT-12 — nav sidebar sesuai docs/17 §8 (urutan = rujukan desain NAV).
// INT-17 — "Agen Saya" menunjuk /agents/config (halaman konfigurasi penuh INT-15);
// sebelumnya /dashboard sehingga Dashboard+Agen Saya aktif ganda.
// CR-02 — grup v2 (docs/16 v2 anatomi shell): Beranda / Agen / Operasional /
// Akun. Route lama TIDAK dihapus — hanya keanggotaan nav yang berubah; akses via
// RESERVED_ALIASES di bawah (mis. /operations, /call, /live tetap render).
// Grup v3 (docs/16 §4): Pantau bisnis / Bentuk agen / Layani pelanggan /
// Kelola akun. Key lama dipertahankan untuk kompatibilitas (admin tidak pakai navConfig).
export const navConfig: NavGroup[] = [
  {
    key: 'groupOperasional',
    items: [
      { key: 'dashboard', href: '/dashboard', icon: LayoutDashboard },
      { key: 'inbox', href: '/inbox', icon: Inbox },
      { key: 'calls', href: '/calls', icon: Phone },
      // "Permintaan" memakai /reservations: papan tiket = permintaan masuk.
      { key: 'reservations', href: '/reservations', icon: CalendarDays },
      { key: 'analytics', href: '/analytics', icon: BarChart3 },
      { key: 'automations', href: '/automations', icon: Workflow },
      { key: 'broadcasts', href: '/broadcasts', icon: Megaphone },
      { key: 'activity', href: '/activity', icon: History },
    ],
  },
  {
    // Agent Studio adalah satu pusat konfigurasi agen; Kanal & Meta, Integrasi,
    // serta Bantuan kini menyatu di dalam Pengaturan agar sidebar ringkas dan bebas duplikasi.
    key: 'groupKonfigurasi',
    items: [
      { key: 'agents', href: '/agents/config', icon: Bot },
      { key: 'settings', href: '/settings', icon: Settings },
    ],
  },
];

// Route yang tidak punya item nav sendiri tetapi harus menyorot item induknya.
// /knowledge = bagian dari Agen; /agents/* = Agen; /connect, /integrations, /help = bagian Pengaturan.
const NAV_ALIASES: Record<string, string[]> = {
  '/reservations': ['/operations', '/ops', '/tickets'],
  '/agents/config': ['/agents', '/knowledge'],
  '/settings': ['/connect', '/integrations', '/help'],
};

function matches(pathname: string, href: string): boolean {
  if (pathname === href) return true;
  if (href === '/dashboard') return false; // dashboard: exact only
  return pathname.startsWith(href + '/');
}

export function canonicalNavHref(pathname: string): string | null {
  for (const [href, aliases] of Object.entries(NAV_ALIASES)) {
    if (pathname === href || aliases.some((a) => pathname === a || pathname.startsWith(a + '/'))) {
      return href;
    }
  }
  const items = navConfig.flatMap((g) => g.items);
  let best: string | null = null;
  for (const item of items) {
    if (matches(pathname, item.href)) {
      if (!best || item.href.length > best.length) best = item.href;
    }
  }
  return best;
}

export function isNavActive(href: string, pathname: string): boolean {
  return canonicalNavHref(pathname) === href;
}

/** Key nav untuk breadcrumb — hanya halaman nav itu sendiri. Alias (mis. /operations)
 *  tidak meminjam label induknya; null = header memakai label halaman dari kamus. */
export function navKeyForPath(pathname: string): NavKey | null {
  const items = navConfig.flatMap((g) => g.items);
  return (items.find((i) => i.href === pathname) ?? items.find((i) => matches(pathname, i.href)))?.key ?? null;
}

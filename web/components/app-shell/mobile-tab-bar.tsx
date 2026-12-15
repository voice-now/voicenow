'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { isNavActive, navItemLabel, navItems, type NavId, type NavItem } from '@/lib/nav-config';
import { useT } from '@/lib/i18n/use-t';

// Empat tujuan kanonik yang sama dengan slim rail. `/calls` sengaja tidak ada:
// panggilan suara belum tersedia dan tidak boleh tampil seolah aktif. Flows dan
// Knowledge Base hidup di dalam Agent Studio, bukan tab terpisah. Urutan:
// Inbox · Agent Studio · Meta Setup · Settings.
const TAB_IDS: NavId[] = ['inbox', 'agents', 'setup', 'settings'];

const TABS: NavItem[] = TAB_IDS.flatMap((id) => {
  const item = navItems.find((navItem) => navItem.id === id);
  return item ? [item] : [];
});

/**
 * Bottom navigation console (mobile/tablet, ≤900px).
 *
 * Hanya dirender di dalam `ConsoleShell`, jadi auth, onboarding, dan admin tidak
 * pernah memakainya. Visibilitas diatur CSS (`.vn-mobile-tabbar`), bukan
 * breakpoint JS: SSR dan layar sentuh mendapat markup yang sama.
 *
 * `isNavActive` dipakai supaya alias route (mis. `/operations` untuk Inbox,
 * `/agents/alur` untuk Agent Studio) tetap menyorot tab induknya. Label berasal
 * dari `navConfig` + kamus, sehingga Meta Setup ikut punya label tanpa menambah
 * kunci kamus.
 */
export function MobileTabBar() {
  const pathname = usePathname() || '/dashboard';
  const { t } = useT();
  const labels = t.common.nav.bottomNav;
  const nav = t.common.nav;

  return (
    <nav className="vn-mobile-tabbar print:hidden" aria-label={labels.label} data-testid="mobile-tab-bar">
      {TABS.map((item) => {
        const Icon = item.icon;
        const active = isNavActive(item.href, pathname);
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? 'page' : undefined}
            data-active={active ? 'true' : 'false'}
            className="vn-mobile-tabbar__link"
          >
            <Icon size={19} aria-hidden />
            <span className="vn-mobile-tabbar__label">{navItemLabel(item, nav)}</span>
          </Link>
        );
      })}
    </nav>
  );
}

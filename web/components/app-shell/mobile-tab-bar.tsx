'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Bot, Inbox, LayoutDashboard, Phone, Settings, type LucideIcon } from 'lucide-react';
import { isNavActive } from '@/lib/nav-config';
import { useT } from '@/lib/i18n/use-t';

type TabKey = 'dashboard' | 'inbox' | 'calls' | 'agents' | 'settings';

// OPS-24 — lima tujuan utama console pada ≤900px. Label sengaja sama dengan
// rail (bukan sinonim baru), supaya tab dan sidebar tidak saling bertentangan.
// Ikon sama dengan navConfig.
const TABS: { key: TabKey; href: string; icon: LucideIcon }[] = [
  { key: 'dashboard', href: '/dashboard', icon: LayoutDashboard },
  { key: 'inbox', href: '/inbox', icon: Inbox },
  { key: 'calls', href: '/calls', icon: Phone },
  { key: 'agents', href: '/agents/config', icon: Bot },
  { key: 'settings', href: '/settings', icon: Settings },
];

/**
 * Bottom navigation console (mobile/tablet, ≤900px).
 *
 * Hanya dirender di dalam `ConsoleShell`, jadi auth, onboarding, dan admin tidak
 * pernah memakainya. Visibilitas diatur CSS (`.vn-mobile-tabbar`), bukan
 * breakpoint JS: SSR dan layar sentuh mendapat markup yang sama.
 *
 * `isNavActive` dipakai supaya alias route (mis. `/calls/<id>`, `/operations`
 * untuk Permintaan) tetap menyorot tab induknya. Label dari kamus i18n.
 */
export function MobileTabBar() {
  const pathname = usePathname() || '/dashboard';
  const { t } = useT();
  const labels = t.common.nav.bottomNav;

  return (
    <nav className="vn-mobile-tabbar print:hidden" aria-label={labels.label} data-testid="mobile-tab-bar">
      {TABS.map(({ key, href, icon: Icon }) => {
        const active = isNavActive(href, pathname);
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? 'page' : undefined}
            data-active={active ? 'true' : 'false'}
            className="vn-mobile-tabbar__link"
          >
            <Icon size={19} aria-hidden />
            <span className="vn-mobile-tabbar__label">{labels.items[key]}</span>
          </Link>
        );
      })}
    </nav>
  );
}

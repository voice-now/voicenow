'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Menu as MenuIcon, FlaskConical } from 'lucide-react';
import { CommandPalette } from '@/components/command-palette';
import { WaStatusChip } from '@/components/app-shell/wa-status-chip';
import { navKeyForPath } from '@/lib/nav-config';
import { useT } from '@/lib/i18n/use-t';

/**
 * Topbar console 52px (OPS-24).
 *
 * Isi: judul halaman aktif (bukan breadcrumb berlapis), satu pil status koneksi
 * yang jujur dari sistem nyata, pemicu pencarian cepat `⌘K`, dan satu aksi
 * sekunder `Uji agen`. Aksi akun (Keluar) sengaja tidak ada di sini; ia tinggal
 * di baris profil sidebar supaya tidak ada dua tombol akun.
 *
 * Di ≤900px judul mengecil dan pemicu cari menyusut menjadi tombol ikon 32
 * (kelas `.vn-search-trigger` + CSS) agar tidak menumpuk dengan pil status.
 */
export function AppHeader({
  onOpenDrawer,
  menuButtonRef,
}: {
  onOpenDrawer: () => void;
  menuButtonRef?: React.RefObject<HTMLButtonElement | null>;
}) {
  const { t } = useT();
  const pathname = usePathname() || '/dashboard';
  const offNav: Record<string, string> = {
    '/realtime': t.common.nav.pages.realtime,
    '/connect': t.common.nav.items.whatsapp,
    '/integrations': t.common.nav.items.whatsapp,
    '/help': t.common.nav.items.help,
    '/agents/alur': t.common.nav.items.agents,
    '/agents/uji': t.common.nav.items.agents,
    '/agents/flow': t.common.nav.items.agents,
    '/knowledge': t.common.nav.pages.knowledge,
  };
  const navKey = navKeyForPath(pathname);
  const detail = pathname.startsWith('/calls/') && pathname !== '/calls'
    ? t.common.nav.pages.callsDetail
    : pathname.startsWith('/billing/invoice/')
      ? t.common.nav.items.billing
      : null;
  const title = offNav[pathname] ?? detail ?? (navKey ? t.common.nav.items[navKey] : t.common.nav.fallback);

  return (
    <header data-testid="app-header" className="vn-top print:hidden">
      <button
        ref={menuButtonRef}
        type="button"
        className="vn-icon-btn vn-shell-toggle-mobile"
        aria-label={t.common.shell.openSidebar}
        aria-expanded={false}
        onClick={onOpenDrawer}
      >
        <MenuIcon size={17} aria-hidden />
      </button>

      <div className="vn-top-title">
        <h1 className="vn-top-title-text">{title}</h1>
      </div>

      <div className="vn-top-actions">
        <WaStatusChip />
        <CommandPalette />
        <Link href="/agents/uji" className="btn vn-top-secondary">
          <FlaskConical size={14} aria-hidden />
          <span className="vn-top-secondary-label">{t.common.shell.testAgent}</span>
        </Link>
      </div>
    </header>
  );
}

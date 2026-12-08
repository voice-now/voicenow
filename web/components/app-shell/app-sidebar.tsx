'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { ChevronsLeft, ChevronsRight, Gauge, LogOut } from 'lucide-react';
import { Logo } from '@/components/brand/logo';
import { useAgentMe, useBusinessSettings, useInboxQueue, useOpsState } from '@/lib/queries';
import { getSupabase } from '@/lib/supabase';
import { useRole } from '@/lib/use-role';
import { navConfig, isNavActive } from '@/lib/nav-config';
import { useT } from '@/lib/i18n/use-t';
import type { CommonDict } from '@/lib/i18n/dictionaries/common.id';
import { ApiError } from '@/lib/api';

/**
 * Rail navigasi console Operational.
 *
 * Struktur: header workspace 52 (sejajar topbar) berisi logo, nama bisnis, dan
 * kategori tenant nyata; nav dua grup berlabel (Operasional, Konfigurasi)
 * dengan hitungan antrean nyata; footer berisi satu baris tautan batas
 * pemakaian dan baris profil akun.
 *
 * A self-hosted install has no plan, credit balance or trial: the operator
 * configures hard usage limits with environment variables, so the rail only
 * points at the usage screen instead of drawing a balance.
 *
 * Sumber data kontrak produk: `useAgentMe` (identitas + status tenant),
 * `useBusinessSettings` (kategori), `useOpsState` (permintaan menunggu
 * konfirmasi), `useInboxQueue` (percakapan menunggu staf).
 *
 * Tombol Keluar hanya ada di baris profil supaya topbar tidak punya aksi akun
 * ganda. Hitungan badge dibulatkan ke "100+" ketika daftar server terpotong.
 */
const MAX_LISTED = 100;

function countLabel(count: number): string | undefined {
  if (count <= 0) return undefined;
  return count >= MAX_LISTED ? `${MAX_LISTED}+` : String(count);
}

function SidebarUsage({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useT();
  const shell = t.common.shell;
  const usageHref = '/dashboard#usage';
  return (
    <Link
      href={usageHref}
      className="vn-credit"
      data-testid="sidebar-usage-card"
      onClick={onNavigate}
    >
      <span className="vn-credit-top">
        <span className="inline-flex items-center gap-1.5">
          <Gauge size={13} aria-hidden />
          {shell.usageAndLimits}
        </span>
      </span>
      <span className="vn-credit-foot">
        <span>{shell.usageConfiguredByOperator}</span>
      </span>
    </Link>
  );
}

export function AppSidebar({
  collapsed = false,
  onNavigate,
  onToggleCollapse,
  showCollapseToggle = true,
}: {
  collapsed?: boolean;
  onNavigate?: () => void;
  onToggleCollapse?: () => void;
  showCollapseToggle?: boolean;
}) {
  const { t, locale } = useT();
  const pathname = usePathname() || '/dashboard';
  const router = useRouter();
  const { data: ops } = useOpsState();
  const { data: inboxQueue } = useInboxQueue();
  const nav = t.common.nav;
  const shell = t.common.shell;

  const openCount = ops?.open_tickets?.length ?? 0;
  const escalatedCount = ops?.escalated?.length ?? 0;
  const needConfirm = countLabel(openCount + escalatedCount);
  const inboxBadge = countLabel(inboxQueue ?? 0);

  const { role } = useRole();
  const [email, setEmail] = useState<string | null>(null);

  useEffect(() => {
    getSupabase()
      .auth.getSession()
      .then(({ data }) => setEmail(data.session?.user?.email ?? null))
      .catch(() => setEmail(null));
  }, []);

  // LF-029 — satu pemilik = satu bisnis; tanpa pemilih bisnis.
  const { data: business, isPending: businessLoading, error: businessError } = useAgentMe();
  const settings = useBusinessSettings();
  const noBusiness = businessError instanceof ApiError && businessError.status === 403;
  const businessName = business?.name ?? (businessLoading ? shell.loading : shell.noBusiness);
  const vertical = settings.data?.vertical ?? null;
  const categoryLabel = vertical ? (t.common.vertical as Record<string, string>)[vertical] ?? vertical : null;

  const initials = (email ?? '').slice(0, 2).toUpperCase() || 'VN';
  const roleLabel = role === 'owner' ? shell.roleOwner : role === 'staff' ? shell.roleStaff : null;
  const profileName = email ? email.split('@')[0] : shell.switchWorkspace;

  async function handleLogout() {
    try {
      await getSupabase().auth.signOut({ scope: 'local' });
    } finally {
      router.push('/login');
      router.refresh();
    }
  }

  const badgeFor = (key: string): string | undefined =>
    key === 'inbox' ? inboxBadge : key === 'reservations' ? needConfirm : undefined;

  return (
    <aside
      data-testid="app-sidebar"
      className="vn-side"
      data-collapsed={collapsed ? 'true' : 'false'}
      aria-label={nav.bottomNav.label}
    >
      {/* Header workspace 52: logo VoiceNow bersih + tombol ciutkan. */}
      <div className="vn-side-head">
        <Link href="/dashboard" className="vn-brand" aria-label={nav.fallback} onClick={onNavigate}>
          {collapsed ? (
            <Logo variant="symbol" tone="white" className="h-7 w-7 shrink-0 object-contain" />
          ) : (
            <Logo tone="white" className="h-6 w-auto max-w-[132px] shrink-0 object-contain" />
          )}
        </Link>
        <div className="vn-side-head-actions">
          {showCollapseToggle && onToggleCollapse && (
            <button
              type="button"
              className="vn-icon-btn vn-icon-btn--sm"
              aria-label={collapsed ? shell.expandSidebar : shell.collapseSidebar}
              aria-expanded={!collapsed}
              onClick={onToggleCollapse}
            >
              {collapsed ? <ChevronsRight size={15} aria-hidden /> : <ChevronsLeft size={15} aria-hidden />}
            </button>
          )}
        </div>
      </div>

      {!collapsed && (
        <div className="vn-ws-strip">
          <span className="vn-ws-name" title={businessName}>{businessName}</span>
          <span className="vn-ws-meta">
            <span className="vn-ws-cat">{noBusiness ? shell.createBusiness : categoryLabel ?? shell.statusDraft}</span>
          </span>
        </div>
      )}

      <nav className="vn-nav" aria-label={nav.bottomNav.label}>
        {navConfig.map((group) => (
          <div className="vn-nav-group" key={group.key}>
            {!collapsed && (
              <span className="vn-nav-group-label">
                {(nav as unknown as Record<string, string>)[group.key]}
              </span>
            )}
            {group.items.map((item) => {
              const Icon = item.icon;
              const active = isNavActive(item.href, pathname);
              const badge = badgeFor(item.key);
              const label = nav.items[item.key];
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className="vn-nav-link"
                  aria-current={active ? 'page' : undefined}
                  title={collapsed ? label : undefined}
                  onClick={onNavigate}
                >
                  <Icon size={17} aria-hidden className="vn-nav-ico" />
                  {!collapsed && <span className="vn-nav-label">{label}</span>}
                  {!collapsed && badge && <span className="vn-nav-badge">{badge}</span>}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="vn-side-foot">
        {!collapsed && (
          <SidebarUsage onNavigate={onNavigate} />
        )}

        <div className="vn-profile">
          <span className="vn-avatar" aria-hidden>{initials}</span>
          {!collapsed && (
            <span className="vn-profile-body">
              <span className="vn-profile-name" title={email ?? undefined}>{profileName}</span>
              <span className="vn-profile-role">{roleLabel ?? (locale === 'en' ? 'Account' : 'Akun')}</span>
            </span>
          )}
          <button
            type="button"
            className="vn-icon-btn"
            style={{ marginInlineStart: 'auto' }}
            aria-label={shell.logout}
            onClick={handleLogout}
          >
            <LogOut size={15} aria-hidden />
          </button>
        </div>
      </div>
    </aside>
  );
}

export type SidebarDict = CommonDict;

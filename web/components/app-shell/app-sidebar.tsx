'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { ChevronsLeft, ChevronsRight, LogOut } from 'lucide-react';
import { Logo } from '@/components/brand/logo';
import { useAgentMe, useBusinessSettings, useCredits, useInboxQueue, useOpsState, useQuota } from '@/lib/queries';
import { planPhase, type PlanPhase } from '@/lib/plan-status';
import { TRIAL_D24 } from '@/lib/d24';
import { getSupabase } from '@/lib/supabase';
import { useRole } from '@/lib/use-role';
import { navConfig, isNavActive } from '@/lib/nav-config';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import type { CommonDict } from '@/lib/i18n/dictionaries/common.id';
import { ApiError } from '@/lib/api';

/**
 * Rail navigasi console Operational.
 *
 * Struktur mengikuti prototype Desember 2026: header workspace 52 (sejajar
 * topbar) berisi logo, nama bisnis, kategori, dan paket aktif dari tenant nyata;
 * nav dua grup berlabel (Operasional, Konfigurasi) dengan hitungan antrean nyata;
 * footer berisi meter sisa kredit dan baris profil akun.
 *
 * Sumber data tetap kontrak produk: `useAgentMe` (identitas + status tenant),
 * `useBusinessSettings` (kategori), `useCredits`/`useQuota` (paket + kredit),
 * `useOpsState` (permintaan menunggu konfirmasi), `useInboxQueue` (percakapan
 * menunggu staf). Tidak ada angka contoh; keadaan gagal ditampilkan jujur.
 *
 * Tombol Keluar hanya ada di baris profil supaya topbar tidak punya aksi akun
 * ganda. Hitungan badge dibulatkan ke "100+" ketika daftar server terpotong.
 */
const MAX_LISTED = 100;

function countLabel(count: number): string | undefined {
  if (count <= 0) return undefined;
  return count >= MAX_LISTED ? `${MAX_LISTED}+` : String(count);
}

function SidebarCredit({
  credits,
  quota,
  phase,
  hasBusiness,
  businessLoading,
  onNavigate,
}: {
  credits: ReturnType<typeof useCredits>;
  quota: ReturnType<typeof useQuota>;
  phase: PlanPhase | null;
  hasBusiness: boolean;
  businessLoading: boolean;
  onNavigate?: () => void;
}) {
  const { t } = useT();
  const pathname = usePathname();
  const fmt = useFmt();
  const shell = t.common.shell;
  const balance = credits.data;
  const zeroBalance = balance != null && balance.remaining <= 0;
  const loading = businessLoading || (hasBusiness && !credits.isError
    && (credits.isPending || (zeroBalance && quota.isPending)));

  if (loading || credits.isError || !balance || (zeroBalance && balance.allocated <= 0 && !phase)) {
    return (
      <div className="vn-credit" data-testid="sidebar-credit-card" data-state={loading ? 'loading' : 'unavailable'}>
        <span className="vn-credit-caption" role="status">
          {loading ? shell.creditLoading : shell.creditUnavailable}
        </span>
        {!loading && hasBusiness && (
          <button type="button" className="vn-credit-action" onClick={() => {
            void credits.refetch();
            if (!phase) void quota.refetch();
          }}>
            {t.common.state.retry}
          </button>
        )}
      </div>
    );
  }

  const emptyPlan = balance.remaining === 0 && balance.allocated <= 0;
  const status = zeroBalance && phase === 'ended' ? 'ended'
    : emptyPlan && (phase === 'not_started' || phase === 'no_plan') ? phase
    : null;
  if (status) {
    const unconnected = status === 'not_started';
    const title = unconnected ? shell.trialQuotaLabel
      : status === 'ended' ? t.common.plan.endedTitle : t.account.billing.current.noPlan;
    if (unconnected) {
      const inner = (
        <>
          <span className="vn-credit-top">
            <span>{title}</span>
            <span className="vn-credit-value">{fmt.num(TRIAL_D24.credits)}</span>
          </span>
          <span className="vn-credit-track" aria-hidden>
            <span className="vn-credit-fill" data-pending="true" style={{ width: '0%' }} />
          </span>
          <span className="vn-credit-foot">
            <span>{shell.waNotConnectedShort}</span>
            {pathname !== '/connect' && (
              <span className="vn-credit-action">{shell.connectShort}</span>
            )}
          </span>
        </>
      );
      if (pathname === '/connect') {
        return (
          <div className="vn-credit" data-testid="sidebar-credit-card" data-state={status}>
            {inner}
          </div>
        );
      }
      return (
        <Link href="/connect" className="vn-credit" data-testid="sidebar-credit-card" data-state={status} onClick={onNavigate}>
          {inner}
        </Link>
      );
    }
    return (
      <Link href="/billing" className="vn-credit"
        data-testid="sidebar-credit-card" data-state={status} onClick={onNavigate}>
        <span className="vn-credit-heading">{title}</span>
        <span className="vn-credit-action">
          {t.common.trialBanner.choosePlan}
        </span>
      </Link>
    );
  }

  const title = zeroBalance
    ? (phase === 'trial' ? shell.trialCreditExhausted : shell.creditExhausted)
    : shell.creditRemaining;
  const topUp = zeroBalance && phase === 'paid';
  const action = topUp ? shell.creditTopUp
    : zeroBalance && phase === 'trial' ? t.common.trialBanner.choosePlan : shell.viewBilling;
  // The meter describes plan capacity. A pooled balance with extra grants has
  // its own number and must not be drawn as a proportion of the plan alone.
  const showMeter = balance.allocated > 0
    && balance.topupRemaining <= 0 && balance.remaining <= balance.allocated;
  const pct = showMeter ? Math.max(0, Math.round((balance.remaining / balance.allocated) * 100)) : 0;
  const detail = balance.topupRemaining > 0
    ? shell.creditIncludesTopup.replace('{credits}', fmt.num(balance.topupRemaining))
    : showMeter ? shell.creditFrom.replace('{credits}', fmt.num(balance.allocated)) : null;
  return (
    <Link href={topUp ? '/billing#topup-credits' : '/billing'} className="vn-credit"
      data-testid="sidebar-credit-card" data-state={zeroBalance ? 'exhausted' : 'balance'} onClick={onNavigate}>
      <span className="vn-credit-top">
        <span>{title}</span>
        <span className="vn-credit-value">{fmt.num(balance.remaining)}</span>
      </span>
      {showMeter && (
        <span className="vn-credit-track" aria-hidden>
          <span className="vn-credit-fill" data-low={pct <= 20} style={{ width: `${pct}%` }} />
        </span>
      )}
      <span className="vn-credit-foot">
        {detail && <span className="vn-tnum">{detail}</span>}
        <span className="vn-credit-action">{action}</span>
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
  const quota = useQuota();
  const credits = useCredits();
  const phase = quota.isError ? null : planPhase(quota.data, quota.dataUpdatedAt);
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
  const planName = phase === 'paid' ? quota.data?.plan_code?.toUpperCase() : phase === 'trial' ? 'Trial' : null;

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
      {/* Header workspace 52: logo VoiceNow bersih + badge paket + tombol ciutkan. */}
      <div className="vn-side-head">
        <Link href="/dashboard" className="vn-brand" aria-label={nav.fallback} onClick={onNavigate}>
          {collapsed ? (
            <Logo variant="symbol" tone="white" className="h-7 w-7 shrink-0 object-contain" />
          ) : (
            <Logo tone="white" className="h-6 w-auto max-w-[132px] shrink-0 object-contain" />
          )}
        </Link>
        <div className="vn-side-head-actions">
          {!collapsed && planName ? <span className="vn-ws-plan">{planName}</span> : null}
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
          <SidebarCredit credits={credits} quota={quota} phase={phase} hasBusiness={!!business?.tenant_id}
            businessLoading={businessLoading} onNavigate={onNavigate} />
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

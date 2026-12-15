'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { LogOut } from 'lucide-react';

import { useAgentMe, useInboxQueue } from '@/lib/queries';
import { getSupabase } from '@/lib/supabase';
import { navConfig, navItemLabel, navItems, isNavActive } from '@/lib/nav-config';
import { useT } from '@/lib/i18n/use-t';
import type { CommonDict } from '@/lib/i18n/dictionaries/common.id';
import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip';
import { Logo } from '@/components/brand/logo';
import { cn } from '@/lib/utils';

/**
 * Navigasi console — 58px slim icon rail (DESIGN.md §4) dan drawer mobile.
 *
 * Rail memuat empat tujuan kanonik (`navConfig`) sebagai ikon 38px di atas
 * `bg-muted`, dengan shadcn `Tooltip` sebagai label hover. Tile logo VoiceNow
 * memakai latar hitam `bg-foreground` (Zinc 950) di rail maupun drawer. Flows
 * dan Knowledge Base hidup di dalam Agent Studio, bukan ikon rail terpisah.
 * Route lama tidak pernah dirender di sini; lihat `lib/nav-config.ts` untuk
 * aliasnya.
 *
 * `variant="drawer"` dipakai di dalam shadcn `Sheet` ≤900px: baris penuh
 * ikon + label agar target sentuh tetap nyaman, bukan ikon sempit.
 *
 * Badge Inbox adalah jumlah antrean nyata (`useInboxQueue`) dan memakai
 * `tabular-nums` supaya angka tidak menggeser tata letak.
 */
const MAX_LISTED = 100;

function countLabel(count: number): string | undefined {
  if (count <= 0) return undefined;
  return count >= MAX_LISTED ? `${MAX_LISTED}+` : String(count);
}

const RAIL_ITEM_BASE =
  'relative inline-flex h-[38px] w-[38px] shrink-0 items-center justify-center rounded-[8px] border ' +
  'transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2';

const RAIL_ITEM_ACTIVE =
  'border-[hsl(var(--accent-border,var(--vn-accent-line)))] bg-accent text-primary';

const RAIL_ITEM_IDLE =
  'border-transparent text-muted-foreground hover:bg-accent hover:text-foreground';

function QueueBadge({ count }: { count?: string }) {
  if (!count) return null;
  return (
    <span
      aria-hidden
      className="pointer-events-none absolute -right-1 -top-1 inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-semibold leading-none tabular-nums text-primary-foreground"
    >
      {count}
    </span>
  );
}

export function AppSidebar({
  variant = 'rail',
  onNavigate,
}: {
  variant?: 'rail' | 'drawer';
  onNavigate?: () => void;
}) {
  const { t, locale } = useT();
  const pathname = usePathname() || '/dashboard';
  const router = useRouter();
  const nav = t.common.nav;
  const shell = t.common.shell;
  const { data: inboxQueue } = useInboxQueue();
  const inboxBadge = countLabel(inboxQueue ?? 0);

  const { data: business, isPending: businessLoading, error: businessError } = useAgentMe();
  const businessName = business?.name ?? (businessLoading ? shell.loading : shell.noBusiness);
  const [email, setEmail] = useState<string | null>(null);

  useEffect(() => {
    getSupabase()
      .auth.getSession()
      .then(({ data }) => setEmail(data.session?.user?.email ?? null))
      .catch(() => setEmail(null));
  }, []);

  const initials = (email ?? '').slice(0, 2).toUpperCase() || 'VN';
  const accountLabel = email ?? (locale === 'en' ? 'Account' : 'Akun');

  async function handleLogout() {
    try {
      await getSupabase().auth.signOut({ scope: 'local' });
    } finally {
      router.push('/login');
      router.refresh();
    }
  }

  if (variant === 'drawer') {
    return (
      <aside
        data-testid="app-sidebar-drawer"
        aria-label={nav.bottomNav.label}
        className="vn-console flex h-full w-full flex-col bg-card text-foreground"
      >
        <div className="flex items-center gap-3 border-b border-border py-3 pl-4 pr-12">
          <span
            aria-hidden
            className="inline-flex h-[38px] w-[38px] shrink-0 items-center justify-center rounded-[8px] bg-foreground"
          >
            <Logo variant="symbol" tone="white" className="h-5 w-5 object-contain" />
          </span>
          <span className="min-w-0">
            <span className="block truncate text-sm font-semibold" title={businessName}>{businessName}</span>
            <span className="block truncate text-xs text-muted-foreground">
              {businessError ? shell.createBusiness : nav.fallback}
            </span>
          </span>
        </div>

        <nav className="flex-1 overflow-y-auto p-2" aria-label={nav.bottomNav.label}>
          {navConfig.map((group) => (
            <div key={group.key} className="mb-3 flex flex-col gap-0.5 last:mb-0">
              {group.items.map((item) => {
                const Icon = item.icon;
                const active = isNavActive(item.href, pathname);
                const label = navItemLabel(item, nav);
                const badge = item.id === 'inbox' ? inboxBadge : undefined;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={onNavigate}
                    aria-current={active ? 'page' : undefined}
                    className={cn(
                      'flex min-h-10 items-center gap-3 rounded-[8px] border border-transparent px-3 text-sm font-medium',
                      'transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
                      active
                        ? 'border-[hsl(var(--accent-border,var(--vn-accent-line)))] bg-accent text-primary'
                        : 'text-muted-foreground hover:bg-muted hover:text-foreground',
                    )}
                  >
                    <Icon size={17} aria-hidden className="shrink-0" />
                    <span className="truncate">{label}</span>
                    {badge && (
                      <span className="ml-auto inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-primary px-1.5 text-[11px] font-semibold tabular-nums text-primary-foreground">
                        {badge}
                      </span>
                    )}
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="flex items-center gap-2 border-t border-border p-2">
          <span
            aria-hidden
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-border bg-muted text-[11px] font-semibold text-foreground"
          >
            {initials}
          </span>
          <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground" title={accountLabel}>
            {accountLabel}
          </span>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-9 w-9 shrink-0 text-muted-foreground"
            aria-label={shell.logout}
            onClick={handleLogout}
          >
            <LogOut size={15} aria-hidden />
          </Button>
        </div>
      </aside>
    );
  }

  return (
    <TooltipProvider delayDuration={200}>
      <aside
        data-testid="app-sidebar"
        aria-label={nav.bottomNav.label}
        className="hidden w-[58px] shrink-0 flex-col items-center border-r border-border bg-muted py-3 min-[901px]:flex print:hidden"
      >
        <Tooltip>
          <TooltipTrigger asChild>
            <Link
              href="/dashboard"
              onClick={onNavigate}
              className="mb-2 inline-flex h-[38px] w-[38px] shrink-0 items-center justify-center rounded-[8px] bg-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              <Logo variant="symbol" tone="white" className="h-5 w-5 object-contain" />
              <span className="sr-only">Voice Now: {nav.fallback}</span>
            </Link>
          </TooltipTrigger>
          <TooltipContent side="right">{nav.items.dashboard}</TooltipContent>
        </Tooltip>

        <nav className="flex w-full flex-1 flex-col items-center gap-1" aria-label={nav.bottomNav.label}>
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = isNavActive(item.href, pathname);
            const label = navItemLabel(item, nav);
            const badge = item.id === 'inbox' ? inboxBadge : undefined;
            return (
              <Tooltip key={item.href}>
                <TooltipTrigger asChild>
                  <Link
                    href={item.href}
                    onClick={onNavigate}
                    aria-current={active ? 'page' : undefined}
                    aria-label={badge ? `${label}, ${badge}` : label}
                    className={cn(RAIL_ITEM_BASE, active ? RAIL_ITEM_ACTIVE : RAIL_ITEM_IDLE)}
                  >
                    <Icon size={17} aria-hidden />
                    <QueueBadge count={badge} />
                  </Link>
                </TooltipTrigger>
                <TooltipContent side="right" sideOffset={8}>
                  {label}
                </TooltipContent>
              </Tooltip>
            );
          })}
        </nav>

        <div className="mt-2 flex w-full flex-col items-center gap-1 border-t border-border pt-2">
          <Tooltip>
            <TooltipTrigger asChild>
              <Link
                href="/settings"
                onClick={onNavigate}
                className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-border bg-card text-[11px] font-semibold text-foreground transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
              >
                {initials}
                <span className="sr-only"> {accountLabel}</span>
              </Link>
            </TooltipTrigger>
            <TooltipContent side="right" sideOffset={8}>{accountLabel}</TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="h-8 w-8 text-muted-foreground"
                aria-label={shell.logout}
                onClick={handleLogout}
              >
                <LogOut size={15} aria-hidden />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="right" sideOffset={8}>{shell.logout}</TooltipContent>
          </Tooltip>
        </div>
      </aside>
    </TooltipProvider>
  );
}

export type SidebarDict = CommonDict;

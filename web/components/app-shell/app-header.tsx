'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { FlaskConical, Menu as MenuIcon, PanelLeftClose, PanelLeftOpen } from 'lucide-react';

import { CommandPalette } from '@/components/command-palette';
import { WaStatusChip } from '@/components/app-shell/wa-status-chip';
import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { navLabelForPath } from '@/lib/nav-config';
import type { NavKey } from '@/lib/i18n/dictionaries/common.id';
import { useT } from '@/lib/i18n/use-t';

/**
 * Header workspace compact 48px — DESIGN.md §4 pane ketiga.
 *
 * Isi: pemicu drawer mobile, judul halaman (breadcrumb ringkas), pil status
 * koneksi yang jujur, toggle contextual pane (`⌘B`), pencarian `⌘K`, dan satu
 * aksi sekunder `Uji agen`. Di ≤900px tombol drawer muncul, tombol toggle pane
 * hilang (pane tidak dirender di mobile), dan label aksi menyusut.
 */
export function AppHeader({
  onOpenDrawer,
  drawerOpen = false,
  menuButtonRef,
  canToggleSecondaryPane = false,
  secondaryPaneOpen = true,
  onToggleSecondaryPane,
}: {
  onOpenDrawer: () => void;
  drawerOpen?: boolean;
  menuButtonRef?: React.RefObject<HTMLButtonElement | null>;
  canToggleSecondaryPane?: boolean;
  secondaryPaneOpen?: boolean;
  onToggleSecondaryPane?: () => void;
}) {
  const { t } = useT();
  const nav = t.common.nav;
  const pathname = usePathname() || '/dashboard';

  // Route lama tetap bisa dibuka langsung; judulnya memakai label halaman yang
  // jujur, bukan label induk nav (route ini tidak muncul di rail).
  const hiddenPageLabels: Record<string, NavKey> = {
    '/calls': 'calls',
    '/call': 'calls',
    '/live': 'calls',
    '/broadcasts': 'broadcasts',
    '/reservations': 'reservations',
    '/operations': 'reservations',
    '/ops': 'reservations',
    '/tickets': 'reservations',
    '/analytics': 'analytics',
    '/automations': 'automations',
    '/activity': 'activity',
    // Flows tetap di Agent Studio; pengetahuan memakai label Knowledge Base.
    '/agents/alur': 'agents',
    '/agents/pengetahuan': 'knowledge',
    '/knowledge': 'knowledge',
    '/connect': 'whatsapp',
    '/integrations': 'integrations',
    '/help': 'help',
  };
  const hiddenKey = hiddenPageLabels[pathname];
  const detail = pathname.startsWith('/calls/') && pathname !== '/calls'
    ? nav.pages.callsDetail
    : pathname === '/realtime' ? nav.pages.realtime : null;
  const title = detail ?? (hiddenKey ? nav.items[hiddenKey] : null) ?? navLabelForPath(pathname, nav) ?? nav.fallback;
  const paneToggleLabel = secondaryPaneOpen ? 'Collapse side panel' : 'Expand side panel';

  return (
    <header
      data-testid="app-header"
      className="flex h-12 shrink-0 items-center gap-2 border-b border-border bg-card px-3 sm:px-4 max-[900px]:sticky max-[900px]:top-0 max-[900px]:z-30 print:hidden"
    >
      <Button
        ref={menuButtonRef}
        type="button"
        variant="ghost"
        size="icon"
        className="vn-shell-toggle-mobile h-9 w-9 shrink-0"
        aria-label={t.common.shell.openSidebar}
        aria-expanded={drawerOpen}
        onClick={onOpenDrawer}
      >
        <MenuIcon size={17} aria-hidden />
      </Button>

      <div className="min-w-0 flex-1">
        <h1 className="truncate text-[15px] font-semibold leading-tight tracking-[-0.01em]">{title}</h1>
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <WaStatusChip />

        {canToggleSecondaryPane && onToggleSecondaryPane && (
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="hidden h-8 w-8 text-muted-foreground min-[901px]:inline-flex"
                aria-label={paneToggleLabel}
                aria-expanded={secondaryPaneOpen}
                onClick={onToggleSecondaryPane}
              >
                {secondaryPaneOpen
                  ? <PanelLeftClose size={16} aria-hidden />
                  : <PanelLeftOpen size={16} aria-hidden />}
              </Button>
            </TooltipTrigger>
            <TooltipContent side="bottom">{`${paneToggleLabel} ⌘B`}</TooltipContent>
          </Tooltip>
        )}

        <CommandPalette />

        <Button asChild variant="outline" size="sm" className="h-8 w-8 p-0 sm:w-auto sm:px-3">
          <Link href="/agents/uji" aria-label={t.common.shell.testAgent}>
            <FlaskConical size={14} aria-hidden />
            <span className="hidden sm:inline">{t.common.shell.testAgent}</span>
          </Link>
        </Button>
      </div>
    </header>
  );
}

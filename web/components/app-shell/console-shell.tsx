'use client';

import { useEffect, useRef, useState } from 'react';
import { usePathname } from 'next/navigation';
import { useQuery } from '@tanstack/react-query';
import { getSupabase } from '@/lib/supabase';
import { fetchTeamSelf } from '@/lib/team';
import { hasSecondaryPane } from '@/lib/nav-config';
import { StaffConsole } from './staff-console';
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { AppSidebar } from '@/components/app-shell/app-sidebar';
import { AppHeader } from '@/components/app-shell/app-header';
import { MobileTabBar } from '@/components/app-shell/mobile-tab-bar';
import { SecondaryPane } from '@/components/app-shell/secondary-pane';
import { InboxWorkspaceProvider } from '@/components/inbox/inbox-workspace-store';
import { SupportWidget } from '@/components/support/support-widget';

/** Ambang shell tunggal (OPS-24). >900px = rail 58 + pane kontekstual + workspace. */
const SHELL_BREAKPOINT = '(min-width: 901px)';

/**
 * Cangkang console — universal 3-pane minimalist SaaS (DESIGN.md §4).
 *
 * Desktop (>900px):
 * 1. `58px` slim icon rail (`AppSidebar`) di kiri dengan tile logo hitam.
 * 2. Contextual secondary pane (`SecondaryPane`) di semua rute console:
 *    antrean Inbox 300px, atau `AgentsNavPane` / `SettingsNavPane` /
 *    `OverviewNavPane` 248px. Pane diciutkan/dibuka dengan `⌘B` / `Ctrl+B`.
 * 3. Workspace `1fr`: header 48px + kolom `.vn-main` penuh selebar Panel 3
 *    (`max-width: none`) yang menggulir sendiri. `/inbox` (beserta turunannya)
 *    dan `/agents/alur/graf` merender flush edge-to-edge tanpa padding kartu
 *    di `.vn-main-inner--flush`.
 *
 * Whole authenticated tree (SecondaryPane + main) is wrapped in
 * `InboxWorkspaceProvider active={isInboxRoute}` so Panel 2 `InboxQueuePane`
 * and Panel 3 `InboxPage` share live selection/filter state without polling
 * Inbox endpoints on non-inbox routes.
 *
 * ≤900px: rail pindah ke shadcn `Sheet` (`280px`) dari tombol menu di header,
 * navigasi utama pindah ke `MobileTabBar` (64 + safe area). Tambah/lebar
 * dijalankan CSS, bukan JS, supaya tidak ada kedipan rail saat hidrasi.
 *
 * Perilaku yang dipertahankan: AuthGate/StaffConsole, `data-testid` shell,
 * cetak (rail/pane/header disembunyikan), dan SupportWidget.
 */
export function ConsoleShell({ children }: { children: React.ReactNode }) {
  const team = useQuery({ queryKey: ['team-self'], queryFn: fetchTeamSelf, retry: false, refetchOnWindowFocus: true });
  const pathname = usePathname() || '';
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [paneCollapsed, setPaneCollapsed] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement | null>(null);
  const secondaryRoute = hasSecondaryPane(pathname);
  const isInboxRoute = pathname === '/inbox' || pathname.startsWith('/inbox/');

  // Sheet adalah navigasi ≤900px. Bila viewport melewati ambang itu saat drawer
  // terbuka, tutup supaya overlay tidak menutupi rail desktop.
  useEffect(() => {
    const mq = window.matchMedia(SHELL_BREAKPOINT);
    const closeOnDesktop = () => { if (mq.matches) setDrawerOpen(false); };
    mq.addEventListener('change', closeOnDesktop);
    return () => mq.removeEventListener('change', closeOnDesktop);
  }, []);

  // ⌘B / Ctrl+B: ciutkan/buka contextual pane, hanya pada route yang punya pane.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.altKey) return;
      if (event.key.toLowerCase() !== 'b') return;
      if (!secondaryRoute) return;
      event.preventDefault();
      setPaneCollapsed((value) => !value);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [secondaryRoute]);

  const workspaceRoute =
    isInboxRoute ||
    pathname === '/agents/alur/graf' ||
    pathname.startsWith('/agents/alur/graf/');

  if (team.isPending) return <p role="status" className="p-5">{'Checking workspace access…'}</p>;
  if (team.isError) return <div className="mx-auto max-w-md space-y-4 p-6">
    <p role="alert">{'Workspace access could not be verified.'}</p>
    <button className="min-h-11 underline" onClick={() => void team.refetch()}>{'Try again'}</button>
    <button className="ml-4 min-h-11 underline" onClick={async () => {
      if (!(await getSupabase().auth.signOut()).error) window.location.assign('/login');
    }}>{'Sign out'}</button>
  </div>;
  if (!team.data?.actor) return <div className="mx-auto max-w-md space-y-3 p-6">
    <p>{'This account has no active business access.'}</p>
    <a className="inline-flex min-h-11 items-center underline" href="/team-access">{'Check invitations'}</a>
  </div>;
  if (team.data.actor.role === 'staff') return <StaffConsole>{children}</StaffConsole>;
  return (
    <div className="vn-console vn-shell print:!block print:!bg-white">
      <AppSidebar />

      <Sheet open={drawerOpen} onOpenChange={setDrawerOpen}>
        <SheetContent
          side="left"
          className="w-[280px] p-0 shadow-none sm:max-w-[280px]"
          onCloseAutoFocus={(event) => {
            // Escape/backdrop menutup drawer; fokus kembali ke pemicu keyboard.
            event.preventDefault();
            menuButtonRef.current?.focus();
          }}
        >
          <SheetHeader className="sr-only">
            <SheetTitle>Navigation</SheetTitle>
          </SheetHeader>
          <AppSidebar variant="drawer" onNavigate={() => setDrawerOpen(false)} />
        </SheetContent>
      </Sheet>

      <InboxWorkspaceProvider active={isInboxRoute}>
        <div className="flex min-h-0 min-w-0 flex-1">
          {secondaryRoute && <SecondaryPane pathname={pathname} collapsed={paneCollapsed} />}
          <div className="vn-shell-main">
            <AppHeader
              onOpenDrawer={() => setDrawerOpen(true)}
              drawerOpen={drawerOpen}
              menuButtonRef={menuButtonRef}
              canToggleSecondaryPane={secondaryRoute}
              secondaryPaneOpen={!paneCollapsed}
              onToggleSecondaryPane={() => setPaneCollapsed((value) => !value)}
            />
            <main className="vn-main print:!bg-white">
              <div className={workspaceRoute ? 'vn-main-inner vn-main-inner--flush' : 'vn-main-inner'}>{children}</div>
            </main>
          </div>
        </div>
      </InboxWorkspaceProvider>

      <MobileTabBar />
      {/* EMPTY-STATE-20261117: chat support di semua halaman konsol. */}
      <SupportWidget />
    </div>
  );
}

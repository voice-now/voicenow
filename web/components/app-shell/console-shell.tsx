'use client';

import { useEffect, useRef, useState } from 'react';
import { usePathname } from 'next/navigation';
import { useQuery } from '@tanstack/react-query';
import { getSupabase } from '@/lib/supabase';
import { fetchTeamSelf } from '@/lib/team';
import { StaffConsole } from './staff-console';
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { AppSidebar } from '@/components/app-shell/app-sidebar';
import { AppHeader } from '@/components/app-shell/app-header';
import { MobileTabBar } from '@/components/app-shell/mobile-tab-bar';
import { SupportWidget } from '@/components/support/support-widget';

/** Ambang shell tunggal (OPS-24). Sebelumnya 1024; prototype Operational
 *  memakai 900, sehingga tablet 901–1024 tetap mendapat rail penuh. */
const SHELL_BREAKPOINT = '(min-width: 901px)';

/**
 * Cangkang console.
 *
 * OPS-24 (Desember 2026) — shell Operational:
 * - >900px: rail putih 236 (ciut 68) dengan header workspace 52, topbar 52,
 *   konten maksimal 1320 dengan gutter 20. Kolom utama yang menggulir
 *   (`.vn-main`), bukan dokumen; satu-satunya `sticky` adalah topbar pada
 *   ≤900px.
 * - ≤900px: rail pindah ke sheet dari kiri; navigasi utama pindah ke
 *   `MobileTabBar` (64 + safe area). Sheet menutup lewat backdrop dan Escape,
 *   dan fokus kembali ke tombol menu setelah tertutup.
 *
 * Ambang dijalankan CSS, bukan breakpoint grid (lg = 992), supaya
 * hanya ada satu ambang dan tidak ada kedipan rail desktop saat hidrasi.
 *
 * Perilaku yang dipertahankan:
 * - `data-testid="app-sidebar"` tetap `<aside>` (dipakai tes).
 * - Cetak: rail/bottom nav disembunyikan, kanvas putih.
 * - AuthGate dan SupportWidget tetap dipasang di tempatnya. A self-hosted
 *   install has no trial or plan, so the shell renders no status banner.
 */
export function ConsoleShell({ children }: { children: React.ReactNode }) {
  const team = useQuery({ queryKey: ['team-self'], queryFn: fetchTeamSelf, retry: false, refetchOnWindowFocus: true });
  const [collapsed, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement | null>(null);

  // Sheet adalah navigasi ≤900px. Bila viewport melewati ambang itu saat drawer
  // terbuka, tutup supaya overlay tidak menutupi rail desktop.
  useEffect(() => {
    const mq = window.matchMedia(SHELL_BREAKPOINT);
    const closeOnDesktop = () => { if (mq.matches) setDrawerOpen(false); };
    mq.addEventListener('change', closeOnDesktop);
    return () => mq.removeEventListener('change', closeOnDesktop);
  }, []);

  const workspaceRoute = (usePathname() || '') === '/agents/alur/graf';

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
      <AppSidebar
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((value) => !value)}
      />

      <Sheet open={drawerOpen} onOpenChange={setDrawerOpen}>
        <SheetContent
          side="left"
          className="vn-drawer-side w-[280px] p-0 sm:max-w-[280px]"
          onCloseAutoFocus={(event) => {
            // Escape/backdrop menutup drawer; fokus kembali ke pemicu keyboard.
            event.preventDefault();
            menuButtonRef.current?.focus();
          }}
        >
          <SheetHeader className="sr-only">
            <SheetTitle>Navigation</SheetTitle>
          </SheetHeader>
          <AppSidebar
            collapsed={false}
            showCollapseToggle={false}
            onNavigate={() => setDrawerOpen(false)}
          />
        </SheetContent>
      </Sheet>

      <div className="vn-shell-main">
        <AppHeader onOpenDrawer={() => setDrawerOpen(true)} menuButtonRef={menuButtonRef} />
        <main className="vn-main print:!bg-white">
          <div className={workspaceRoute ? 'vn-main-inner vn-main-inner--flush' : 'vn-main-inner'}>{children}</div>
        </main>
      </div>

      <MobileTabBar />
      {/* EMPTY-STATE-20261117: chat support di semua halaman konsol. */}
      <SupportWidget />
    </div>
  );
}

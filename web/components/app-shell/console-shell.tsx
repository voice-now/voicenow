'use client';

import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useT } from '@/lib/i18n/use-t';
import { getSupabase } from '@/lib/supabase';
import { fetchTeamSelf } from '@/lib/team';
import { StaffConsole } from './staff-console';
import { Drawer } from 'antd';
import { AppSidebar } from '@/components/app-shell/app-sidebar';
import { AppHeader } from '@/components/app-shell/app-header';
import { MobileTabBar } from '@/components/app-shell/mobile-tab-bar';
import { TrialBanner } from '@/components/app-shell/trial-banner';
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
 * - ≤900px: rail pindah ke `Drawer` dari kiri; navigasi utama pindah ke
 *   `MobileTabBar` (64 + safe area). Drawer menutup lewat backdrop dan Escape,
 *   dan fokus kembali ke tombol menu setelah tertutup.
 *
 * Ambang dijalankan CSS, bukan `Grid.useBreakpoint()` antd (lg = 992), supaya
 * hanya ada satu ambang dan tidak ada kedipan rail desktop saat hidrasi.
 *
 * Perilaku yang dipertahankan:
 * - `data-testid="app-sidebar"` tetap `<aside>` (dipakai tes).
 * - Cetak: rail/bottom nav disembunyikan, kanvas putih.
 * - AuthGate, TrialBanner, SupportWidget tetap dipasang di tempatnya.
 */
export function ConsoleShell({ children }: { children: React.ReactNode }) {
  const { locale } = useT();
  const en = locale === 'en';
  const team = useQuery({ queryKey: ['team-self'], queryFn: fetchTeamSelf, retry: false, refetchOnWindowFocus: true });
  const [collapsed, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement | null>(null);

  // Drawer adalah navigasi ≤900px. Bila viewport melewati ambang itu saat drawer
  // terbuka, tutup supaya overlay tidak menutupi rail desktop.
  useEffect(() => {
    const mq = window.matchMedia(SHELL_BREAKPOINT);
    const closeOnDesktop = () => { if (mq.matches) setDrawerOpen(false); };
    mq.addEventListener('change', closeOnDesktop);
    return () => mq.removeEventListener('change', closeOnDesktop);
  }, []);

  if (team.isPending) return <p role="status" className="p-5">{en ? 'Checking workspace access…' : 'Memeriksa akses ruang kerja…'}</p>;
  if (team.isError) return <div className="mx-auto max-w-md space-y-4 p-6">
    <p role="alert">{en ? 'Workspace access could not be verified.' : 'Akses ruang kerja belum dapat diverifikasi.'}</p>
    <button className="min-h-11 underline" onClick={() => void team.refetch()}>{en ? 'Try again' : 'Coba lagi'}</button>
    <button className="ml-4 min-h-11 underline" onClick={async () => {
      if (!(await getSupabase().auth.signOut()).error) window.location.assign('/login');
    }}>{en ? 'Sign out' : 'Keluar'}</button>
  </div>;
  if (!team.data?.actor) return <div className="mx-auto max-w-md space-y-3 p-6">
    <p>{en?'This account has no active business access.':'Akun ini belum memiliki akses ke ruang kerja bisnis.'}</p>
    <a className="inline-flex min-h-11 items-center underline" href="/team-access">{en?'Check invitations':'Periksa undangan'}</a>
  </div>;
  if (team.data.actor.role === 'staff') return <StaffConsole>{children}</StaffConsole>;
  return (
    <div className="vn-console vn-shell print:!block print:!bg-white">
      <AppSidebar
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((value) => !value)}
      />

      <Drawer
        placement="left"
        size={280}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        closable={false}
        styles={{ body: { padding: 0 } }}
        rootClassName="vn-drawer-side"
        afterOpenChange={(open) => {
          // Escape/backdrop menutup drawer; fokus kembali ke pemicu keyboard.
          if (!open) menuButtonRef.current?.focus();
        }}
        title={null}
      >
        <AppSidebar
          collapsed={false}
          showCollapseToggle={false}
          onNavigate={() => setDrawerOpen(false)}
        />
      </Drawer>

      <div className="vn-shell-main">
        <AppHeader onOpenDrawer={() => setDrawerOpen(true)} menuButtonRef={menuButtonRef} />
        <TrialBanner />
        <main className="vn-main print:!bg-white">
          <div className="vn-main-inner">{children}</div>
        </main>
      </div>

      <MobileTabBar />
      {/* EMPTY-STATE-20261117: chat support di semua halaman konsol. */}
      <SupportWidget />
    </div>
  );
}

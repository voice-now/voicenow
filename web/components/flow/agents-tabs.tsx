'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { AGENT_STUDIO_TABS } from '@/lib/agent-features';

/**
 * Tab Agent Studio (ELEVENAGENTS-13).
 *
 * Sepuluh permukaan, satu agen. Urutan dan label hidup di
 * `lib/agent-features.ts` (`AGENT_STUDIO_TABS`) supaya navigasi, pengujian copy,
 * dan halaman tidak pernah berbeda pendapat. Setiap tab tetap punya URL sendiri
 * agar bisa ditautkan dan dimuat ulang; tab aktif ditandai `aria-current`.
 *
 * Bentuknya Clean Underline Tabs (DESIGN.md §5): bar transparan dengan satu
 * garis rambut di bawah dan garis teal 2px pada tab aktif — bukan track pil
 * abu-abu, bukan titik status dekoratif. Strip ini boleh menggeser mendatar;
 * `min-w-0` + `overflow-x-auto` menahannya agar halaman tidak ikut melebar.
 *
 * Layar workspace (Alur & SOP, Uji otomatis) memakai lebar penuh dan tidak
 * menampilkan baris tab — lihat `app/(app)/agents/layout.tsx`.
 */
export function AgentsTabs() {
  const pathname = usePathname() || '';
  return (
    <nav
      aria-label="Tab halaman agen"
      className="flex w-full min-w-0 max-w-full items-center gap-1 overflow-x-auto border-b border-border bg-transparent text-muted-foreground"
      role="tablist"
    >
      {AGENT_STUDIO_TABS.map((tab) => {
        const active = tab.match.some((m) => pathname.startsWith(m));
        return (
          <Link
            key={tab.href}
            href={tab.href}
            className="inline-flex shrink-0 items-center justify-center whitespace-nowrap border-b-2 border-transparent px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 aria-selected:border-primary aria-selected:text-foreground"
            role="tab"
            aria-selected={active}
            aria-current={active ? 'page' : undefined}
            data-active={active ? 'true' : undefined}
          >
            {tab.label}
          </Link>
        );
      })}
    </nav>
  );
}

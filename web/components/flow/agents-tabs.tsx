'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { AGENT_STUDIO_TABS } from '@/lib/agent-features';

/**
 * Tab Agent Studio (ELEVENAGENTS-13).
 *
 * Sembilan permukaan, satu agen. Urutan dan label hidup di
 * `lib/agent-features.ts` (`AGENT_STUDIO_TABS`) supaya navigasi, pengujian copy,
 * dan halaman tidak pernah berbeda pendapat. Setiap tab tetap punya URL sendiri
 * agar bisa ditautkan dan dimuat ulang; tab aktif ditandai `aria-current`.
 *
 * Layar workspace (Alur & SOP, Uji otomatis) memakai lebar penuh dan tidak
 * menampilkan baris tab — lihat `app/(app)/agents/layout.tsx`.
 */
export function AgentsTabs() {
  const pathname = usePathname() || '';
  return (
    <nav aria-label="Tab halaman agen" className="tabs" role="tablist">
      {AGENT_STUDIO_TABS.map((tab) => {
        const active = tab.match.some((m) => pathname.startsWith(m));
        return (
          <Link
            key={tab.href}
            href={tab.href}
            className="tab"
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

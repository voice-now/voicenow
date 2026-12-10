'use client';

import type { ReactNode } from 'react';
import { usePathname } from 'next/navigation';
import { AgentStudioHeader } from '@/components/agents/AgentStudioHeader';
import { AgentsTabs } from '@/components/flow/agents-tabs';

/**
 * Cangkang Agent Studio (OPS-24).
 *
 * Satu kepala agen dan satu strip sembilan tab hadir di SEMUA rute agen,
 * termasuk Alur & SOP dan Uji otomatis, supaya konteks "agen mana, dalam
 * keadaan apa" tidak hilang saat berpindah permukaan. Isi rute tetap memakai
 * lebar penuh: editor alur dan layar uji tidak diberi bingkai tambahan.
 */
export default function AgentsLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname() || '';
  if (pathname === '/agents/alur/graf') return <div className="min-h-0">{children}</div>;
  return (
    <div className="flex flex-col gap-4">
      <AgentStudioHeader />
      <AgentsTabs />
      <div className="min-h-0">{children}</div>
    </div>
  );
}

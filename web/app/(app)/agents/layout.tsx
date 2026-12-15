'use client';

import { Suspense, type ReactNode } from 'react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { useT } from '@/lib/i18n/use-t';

/**
 * Cangkang Agent Studio tanpa strip tab mendatar.
 *
 * Desktop memakai Panel 2 vertikal (`AgentsNavPane` yang dipasang shell) dan
 * Panel 3 langsung berisi workspace. Di ≤900px, Panel 2 tidak tampil, jadi satu
 * pemilih bagian ringkas menggantikan tab mendatar untuk berpindah bagian,
 * sub-tampilan Alur & SOP, maupun Uji otomatis.
 */

type MobileSection = { value: string; label: string };

const MOBILE_SECTIONS: Record<'en' | 'id', MobileSection[]> = {
  en: [
    { value: '/agents/galeri', label: 'Templates' },
    { value: '/agents/config', label: 'Identity & greeting' },
    { value: '/agents/alur', label: 'Flow & SOP' },
    { value: '/agents/alur?view=langkah', label: 'Flow steps' },
    { value: '/agents/alur?view=sop', label: 'SOP' },
    { value: '/agents/alur/graf', label: 'Flow graph' },
    { value: '/agents/suara', label: 'Voice & queue' },
    { value: '/agents/pengaman', label: 'Guardrails' },
    { value: '/agents/tools', label: 'Tools' },
    { value: '/agents/pengetahuan', label: 'Knowledge Base' },
    { value: '/agents/evaluasi', label: 'Evaluation & topics' },
    { value: '/agents/uji', label: 'Test agent' },
    { value: '/agents/uji?view=otomatis', label: 'Automated tests' },
  ],
  id: [
    { value: '/agents/galeri', label: 'Template' },
    { value: '/agents/config', label: 'Identitas & sapaan' },
    { value: '/agents/alur', label: 'Alur & SOP' },
    { value: '/agents/alur?view=langkah', label: 'Langkah alur' },
    { value: '/agents/alur?view=sop', label: 'SOP' },
    { value: '/agents/alur/graf', label: 'Grafik alur' },
    { value: '/agents/suara', label: 'Suara & antrean' },
    { value: '/agents/pengaman', label: 'Pagar pengaman' },
    { value: '/agents/tools', label: 'Alat' },
    { value: '/agents/pengetahuan', label: 'Pengetahuan' },
    { value: '/agents/evaluasi', label: 'Evaluasi & topik' },
    { value: '/agents/uji', label: 'Uji agen' },
    { value: '/agents/uji?view=otomatis', label: 'Uji otomatis' },
  ],
};

function currentSection(pathname: string, view: string): string {
  if (pathname.startsWith('/agents/galeri')) return '/agents/galeri';
  if (pathname.startsWith('/agents/config')) return '/agents/config';
  if (pathname === '/agents/alur/graf' || pathname.startsWith('/agents/alur/graf/')) return '/agents/alur/graf';
  if (pathname.startsWith('/agents/alur')) {
    if (view === 'langkah') return '/agents/alur?view=langkah';
    if (view === 'sop') return '/agents/alur?view=sop';
    return '/agents/alur';
  }
  if (pathname.startsWith('/agents/suara')) return '/agents/suara';
  if (pathname.startsWith('/agents/pengaman')) return '/agents/pengaman';
  if (pathname.startsWith('/agents/tools') || pathname.startsWith('/agents/aksi')) return '/agents/tools';
  if (pathname.startsWith('/agents/pengetahuan') || pathname.startsWith('/knowledge')) return '/agents/pengetahuan';
  if (pathname.startsWith('/agents/evaluasi')) return '/agents/evaluasi';
  if (pathname.startsWith('/agents/uji')) {
    return view === 'otomatis' ? '/agents/uji?view=otomatis' : '/agents/uji';
  }
  return '/agents/galeri';
}

function AgentsMobileSwitcher() {
  const router = useRouter();
  const pathname = usePathname() || '';
  const searchParams = useSearchParams();
  const { locale } = useT();
  const en = locale === 'en';
  const view = searchParams?.get('view') ?? '';
  const sections = en ? MOBILE_SECTIONS.en : MOBILE_SECTIONS.id;
  const value = currentSection(pathname, view);

  return (
    <div className="min-[901px]:hidden">
      <select
        aria-label="Agent Studio section"
        value={value}
        onChange={(event) => router.push(event.target.value)}
        className="h-9 w-full rounded-[8px] border border-input bg-card px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:cursor-not-allowed disabled:opacity-60 min-[901px]:hidden"
      >
        {sections.map((section) => (
          <option key={section.value} value={section.value}>
            {section.label}
          </option>
        ))}
      </select>
    </div>
  );
}

export default function AgentsLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-0 min-w-0 max-w-full flex-col gap-3" data-testid="agents-layout">
      <Suspense fallback={null}>
        <AgentsMobileSwitcher />
      </Suspense>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">{children}</div>
    </div>
  );
}

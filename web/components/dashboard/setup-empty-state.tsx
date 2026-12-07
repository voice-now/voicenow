'use client';

import Link from 'next/link';
import { ConsoleIllustration, type ConsoleIllustrationKind } from '@/components/vn/console-state';
import { useT } from '@/lib/i18n/use-t';
import { useActivation } from '@/lib/dashboard/use-activation';

type Kind = 'requests' | 'calls' | 'inbox' | 'analytics';
const setupArt: Record<Kind, ConsoleIllustrationKind> = {
  requests: 'requests',
  calls: 'voice',
  inbox: 'empty',
  analytics: 'analytics',
};

/**
 * Empty state halaman kerja selama tenant belum aktif (keputusan pemilik 17 Nov 2026,
 * varian B): judul, kapan halaman mulai terisi, dan satu tombol ke langkah persiapan
 * yang sedang berjalan. Pola sama di semua halaman, seperti respond.io yang selalu
 * menunjuk satu penghambat.
 */
export function SetupEmptyState({ kind, pageTitle }: { kind: Kind; pageTitle: string }) {
  const { t } = useT();
  const e = t.common.setupEmpty;
  const a = useActivation();
  const copy = e[kind];
  return (
    <div className="space-y-4" data-testid={`setup-empty-${kind}`}>
      <h2 className="vn-page-title">{pageTitle}</h2>
      <div className="grid place-items-center rounded-[var(--radius-card)] border border-dashed border-[hsl(var(--border))] bg-[hsl(var(--card))] px-6 py-8 text-center sm:py-10">
        <ConsoleIllustration kind={setupArt[kind]} animate={kind === 'requests' || kind === 'analytics'} className="mb-4" />
        <p className="text-base font-semibold">{copy.title}</p>
        <p className="mt-1 max-w-[42ch] text-sm text-[hsl(var(--muted-foreground))]">
          {copy.body.replace('{persona}', a.personaName)}
        </p>
        <Link
          href={a.current?.href ?? '/dashboard'}
          className="mt-5 inline-flex min-h-[44px] items-center rounded-lg bg-[hsl(var(--primary))] px-4 text-sm font-medium text-[hsl(var(--primary-foreground))] hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[hsl(var(--ring))]"
        >
          {e.cta.replace('{done}', String(a.summary.done)).replace('{total}', String(a.summary.total))}
        </Link>
      </div>
    </div>
  );
}

/** True selama tenant belum aktif; false selama data belum dimuat (jangan menebak). */
export function useSetupPhase(): boolean {
  return useActivation().setup;
}

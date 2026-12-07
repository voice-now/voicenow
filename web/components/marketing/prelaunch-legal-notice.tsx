'use client';

import Link from 'next/link';
import { useT } from '@/lib/i18n/use-t';
import { usePrelaunch } from '@/components/prelaunch-state';

export function PrelaunchLegalNotice() {
  const { locale } = useT();
  const closed = usePrelaunch();
  const en = locale === 'en';
  if (!closed) return null;
  return <aside className="mb-8 rounded-xl border bg-secondary/40 p-4 text-sm leading-relaxed">
    <p className="font-semibold">{en ? 'Voice Now is coming soon' : 'Voice Now segera hadir'}</p>
    <p className="mt-1 text-muted-foreground">{en ? 'New registration, trials and checkout are not open yet. The document below may describe service flows for when they become available.' : 'Pendaftaran, trial, dan checkout baru belum dibuka. Dokumen di bawah dapat menjelaskan alur layanan ketika tersedia nanti.'}</p>
    <Link href="/#demo" className="mt-2 inline-block font-medium text-primary underline">{en ? 'Try the demo' : 'Coba demo'}</Link>
  </aside>;
}

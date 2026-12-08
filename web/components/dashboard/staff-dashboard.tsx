'use client';

import Link from 'next/link';
import { useT } from '@/lib/i18n/use-t';

/**
 * Staff's dashboard. A self-hosted install has one business; staff do not
 * administer it, so this view states which business they belong to and sends
 * them to the work queues instead of showing owner settings.
 */
export function StaffDashboard({ business }: { business: string | null }) {
  const { locale } = useT();
  const en = locale === 'en';
  return (
    <div className="min-w-0 space-y-4">
      <div className="page-head">
        <div className="page-head__text">
          <h2 className="page-head__title">{business || (en ? 'Your business' : 'Bisnis Anda')}</h2>
          <p className="page-head__sub">
            {en ? 'You belong to this business as staff.' : 'Anda anggota bisnis ini sebagai staf.'}
          </p>
        </div>
      </div>
      <section className="rounded-lg border bg-card px-4 py-4" data-testid="staff-dashboard">
        <p className="text-sm text-muted-foreground">
          {en
            ? 'Your account is linked to the one business on this install. Ask the owner if you need your access changed.'
            : 'Akun Anda terhubung ke satu bisnis di instalasi ini. Hubungi pemilik jika akses perlu diubah.'}
        </p>
        <div className="mt-4 flex flex-wrap gap-3">
          <Link href="/reservations" className="btn btn--primary">
            {en ? 'Open the queue' : 'Buka antrean'}
          </Link>
          <Link href="/operations" className="btn">
            {en ? 'Operations' : 'Operasional'}
          </Link>
          <Link href="/inbox" className="btn">
            {en ? 'Inbox' : 'Kotak masuk'}
          </Link>
        </div>
      </section>
    </div>
  );
}

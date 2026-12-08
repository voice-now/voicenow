'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect } from 'react';
import { useT } from '@/lib/i18n/use-t';
import { getSupabase } from '@/lib/supabase';

export function StaffConsole({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { locale } = useT();
  const en = locale === 'en';
  // /dashboard is allowed so staff can see which one business they belong to;
  // the page itself renders the staff view, not owner administration.
  const allowed = ['/dashboard', '/reservations', '/inbox', '/tickets', '/operations'].includes(path);
  useEffect(() => {
    if (!allowed) router.replace('/reservations');
  }, [allowed, router]);
  return (
    <div className="vn-console min-h-screen bg-background">
      <header className="border-b bg-card">
        <nav className="mx-auto flex max-w-6xl items-center gap-5 px-4 py-3" aria-label={en ? 'Staff workspace' : 'Ruang kerja staf'}>
          <Link className="py-2 font-medium" aria-current={path === '/reservations' ? 'page' : undefined} href="/reservations">{en ? 'Requests' : 'Permintaan'}</Link>
          <Link className="py-2 font-medium" aria-current={path === '/inbox' ? 'page' : undefined} href="/inbox">Inbox</Link>
          <Link className="py-2 font-medium" aria-current={path === '/dashboard' ? 'page' : undefined} href="/dashboard">{en ? 'My business' : 'Bisnis saya'}</Link>
          <button className="ml-auto min-h-11 underline" onClick={async () => {
            const { error } = await getSupabase().auth.signOut();
            if (!error) router.replace('/login');
          }}>{en ? 'Sign out' : 'Keluar'}</button>
        </nav>
      </header>
      <main className="mx-auto max-w-6xl p-4">{allowed && children}</main>
    </div>
  );
}
